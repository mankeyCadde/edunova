"""
Authentication business rules (Phase 2, + platform settings and audit records in Phase 3).
BACKEND_PROGRESS.md §2.4.

Views stay thin; every security rule lives here so it can be tested directly.

Audit records never contain passwords, reset codes, session keys or tokens. For attempts on
an email that has no account, the typed email is NOT recorded either (it may be a mistyped
password); only the reason is.
"""
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.contrib.auth import login as django_login
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.db import transaction
from django.db.models import F
from django.dispatch import Signal
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from apps.core import frontend
from apps.core.audit import audit
from apps.core.middleware import MAINTENANCE_MESSAGE
from apps.core.models import AuditLog
from apps.core.services import get_platform_settings

from . import emails
from .models import PasswordResetCode, User

A = AuditLog.Action

# Sent when an administrator decides a pending instructor application (Django admin now, the admin
# pages in Phase 11). kwargs: user, approved (bool), by, reason. Notifications (Phase 10) listen.
instructor_application_decided = Signal()
# Phase 12: an account was anonymised (§4.12). Sent inside the transaction; later apps scrub their snapshots
# (e.g. the name printed on certificates). kwargs: user
user_anonymised = Signal()
FAILURE = AuditLog.Outcome.FAILURE
MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"

INVALID_CREDENTIALS = "Invalid email or password."
LOCKED_OUT = "Too many failed sign-in attempts. Please wait {minutes} minutes or reset your password."
PENDING_INSTRUCTOR = "Your instructor application is awaiting approval. You can sign in once an administrator approves it."
PENDING_ACCOUNT = "Your account is awaiting approval."
SUSPENDED = "Your account has been suspended. Please contact support."
INVALID_RESET_CODE = "This code is invalid or has expired. Request a new code and try again."
FORGOT_RESPONSE = "If an account exists for this email, we've sent a 6-digit reset code. It expires in 15 minutes."
SIGNUPS_CLOSED = "New student sign-ups are currently closed. Please contact support."
DOMAIN_NOT_ALLOWED = "Registration is limited to email addresses from: {domains}."
EMAIL_UNVERIFIED = ("Please confirm your email address before signing in. We have sent a confirmation link to {email} "
                    "(check your spam folder too).")

SIGNUP_NOTICE_SECONDS = 3600  # "someone tried to sign up with your address": at most one email per hour per account

# Session keys set at login (read by SessionIdleTimeoutMiddleware).
SESSION_REMEMBER = "edunova_remember"
SESSION_LAST_ACTIVITY = "edunova_last_activity"


class AuthError(Exception):
    """A user-facing authentication failure with an HTTP status."""

    def __init__(self, message, status=400, code="auth_error"):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


def _lockout_enabled():
    return get_platform_settings().login_lockout_enabled


def _lockout_threshold():
    return settings.AUTH_LOCKOUT_THRESHOLD


def _lockout_minutes():
    return settings.AUTH_LOCKOUT_MINUTES


def _email_cache_key(kind, email):
    return f"auth:{kind}:{hashlib.sha256(email.encode()).hexdigest()}"


def _find_user(email):
    return User.objects.filter(email=User.objects.normalize_email(email), deleted_at__isnull=True).first()


# --- Lockout ------------------------------------------------------------------------------------
# Existing accounts keep their counters in the DB (visible in Django admin). Unknown emails get
# the *same* behaviour through the cache, so a lockout message never reveals that an account exists.
# The whole mechanism can be switched off in PlatformSettings ("Lock account after failed logins").

def _is_locked(email, user):
    if not _lockout_enabled():
        return False
    if user is not None:
        return user.is_locked
    return bool(cache.get(_email_cache_key("locked", email)))


def _register_failure(email, user):
    """Count a failed login. Returns (failed_count, locked_now)."""
    if not _lockout_enabled():
        return 0, False
    threshold, minutes = _lockout_threshold(), _lockout_minutes()
    if user is not None:
        User.objects.filter(pk=user.pk).update(failed_login_count=F("failed_login_count") + 1)
        user.refresh_from_db(fields=["failed_login_count"])
        count = user.failed_login_count
        if count >= threshold:
            User.objects.filter(pk=user.pk).update(
                locked_until=timezone.now() + timedelta(minutes=minutes), failed_login_count=0
            )
            return count, True
        return count, False
    key = _email_cache_key("fail", email)
    count = cache.get(key, 0) + 1
    if count >= threshold:
        cache.set(_email_cache_key("locked", email), True, timeout=minutes * 60)
        cache.delete(key)
        return count, True
    cache.set(key, count, timeout=minutes * 60)
    return count, False


