"""Self-service account (Phase 14): profile, photo, email confirmation and change, preferences, deletion.

Email confirmation links carry a signed token (django.core.signing, SECRET_KEY, own salt, expires after
settings.EMAIL_CONFIRM_HOURS): {"u": user id, "e": address to confirm, "f": the account's email when the
link was made}. No table is needed and a link is naturally single-purpose:
  * verify (e == f): sets email_verified while the account still has that address;
  * change (e != f): switches the email to e only while the account still has address f, so an older link
    stops working once any change was confirmed, and the new address is checked for uniqueness again.
The old address gets a security notice when a change is requested and when it is done.
"""
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import logout as django_logout
from django.core import signing
from django.core.cache import cache
from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError

from apps.core.audit import audit
from apps.core.images import process_image
from apps.core.models import AuditLog
from apps.core.services import get_platform_settings

from . import emails
from .models import InstructorProfile, User
from .services import DOMAIN_NOT_ALLOWED, AuthError
from .services_admin import Conflict, remove_account

A = AuditLog.Action
SALT = "accounts.email-confirm.v1"
INVALID_LINK = "This confirmation link is invalid or has expired. Request a new one from your profile."
AVATAR_MAX_BYTES = 5 * 1024 * 1024
AVATAR_MIN_SIZE = (64, 64)
AVATAR_SIZE = 256
LOGIN_RESEND_SECONDS = 120  # a blocked sign-in re-sends the link at most this often per account


# --- Email confirmation -------------------------------------------------------------------------------------------

def make_token(user, address) -> str:
    return signing.dumps({"u": user.pk, "e": address, "f": user.email}, salt=SALT, compress=True)


def confirm_url(request, token) -> str:
    path = f"/verify-email.html?{urlencode({'token': token})}"
    if request is not None:
        return request.build_absolute_uri(path)
    return f"{settings.SITE_URL.rstrip('/')}{path}" if settings.SITE_URL else path


def send_verification(user, request=None, source="profile") -> bool:
    """Email a confirmation link for the account's current address. False when already confirmed."""
    if user.email_verified or user.deleted_at:
        return False
    url = confirm_url(request, make_token(user, user.email))
    emails.send_email_confirmation(user, user.email, url, settings.EMAIL_CONFIRM_HOURS, change=False)
    audit(A.EMAIL_VERIFICATION_SENT, request=request, actor=getattr(request, "user", None) if source != "login" else None,
          target=user, metadata={"source": source})
    return True


def resend_on_blocked_login(user, request):
    """Sign-in refused because the email is unconfirmed: send a fresh link, at most every LOGIN_RESEND_SECONDS."""
    if cache.add(f"accounts:verify-resend:{user.pk}", 1, LOGIN_RESEND_SECONDS):
        send_verification(user, request, source="login")


def verification_required(user) -> bool:
    """Admins are never blocked (they can't lock themselves out by switching the setting on)."""
    return (get_platform_settings().require_email_verification and not user.email_verified
            and user.role != User.Role.ADMIN)


def _check_domain(user, address):
    domains = get_platform_settings().allowed_email_domains or []
    if user.role != User.Role.ADMIN and domains and address.rpartition("@")[2] not in domains:
        raise ValidationError({"new_email": [DOMAIN_NOT_ALLOWED.format(domains=", ".join(domains))]})


def request_email_change(user, new_email, password, request=None):
    if not user.check_password(password):
        raise ValidationError({"current_password": ["Your current password is incorrect."]})
    address = User.objects.normalize_email(new_email)
    if address == user.email:
        raise ValidationError({"new_email": ["This is already your email address."]})
    if User.objects.filter(email=address).exists():
        raise ValidationError({"new_email": ["An account with this email already exists."]})
    _check_domain(user, address)
    url = confirm_url(request, make_token(user, address))
    emails.send_email_confirmation(user, address, url, settings.EMAIL_CONFIRM_HOURS, change=True)
    emails.send_email_change_notice(user, user.email, address, done=False)
    audit(A.EMAIL_CHANGE_REQUESTED, request=request, actor=user, target=user, metadata={"to": address})
    return address


