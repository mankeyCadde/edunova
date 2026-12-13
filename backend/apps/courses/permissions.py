"""Object-level permissions for courses.

Phase 4 exposes the catalog read-only; these classes are the ownership rule every course *write*
endpoint must use from Phase 6 on: an instructor may manage only their own courses; an active LMS
administrator may manage any course; students never can.
"""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.core.permissions import is_platform_admin


def can_manage_course(user, course) -> bool:
    if is_platform_admin(user):
        return True
    return bool(
        getattr(user, "is_authenticated", False) and getattr(user, "role", None) == "instructor"
        and getattr(user, "status", None) == "active" and course.instructor_id == user.pk
    )


class IsCourseOwnerOrPlatformAdmin(BasePermission):
    """Read: anyone who can see the course (the view's queryset decides). Write: owner or LMS admin."""

    message = "You can only manage your own courses."

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        course = getattr(obj, "course", None) or getattr(getattr(obj, "module", None), "course", None) or obj
        return can_manage_course(request.user, course)