def _clear_failures(email, user):
    cache.delete_many([_email_cache_key("fail", email), _email_cache_key("locked", email)])
    if user is not None and (user.failed_login_count or user.locked_until):
        User.objects.filter(pk=user.pk).update(failed_login_count=0, locked_until=None)
        user.failed_login_count, user.locked_until = 0, None


# --- Safe redirects -------------------------------------------------------------------------------

DJANGO_ADMIN_PATH = "/django-admin/"

def safe_redirect_path(request, user, candidate):
    """Validate a `next` value. Only same-origin, relative paths to existing frontend pages the
    user's role may open are accepted; everything else falls back to the role dashboard."""
    default = frontend.ROLE_DASHBOARDS.get(user.role, "/index.html")
    if not candidate or not isinstance(candidate, str) or len(candidate) > 500:
        return default
    if "\\" in candidate or any(ord(ch) < 32 for ch in candidate):
        return default
    if not url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return default
    parts = urlsplit(candidate)
    if parts.scheme or parts.netloc or not parts.path.startswith("/") or parts.path.startswith("//"):
        return default
    if parts.path == DJANGO_ADMIN_PATH:  # U130: the back office signs in here; only staff administrators go back
        return DJANGO_ADMIN_PATH if user.is_staff and user.role == User.Role.ADMIN else default
    rel = parts.path[1:] or "index.html"
    if not rel.endswith(".html") or rel in frontend.AUTH_PAGES:
        return default
    role_dir = frontend.role_directory_of(rel)
    if role_dir is not None and role_dir != user.role:
        return default
    if frontend.resolve_frontend_file(rel) is None:
        return default
    return "/" + rel + (f"?{parts.query}" if parts.query else "")


# --- Login / logout ------------------------------------------------------------------------------------

def login_user(request, email, password, remember=True):
    """Check credentials, account state, lockout and maintenance; on success start a fresh session."""
    email = User.objects.normalize_email(email)
    user = _find_user(email)

    if _is_locked(email, user):
        audit(A.LOGIN_BLOCKED, request=request, actor=None, target=user, outcome=FAILURE,
              metadata={"reason": "locked", "known_account": user is not None})
        raise AuthError(LOCKED_OUT.format(minutes=_lockout_minutes()), status=429, code="locked")

    if user is None:
        make_password(password)  # same hashing work as a real check (timing)
        _, locked_now = _register_failure(email, None)
        audit(A.LOGIN_FAILED, request=request, actor=None, outcome=FAILURE,
              metadata={"reason": "unknown_account", "lockout_triggered": locked_now})
        raise AuthError(INVALID_CREDENTIALS, status=400, code="invalid_credentials")

    if not user.check_password(password):
        count, locked_now = _register_failure(email, user)
        audit(A.LOGIN_FAILED, request=request, actor=None, target=user, outcome=FAILURE,
              metadata={"reason": "wrong_password", "failed_attempts": count})
        if locked_now:
            audit(A.ACCOUNT_LOCKED, request=request, actor=None, target=user, outcome=FAILURE,
                  metadata={"minutes": _lockout_minutes(), "threshold": _lockout_threshold()})
        raise AuthError(INVALID_CREDENTIALS, status=400, code="invalid_credentials")

    # Correct password: only now is the account state revealed.
    _clear_failures(email, user)
    if user.status == User.Status.PENDING:
        audit(A.LOGIN_BLOCKED, request=request, actor=None, target=user, outcome=FAILURE, metadata={"reason": "pending"})
        message = PENDING_INSTRUCTOR if user.role == User.Role.INSTRUCTOR else PENDING_ACCOUNT
        raise AuthError(message, status=403, code="pending")
    if user.status != User.Status.ACTIVE:
        audit(A.LOGIN_BLOCKED, request=request, actor=None, target=user, outcome=FAILURE, metadata={"reason": "suspended"})
        raise AuthError(SUSPENDED, status=403, code="suspended")
    if get_platform_settings().maintenance_mode and user.role != User.Role.ADMIN:
        audit(A.LOGIN_BLOCKED, request=request, actor=None, target=user, outcome=FAILURE, metadata={"reason": "maintenance"})
        raise AuthError(MAINTENANCE_MESSAGE, status=503, code="maintenance")
    from . import services_profile  # Phase 14 (local import: services_profile builds on this module)

    if services_profile.verification_required(user):
        audit(A.LOGIN_BLOCKED, request=request, actor=None, target=user, outcome=FAILURE, metadata={"reason": "email_unverified"})
        services_profile.resend_on_blocked_login(user, request)
        raise AuthError(EMAIL_UNVERIFIED.format(email=user.email), status=403, code="email_unverified")

    start_session(request, user, remember)
    audit(A.LOGIN_SUCCEEDED, request=request, actor=user, target=user, metadata={"remember": bool(remember)})
    return user


