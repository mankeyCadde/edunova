"""User administration (Phase 11): the rules behind /api/v1/admin/users/ and instructor applications.

Privilege model (U12): the API changes the LMS role and status only. It never grants Django staff or
superuser rights (the model can only remove them automatically when an admin becomes a non-admin).

Guards (the admin pages hide these actions too, but the server decides):
* nobody can change their own role or status, or delete themselves, through this API;
* only a Django superuser may change or remove an account that has Django staff/superuser rights;
* admin accounts can't be deleted through the API (§4.12);
* an instructor who still owns courses can't become a student/admin and can't be deleted until the
  courses are reassigned (the course FK is PROTECT and the course owner must be an instructor).

Sessions: a role or status change bumps session_version, so every session of that user ends on its
next request (a suspended user is also inactive, which Django's session check rejects on its own).

Deletion (§4.12): users with no history are deleted; users with history (any PROTECT reference:
enrollments, attempts, submissions, Q&A posts, messages, courses...) are anonymised instead. The rule is
found from the database (ProtectedError), so this app never imports later apps.
"""
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.core.audit import audit
from apps.core.models import AuditLog

from . import emails
from .models import InstructorProfile
from .services import instructor_application_decided, request_password_reset, user_anonymised

User = get_user_model()
A = AuditLog.Action
DUPLICATE_EMAIL = "A user with this email already exists."


class Conflict(APIException):
    status_code = 409
    default_detail = "This action is not possible for this account."
    default_code = "conflict"


def split_name(full_name):
    """"Dr. Amina Yusuf" -> ("Dr. Amina", "Yusuf"): the last word is the last name."""
    parts = full_name.split()
    if len(parts) == 1:
        return parts[0], ""
    return " ".join(parts[:-1]), parts[-1]


def managed_users():
    """Accounts shown in the admin pages: everything except anonymised (deleted) accounts."""
    return User.objects.filter(deleted_at__isnull=True)


def _guard_target(actor, user, action):
    if user.pk == actor.pk:
        raise Conflict(f"You can't {action} your own account here. Ask another administrator.")
    if (user.is_staff or user.is_superuser) and not actor.is_superuser:
        raise PermissionDenied("Only a Django superuser can change an account with Django admin rights.")


def _owned_courses(user):
    return user.courses_taught.count() if hasattr(user, "courses_taught") else 0


@transaction.atomic
def create_user(actor, *, name, email, role, status, invite=True, request=None):
    first, last = split_name(name)
    email = User.objects.normalize_email(email)
    if User.objects.filter(email=email).exists():
        raise ValidationError({"email": [DUPLICATE_EMAIL]})
    try:
        with transaction.atomic():
            user = User.objects.create_user(email, None, first_name=first, last_name=last, role=role, status=status)
    except IntegrityError:  # created concurrently
        raise ValidationError({"email": [DUPLICATE_EMAIL]})
    if role == User.Role.INSTRUCTOR:
        InstructorProfile.objects.get_or_create(user=user)
    audit(A.USER_CREATED, request=request, actor=actor, target=user,
          metadata={"role": role, "status": status, "invited": bool(invite), "source": "api"})
    if invite:
        url = request.build_absolute_uri(f"/forgot-password.html?{urlencode({'email': user.email})}") if request else ""
        transaction.on_commit(lambda: emails.send_invitation(user, url))
    return user


@transaction.atomic
def update_user(actor, user, data, request=None):
    """data: name, email, role, status (any subset)."""
    user = User.objects.select_for_update().get(pk=user.pk)
    if user.pk != actor.pk and (user.is_staff or user.is_superuser) and not actor.is_superuser:
        raise PermissionDenied("Only a Django superuser can change an account with Django admin rights.")
    changes = {}
    if "name" in data:
        first, last = split_name(data["name"])
        if (first, last) != (user.first_name, user.last_name):
            changes["name"] = [user.full_name, data["name"]]
            user.first_name, user.last_name = first, last
    if "email" in data:
        email = User.objects.normalize_email(data["email"])
        if email != user.email:
            if User.objects.filter(email=email).exclude(pk=user.pk).exists():
                raise ValidationError({"email": [DUPLICATE_EMAIL]})
            changes["email"] = [user.email, email]
            user.email = email
    role_changed = "role" in data and data["role"] != user.role
    status_changed = "status" in data and data["status"] != user.status
    if role_changed or status_changed:
        _guard_target(actor, user, "change the role or status of")
    if role_changed:
        if user.role == User.Role.INSTRUCTOR and _owned_courses(user):
            raise Conflict("This instructor still owns courses. Reassign them to another instructor first.")
        changes["role"] = [user.role, data["role"]]
        user.role = data["role"]
    if status_changed:
        changes["status"] = [user.status, data["status"]]
        user.status = data["status"]
    if not changes:
        return user
    privileges_before = {"is_staff": user.is_staff, "is_superuser": user.is_superuser}
    try:
        with transaction.atomic():
            user.save()
    except IntegrityError:
        raise ValidationError({"email": [DUPLICATE_EMAIL]})
    if user.role == User.Role.INSTRUCTOR:
        InstructorProfile.objects.get_or_create(user=user)
    if role_changed or status_changed:
        user.bump_session_version()  # every session of this user ends on its next request
    audit(A.USER_UPDATED, request=request, actor=actor, target=user,
          metadata={"changes": changes, "sessions_ended": role_changed or status_changed, "source": "api"})
    privileges_after = {"is_staff": user.is_staff, "is_superuser": user.is_superuser}
    if privileges_after != privileges_before:
        audit(A.PRIVILEGES_CHANGED, request=request, actor=actor, target=user,
              metadata={"from": privileges_before, "to": privileges_after, "source": "api (role change)"})
    return user


