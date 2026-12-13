"""Django admin for the catalog (back office; Django staff only).

Instructors and students can never use Django admin: is_staff requires the LMS admin role (DB
constraint, U12). Instructors manage their own courses through the course builder API (Phase 6).
"""
from django.contrib import admin

from .models import Category, Course, CourseReview, Lesson, LessonResource, Module


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "icon", "color", "order")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name", "slug")


class ModuleInline(admin.TabularInline):
    model = Module
    extra = 0
    fields = ("order", "title")
    show_change_link = True


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("title", "instructor", "category", "level", "price", "status", "is_featured", "lessons_count")
    list_filter = ("status", "category", "level", "is_featured")
    search_fields = ("title", "slug", "instructor__email", "instructor__last_name")
    autocomplete_fields = ("instructor",)
    readonly_fields = ("students_count", "rating_avg", "rating_count", "lessons_count", "total_duration_seconds",
                       "created_at", "updated_at")
    inlines = (ModuleInline,)


class LessonInline(admin.TabularInline):
    model = Lesson
    extra = 0
    fields = ("order", "title", "type", "duration_label", "is_preview")
    show_change_link = True


@admin.register(Module)
class ModuleAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "order")
    search_fields = ("title", "course__title")
    inlines = (LessonInline,)


class LessonResourceInline(admin.TabularInline):
    model = LessonResource
    extra = 0
    fields = ("order", "title", "kind", "file", "url", "size_bytes")


@admin.register(Lesson)
class LessonAdmin(admin.ModelAdmin):
    list_display = ("title", "module", "type", "duration_label", "is_preview", "order")
    list_filter = ("type", "is_preview")
    search_fields = ("title", "module__course__title")
    inlines = (LessonResourceInline,)


@admin.register(CourseReview)
class CourseReviewAdmin(admin.ModelAdmin):
    """Moderation: administrators may delete a review (the course rating is recomputed by a signal).
    Reviews are written by students only, so they can't be added or edited here."""

    list_display = ("course", "student", "rating", "created_at")
    list_filter = ("rating",)
    search_fields = ("course__title", "student__email", "comment")
    list_select_related = ("course", "student")
    readonly_fields = ("course", "student", "rating", "comment", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