def start_session(request, user, remember=True):
    django_login(request, user, backend=MODEL_BACKEND)  # rotates session key and CSRF token
    # "Remember me for 30 days" ticked -> persistent cookie; otherwise ends with the browser and
    # is subject to the inactivity timeout from PlatformSettings (SessionIdleTimeoutMiddleware).
    request.session.set_expiry(settings.SESSION_COOKIE_AGE if remember else 0)
    request.session[SESSION_REMEMBER] = bool(remember)
    request.session[SESSION_LAST_ACTIVITY] = int(timezone.now().timestamp())


# --- Registration -----------------------------------------------------------------------------------------

def _refuse_registration(request, reason, role, email, message, status):
    audit(A.REGISTRATION_REFUSED, request=request, actor=None, outcome=FAILURE,
          metadata={"reason": reason, "role": role, "email_domain": email.rpartition("@")[2]})
    raise AuthError(message, status=status, code=reason)


def register_user(*, email, password, first_name, last_name, role, phone="", request=None):
    """Students are active immediately; instructors wait for admin approval (D4) unless the
    platform setting turns approval off. Admin accounts can never be created through registration.
    PlatformSettings: student sign-ups on/off, allowed email domains.
    Returns the new user, or None when the address already has an account (the view answers as for a new one;
    the serializer only lets that through while email verification is required, U127). Confirming the email
    never changes the account's status: an instructor still waits for an administrator."""
    if role not in (User.Role.STUDENT, User.Role.INSTRUCTOR):
        raise AuthError("Choose student or instructor.", status=400, code="invalid_role")
    ps = get_platform_settings()
    email = User.objects.normalize_email(email)
    if role == User.Role.STUDENT and not ps.allow_student_signups:
        _refuse_registration(request, "signups_closed", role, email, SIGNUPS_CLOSED, 403)
    domains = ps.allowed_email_domains or []
    if domains and email.rpartition("@")[2] not in domains:
        _refuse_registration(request, "domain_not_allowed", role, email,
                             DOMAIN_NOT_ALLOWED.format(domains=", ".join(domains)), 400)

    from . import services_profile

    existing = User.objects.filter(email=email).first()
    if existing is not None:
        # U127: with verification required, sign-up answers exactly as for a new address (no "already exists"),
        # so the form can't be used to find out who is registered. The owner is told by email instead.
        make_password(password)  # same hashing work as a real sign-up (timing)
        audit(A.REGISTRATION_REFUSED, request=request, actor=None, target=existing, outcome=FAILURE,
              metadata={"reason": "email_exists", "role": role})
        if cache.add(f"accounts:signup-notice:{existing.pk}", 1, SIGNUP_NOTICE_SECONDS) and not existing.deleted_at:
            emails.send_signup_attempt_notice(existing)
        return None

    if role == User.Role.STUDENT or not ps.instructor_approval_required:
        status = User.Status.ACTIVE
    else:
        status = User.Status.PENDING
    # Only the creation is atomic: the policy checks above run outside any transaction, so a
    # refusal's audit record is committed instead of being rolled back with the raised error.
    with transaction.atomic():
        user = User.objects.create_user(
            email, password, first_name=first_name, last_name=last_name, phone=phone, role=role, status=status,
        )
        audit(A.REGISTERED, request=request, actor=user, target=user, metadata={"role": role, "status": status})
    services_profile.send_verification(user, request, source="registration")  # Phase 14: confirm the address
    return user


# --- Password change ----------------------------------------------------------------------------------------

def change_password(request, user, new_password):
    """Every other session of this user ends (the session hash changes); the current session
    is kept and its key rotated by update_session_auth_hash()."""
    user.set_password(new_password)
    user.save()
    update_session_auth_hash(request, user)
    audit(A.PASSWORD_CHANGED, request=request, actor=user, target=user,
          metadata={"other_sessions_ended": True})