def send_reset(actor, user, request):
    if user.status == User.Status.SUSPENDED:
        raise Conflict("This account is suspended. Reactivate it before sending a password reset.")
    request_password_reset(request, user.email)  # same code, email and audit as "Forgot password"
    audit(A.USER_RESET_SENT, request=request, actor=actor, target=user)


@transaction.atomic
def delete_user(actor, user, request=None):
    """Returns "deleted" or "anonymised"."""
    if user.pk == actor.pk:
        raise Conflict("You can't delete your own account.")
    if user.role == User.Role.ADMIN:
        raise Conflict("Administrator accounts can't be deleted here. Change the role first (another administrator).")
    _guard_target(actor, user, "delete")
    if _owned_courses(user):
        raise Conflict("This instructor still owns courses. Reassign or delete the courses first.")
    snapshot = {"target_type": "accounts.user", "target_id": str(user.pk), "target_repr": user.email}
    result = remove_account(user)
    if result == "anonymised":
        audit(A.USER_ANONYMISED, request=request, actor=actor, **snapshot,
              metadata={"reason": "has learning or teaching history"})
    else:
        audit(A.USER_DELETED, request=request, actor=actor, **snapshot, metadata={"source": "api"})
    return result


def remove_account(user) -> str:
    """§4.12 core, shared by the admin API and self-deletion (Phase 14): hard delete when nothing references
    the user, otherwise anonymise. Returns "deleted" or "anonymised". Call inside a transaction."""
    try:
        with transaction.atomic():
            avatar = user.avatar.name if user.avatar else None
            storage = user.avatar.storage if user.avatar else None
            user.delete()
    except ProtectedError:
        anonymise(user)
        return "anonymised"
    if avatar:
        transaction.on_commit(lambda: storage.delete(avatar))
    return "deleted"


def anonymise(user):
    """§4.12: keep the row (history stays consistent), remove the personal data, end every session."""
    avatar = user.avatar.name if user.avatar else None
    storage = user.avatar.storage if user.avatar else None
    user.first_name, user.last_name = "Deleted", "user"
    user.email = f"deleted-{user.pk}@invalid"
    user.phone = user.bio = user.university = user.program = ""
    user.avatar = ""
    user.status = User.Status.SUSPENDED
    user.deleted_at = timezone.now()
    user.set_unusable_password()
    user.save()
    user.bump_session_version()
    InstructorProfile.objects.filter(user=user).update(headline="", expertise="", application_note="")
    if hasattr(user, "notifications"):
        user.notifications.all().delete()
    user_anonymised.send(sender=User, user=user)
    if avatar:
        transaction.on_commit(lambda: storage.delete(avatar))


# --- Instructor applications ---------------------------------------------------------------------------------------

def applications():
    return (managed_users().filter(role=User.Role.INSTRUCTOR, status=User.Status.PENDING)
            .select_related("instructor_profile").order_by("date_joined", "id"))


def _application(pk):
    user = applications().select_for_update().filter(pk=pk).first()
    if user is None:
        raise Conflict("This application was already decided, or it does not exist.")
    return user


@transaction.atomic
def approve_application(actor, pk, request=None):
    user = _application(pk)
    user.status = User.Status.ACTIVE
    user.save()
    InstructorProfile.objects.update_or_create(user=user, defaults={"approved_at": timezone.now(), "approved_by": actor})
    audit(A.INSTRUCTOR_APPROVED, request=request, actor=actor, target=user)
    transaction.on_commit(lambda: instructor_application_decided.send(
        sender=User, user=user, approved=True, by=actor, reason=""))
    return user


@transaction.atomic
def decline_application(actor, pk, reason="", request=None):
    """As in the original page: the applicant keeps a working account, as a student."""
    user = _application(pk)
    user.role, user.status = User.Role.STUDENT, User.Status.ACTIVE
    user.save()
    user.bump_session_version()
    audit(A.INSTRUCTOR_DECLINED, request=request, actor=actor, target=user, metadata={"reason": reason[:300]})
    transaction.on_commit(lambda: instructor_application_decided.send(
        sender=User, user=user, approved=False, by=actor, reason=reason))
    return user
