"""Django admin for learning data (back office, read-only).

Enrollments and simulated purchases are created only through the enrollment service (which keeps
counters, audit records and the simulated-purchase rule consistent), so they are read-only here.
Students' personal notes and bookmarks are private and deliberately not registered.
"""
from django.contrib import admin, messages

from .models import Certificate, Enrollment, SimulatedPurchase, UserAchievement


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Enrollment)
class EnrollmentAdmin(ReadOnlyAdmin):
    list_display = ("student", "course", "status", "progress", "access_type", "enrolled_at", "last_accessed_at")
    list_filter = ("status", "access_type")
    search_fields = ("student__email", "course__title")
    list_select_related = ("student", "course")
    actions = ["issue_certificates"]

    @admin.action(description="Issue certificates for the selected completed enrollments")
    def issue_certificates(self, request, queryset):
        """With "Issue certificates automatically" off, administrators issue them here (Phase 12)."""
        from .services_certificates import issue

        done = 0
        for enrollment in queryset.filter(status=Enrollment.Status.COMPLETED, certificate__isnull=True):
            issue(enrollment, by=request.user, request=request)
            done += 1
        self.message_user(request, f"{done} certificate(s) issued. Only completed enrollments without one are issued.",
                          messages.SUCCESS)


@admin.register(SimulatedPurchase)
class SimulatedPurchaseAdmin(ReadOnlyAdmin):
    """Demo purchases. NOT revenue (BACKEND_PROGRESS.md §4.9)."""

    list_display = ("student", "course", "list_price", "currency", "created_at")
    search_fields = ("student__email", "course__title")
    list_select_related = ("student", "course")


@admin.register(Certificate)
class CertificateAdmin(ReadOnlyAdmin):
    """Issued certificates (snapshots). Never edited or deleted; an administrator can revoke one."""

    list_display = ("code", "student_name", "course_title", "hours", "issued_at", "revoked_at")
    list_filter = ("revoked_at",)
    search_fields = ("code", "student_name", "course_title", "enrollment__student__email")
    actions = ["revoke"]

    @admin.action(description="Revoke the selected certificates (they then verify as not valid)")
    def revoke(self, request, queryset):
        from .services_certificates import revoke

        for cert in queryset.filter(revoked_at__isnull=True):
            revoke(cert, request.user, reason="Revoked by an administrator", request=request)
        self.message_user(request, "Selected certificates are revoked.", messages.SUCCESS)

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(UserAchievement)
class UserAchievementAdmin(ReadOnlyAdmin):
    list_display = ("user", "code", "earned_at", "detail")
    list_filter = ("code",)
    search_fields = ("user__email",)