# --- Forgot / reset ------------------------------------------------------------------------------------------

def _generate_code():
    return f"{secrets.randbelow(10**6):06d}"


def request_password_reset(request, email):
    """Always behaves the same from the outside (see FORGOT_RESPONSE). For an existing,
    non-suspended account: older unused codes are invalidated and a new code is emailed."""
    email = User.objects.normalize_email(email)
    user = _find_user(email)
    code = _generate_code()
    code_hash = PasswordResetCode.hash_code(user.pk if user else 0, code)  # same work either way
    if user is None or user.status == User.Status.SUSPENDED:
        audit(A.PASSWORD_RESET_REQUESTED, request=request, actor=None, target=user, outcome=FAILURE,
              metadata={"reason": "unknown_account" if user is None else "suspended", "email_sent": False})
        return
    now = timezone.now()
    with transaction.atomic():
        invalidated = PasswordResetCode.objects.filter(
            user=user, used_at__isnull=True, invalidated_at__isnull=True
        ).update(invalidated_at=now)
        PasswordResetCode.objects.create(
            user=user, code_hash=code_hash,
            expires_at=now + timedelta(minutes=PasswordResetCode.LIFETIME_MINUTES),
        )
    reset_url = request.build_absolute_uri(f"/reset-password.html?{urlencode({'email': user.email})}")
    emails.send_password_reset_code(user, code, reset_url)
    audit(A.PASSWORD_RESET_REQUESTED, request=request, actor=None, target=user,
          metadata={"email_sent": True, "older_codes_invalidated": invalidated})


def verify_reset_code(email, code, request=None):
    """Return (user, reset_code) for a correct, usable code, or raise AuthError.
    A wrong code uses up one of the code's 5 attempts."""
    user = _find_user(email)
    if user is None or user.status == User.Status.SUSPENDED or not (isinstance(code, str) and code.isdigit() and len(code) == 6):
        audit(A.PASSWORD_RESET_FAILED, request=request, actor=None, target=user, outcome=FAILURE,
              metadata={"reason": "unknown_account" if user is None else "not_allowed"})
        raise AuthError(INVALID_RESET_CODE, code="invalid_code")
    reset_code = (
        PasswordResetCode.objects
        .filter(user=user, used_at__isnull=True, invalidated_at__isnull=True,
                expires_at__gt=timezone.now(), attempts__lt=PasswordResetCode.MAX_ATTEMPTS)
        .order_by("-created_at")
        .first()
    )
    if reset_code is None:
        audit(A.PASSWORD_RESET_FAILED, request=request, actor=None, target=user, outcome=FAILURE,
              metadata={"reason": "no_usable_code"})
        raise AuthError(INVALID_RESET_CODE, code="invalid_code")
    if not reset_code.matches(code):
        # Committed immediately (no surrounding transaction to roll it back): counts toward the cap.
        PasswordResetCode.objects.filter(pk=reset_code.pk).update(attempts=F("attempts") + 1)
        audit(A.PASSWORD_RESET_FAILED, request=request, actor=None, target=user, outcome=FAILURE,
              metadata={"reason": "wrong_code", "attempts_used": reset_code.attempts + 1,
                        "max_attempts": PasswordResetCode.MAX_ATTEMPTS})
        raise AuthError(INVALID_RESET_CODE, code="invalid_code")
    # Single use is enforced atomically in complete_password_reset (conditional update).
    return user, reset_code


@transaction.atomic
def complete_password_reset(user, reset_code, new_password, request=None):
    """Single use: the code is marked used, all other open codes invalidated, the password set,
    every session killed (session_version bump), and any lockout cleared."""
    now = timezone.now()
    updated = PasswordResetCode.objects.filter(pk=reset_code.pk, used_at__isnull=True, invalidated_at__isnull=True).update(used_at=now)
    if updated != 1:  # used concurrently by another request
        raise AuthError(INVALID_RESET_CODE, code="invalid_code")
    PasswordResetCode.objects.filter(user=user, used_at__isnull=True, invalidated_at__isnull=True).update(invalidated_at=now)
    user.set_password(new_password)
    user.failed_login_count, user.locked_until = 0, None
    user.email_verified = True  # the emailed code proves the person controls this address (Phase 14)
    user.save()
    user.bump_session_version()
    _clear_failures(user.email, None)
    audit(A.PASSWORD_RESET_COMPLETED, request=request, actor=user, target=user,
          metadata={"all_sessions_ended": True})
