"""Django admin for assignments (back office, read-only).

Assignments are edited through the course builder / management API (validation, rubric total,
version, audit log). Submissions and grades are records: nobody edits them here, not even
superusers (grading goes through the API, which keeps the history). No file links are shown
(private storage has no URL).
"""
from django.contrib import admin

from .models import Assignment, GradeRecord, RubricCriterion, Submission


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class RubricInline(admin.TabularInline):
    model = RubricCriterion
    fields = ("order", "name", "max_points")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class GradeRecordInline(admin.TabularInline):
    model = GradeRecord
    fields = ("created_at", "action", "grader_name", "score_percent", "late_penalty_percent", "final_percent", "feedback")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Assignment)
class AssignmentAdmin(ReadOnlyAdmin):
    list_display = ("title", "course", "module", "due_at", "points", "max_attempts", "late_penalty_percent", "is_active",
                    "version")
    list_filter = ("is_active", "submission_type")
    search_fields = ("title", "course__title")
    list_select_related = ("course", "module")
    exclude = ()
    inlines = [RubricInline]


@admin.register(Submission)
class SubmissionAdmin(ReadOnlyAdmin):
    list_display = ("assignment", "student", "attempt_number", "status", "submitted_at", "is_late", "final_percent")
    list_filter = ("status", "is_late")
    search_fields = ("assignment__title", "student__email")
    list_select_related = ("assignment", "student")
    inlines = [GradeRecordInline]
