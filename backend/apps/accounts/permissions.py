"""Role permissions for API views. Each requires an authenticated, *active* user with the
LMS role. These check the LMS role only; Django is_staff/is_superuser are never consulted
(U12: LMS admin != Django staff != Django superuser)."""
from rest_framework.permissions import BasePermission

from .models import User


class _HasRole(BasePermission):
    role = None

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and getattr(user, "status", None) == User.Status.ACTIVE
            and getattr(user, "role", None) == self.role
        )


class IsStudent(_HasRole):
    role = User.Role.STUDENT
    message = "This action is only available to students."


class IsInstructor(_HasRole):
    role = User.Role.INSTRUCTOR
    message = "This action is only available to instructors."


# Defined once in apps.core.permissions (core must not depend on accounts); re-exported here.
from apps.core.permissions import IsPlatformAdmin  # noqa: E402,F401
