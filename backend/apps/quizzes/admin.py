"""Django admin for quizzes (back office, read-only).

Quizzes are edited through the course builder / management API, which validates questions (one
correct choice, 2–4 choices), bumps the version and writes the audit log. Attempts are results:
nobody edits them, not even superusers (grades must be traceable).
"""
from django.contrib import admin

from .models import AttemptAnswer, Question, Quiz, QuizAttempt


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class QuestionInline(admin.TabularInline):
    model = Question
    fields = ("order", "type", "text", "points")
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Quiz)
class QuizAdmin(ReadOnlyAdmin):
    list_display = ("title", "course", "module", "is_active", "pass_mark", "time_limit_minutes", "max_attempts", "version")
    list_filter = ("is_active",)
    search_fields = ("title", "course__title")
    list_select_related = ("course", "module")
    inlines = [QuestionInline]


class AttemptAnswerInline(admin.TabularInline):
    model = AttemptAnswer
    fields = ("position", "selected_index", "flagged", "is_correct", "points_awarded", "answered_at")
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(QuizAttempt)
class QuizAttemptAdmin(ReadOnlyAdmin):
    list_display = ("quiz", "student", "attempt_number", "status", "score_percent", "passed", "started_at", "submitted_at")
    list_filter = ("status", "passed")
    search_fields = ("quiz__title", "student__email")
    list_select_related = ("quiz", "student")
    exclude = ("questions_snapshot",)
    inlines = [AttemptAnswerInline]