def confirm_email(token, request=None) -> dict:
    """Returns {"result": "verified" | "changed" | "already_confirmed", "email"}; AuthError for a bad link."""
    try:
        data = signing.loads(token, salt=SALT, max_age=settings.EMAIL_CONFIRM_HOURS * 3600)
        user_id, address, original = int(data["u"]), str(data["e"]), str(data["f"])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        raise AuthError(INVALID_LINK, status=400, code="invalid_link")
    with transaction.atomic():
        user = User.objects.select_for_update().filter(pk=user_id, deleted_at__isnull=True).first()
        if user is None or user.status == User.Status.SUSPENDED:
            raise AuthError(INVALID_LINK, status=400, code="invalid_link")
        if user.email == address and user.email_verified:
            return {"result": "already_confirmed", "email": address}
        if user.email != original:
            raise AuthError(INVALID_LINK, status=400, code="invalid_link")
        if address == original:  # confirming the current address
            user.email_verified = True
            user.save(update_fields=["email_verified"])
            audit(A.EMAIL_VERIFIED, request=request, actor=user, target=user)
            return {"result": "verified", "email": address}
        if User.objects.filter(email=address).exclude(pk=user.pk).exists():
            raise AuthError("Another account now uses this email address. Choose a different one.", status=409, code="email_taken")
        user.email, user.email_verified = address, True
        try:
            with transaction.atomic():
                user.save(update_fields=["email", "email_verified"])
        except IntegrityError:
            raise AuthError("Another account now uses this email address. Choose a different one.", status=409, code="email_taken")
        audit(A.EMAIL_CHANGED, request=request, actor=user, target=user, metadata={"from": original, "to": address})
    emails.send_email_change_notice(user, original, address, done=True)
    return {"result": "changed", "email": address}


# --- Profile, photo ---------------------------------------------------------------------------------------------------

INSTRUCTOR_FIELDS = ("headline", "expertise", "years_experience")


def update_profile(user, data: dict, instructor_data: dict, request=None):
    changed = [f for f, v in data.items() if getattr(user, f) != v]
    for field in changed:
        setattr(user, field, data[field])
    with transaction.atomic():
        if changed:
            user.save(update_fields=changed)
        if instructor_data and user.role == User.Role.INSTRUCTOR:
            profile, _ = InstructorProfile.objects.get_or_create(user=user)
            more = [f for f, v in instructor_data.items() if getattr(profile, f) != v]
            for field in more:
                setattr(profile, field, instructor_data[field])
            if more:
                profile.save(update_fields=[*more, "updated_at"])
                changed += more
        if changed:  # field names only: personal values stay out of the audit log
            audit(A.PROFILE_UPDATED, request=request, actor=user, target=user, metadata={"fields": sorted(changed)})
    return user


def set_avatar(user, upload, request=None):
    image = process_image(upload, max_bytes=AVATAR_MAX_BYTES, min_size=AVATAR_MIN_SIZE, output_width=AVATAR_SIZE,
                          name="avatar", square=True)
    with transaction.atomic():
        old = user.avatar.name if user.avatar else None
        user.avatar.save(image.name, image, save=False)
        user.save(update_fields=["avatar"])
        if old:
            storage = user.avatar.storage
            transaction.on_commit(lambda: storage.delete(old))
        audit(A.AVATAR_CHANGED, request=request, actor=user, target=user, metadata={"op": "upload"})
    return user


def remove_avatar(user, request=None):
    if not user.avatar:
        return user
    with transaction.atomic():
        old, storage = user.avatar.name, user.avatar.storage
        user.avatar = ""
        user.save(update_fields=["avatar"])
        transaction.on_commit(lambda: storage.delete(old))
        audit(A.AVATAR_CHANGED, request=request, actor=user, target=user, metadata={"op": "remove"})
    return user


# --- Deleting one's own account (§4.12) -------------------------------------------------------------------------------

def delete_own_account(user, password, request) -> str:
    if not user.check_password(password):
        raise ValidationError({"current_password": ["Your current password is incorrect."]})
    if user.role == User.Role.ADMIN:
        raise Conflict("Administrator accounts can't be deleted here. Ask another administrator to change your role first.")
    if user.courses_taught.exists() if hasattr(user, "courses_taught") else False:
        raise Conflict("You still own courses. Ask an administrator to reassign or archive them first.")
    snapshot = {"target_type": "accounts.user", "target_id": str(user.pk), "target_repr": user.email}
    actor = {"pk": user.pk, "email": user.email, "role": user.role}
    with transaction.atomic():
        result = remove_account(user)
        audit(A.ACCOUNT_DELETED, request=request, actor=_Snapshot(**actor), **snapshot, metadata={"result": result})
    django_logout(request)  # this browser is signed out; other sessions end with the anonymisation/deletion
    return result


class _Snapshot:
    """The deleted user as the audit actor (the row may be gone)."""

    def __init__(self, pk, email, role):
        self.pk, self.email, self.role = pk, email, role
