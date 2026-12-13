"""Permission helpers shared by every app.

LMS administrator = an authenticated user with role "admin" and status "active". Django's
is_staff / is_superuser are deliberately NOT consulted (privilege model, U12).
"""
from rest_framework.permissions import BasePermission


def is_platform_admin(user) -> bool:
    return bool(
        user is not None and getattr(user, "is_authenticated", False)
        and getattr(user, "role", None) == "admin" and getattr(user, "status", None) == "active"
    )


class IsPlatformAdmin(BasePermission):
    message = "This action is only available to administrators."

    def has_permission(self, request, view):
        return is_platform_admin(request.user)
