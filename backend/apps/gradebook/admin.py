from django.contrib import admin

from .models import GradeOverride


@admin.register(GradeOverride)
class GradeOverrideAdmin(admin.ModelAdmin):
    """Read-only: overrides are edited in the instructor gradebook (audited there)."""

    list_display = ("enrollment", "quiz", "assignment", "score", "reason", "updated_by", "updated_at")
    search_fields = ("enrollment__student__email", "enrollment__course__title", "reason")
    readonly_fields = [f.name for f in GradeOverride._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
