from django.contrib import admin

from .models import AuditLog, PlatformSettings, Testimonial
from .services import record_settings_change


@admin.register(PlatformSettings)
class PlatformSettingsAdmin(admin.ModelAdmin):
    """The single settings row: change only (no add beyond the first row, no delete). Audited."""

    readonly_fields = ("require_two_factor_for_staff", "created_at", "updated_at")
    fieldsets = (
        ("General", {"fields": ("site_name", "support_email", "default_language", "timezone", "currency", "logo", "seo_description")}),
        ("Registration & roles", {"fields": ("allow_student_signups", "require_email_verification",
                                             "instructor_approval_required", "allowed_email_domains")}),
        ("Learning", {"fields": ("course_approval_required", "auto_issue_certificates", "default_pass_mark",
                                 "late_penalty_percent", "qa_enabled")}),
        ("Email", {"fields": ("smtp_host", "smtp_port", "smtp_username", "smtp_from_name"),
                   "description": "The SMTP password is read from backend/.env and is never stored in the database."}),
        ("Security", {"fields": ("require_two_factor_for_staff", "min_password_length", "session_timeout_minutes", "login_lockout_enabled")}),
        ("Maintenance", {"fields": ("maintenance_mode",)}),
        ("History", {"fields": ("created_at", "updated_at")}),
    )

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not PlatformSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        before = PlatformSettings.objects.filter(pk=1).first() or PlatformSettings()
        super().save_model(request, obj, form, change)
        record_settings_change(request, before, obj, source="django-admin")


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = ("name", "role_text", "rating", "is_published", "order")
    list_filter = ("is_published", "rating")
    search_fields = ("name", "role_text", "text")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Read-only for everyone, superusers included: no add, no change, no delete (also no bulk delete)."""

    list_display = ("created_at", "action", "outcome", "actor_email", "actor_role", "target_type", "target_repr", "ip_address")
    list_filter = ("action", "outcome", "actor_role", "target_type")
    search_fields = ("actor_email", "target_repr", "target_id", "ip_address")
    date_hierarchy = "created_at"
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        return {}
