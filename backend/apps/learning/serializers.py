"""Learning API serializers (Phase 7). Every object here belongs to the requesting student; the
views never accept another student's id."""
from rest_framework import serializers

from apps.courses.models import LessonResource
from apps.courses.serializers import CourseListSerializer

from .models import Enrollment, LessonBookmark, LessonNote

NOTE_MAX_SECONDS = 24 * 3600


class EnrollmentSerializer(serializers.ModelSerializer):
    """My courses / dashboard row. `completed_lessons` is annotated by the view."""

    course = CourseListSerializer()
    completed_lessons = serializers.IntegerField(read_only=True, default=0)
    total_lessons = serializers.IntegerField(source="course.lessons_count")
    last_lesson_id = serializers.IntegerField(allow_null=True)
    last_lesson_title = serializers.SerializerMethodField()
    available = serializers.SerializerMethodField(help_text="False while the course is temporarily unpublished.")

    class Meta:
        model = Enrollment
        fields = ("id", "course", "status", "progress", "access_type", "enrolled_at", "completed_at",
                  "last_accessed_at", "completed_lessons", "total_lessons", "last_lesson_id", "last_lesson_title",
                  "available")

    def get_last_lesson_title(self, enrollment) -> str | None:
        lesson = enrollment.last_lesson
        return lesson.title if lesson is not None else None

    def get_available(self, enrollment) -> bool:
        from .services import ACCESSIBLE_STATUSES

        return enrollment.course.status in ACCESSIBLE_STATUSES


class EnrollInput(serializers.Serializer):
    expected_price = serializers.DecimalField(max_digits=6, decimal_places=2, required=False, allow_null=True,
                                              help_text="The price the page showed; must equal the current price.")


class ProgressInput(serializers.Serializer):
    position_seconds = serializers.IntegerField(required=False, min_value=0, max_value=NOTE_MAX_SECONDS)
    watched_seconds = serializers.IntegerField(required=False, min_value=0, max_value=3600, default=0)


class NoteSerializer(serializers.ModelSerializer):
    timestamp_seconds = serializers.IntegerField(min_value=0, max_value=NOTE_MAX_SECONDS, default=0)
    text = serializers.CharField(max_length=1000, trim_whitespace=True)

    class Meta:
        model = LessonNote
        fields = ("id", "timestamp_seconds", "text", "created_at", "updated_at")
        read_only_fields = ("id", "created_at", "updated_at")


class LessonBookmarkSerializer(serializers.ModelSerializer):
    lesson_id = serializers.IntegerField(source="lesson.id")
    title = serializers.CharField(source="lesson.title")
    type = serializers.CharField(source="lesson.type")
    duration = serializers.CharField(source="lesson.duration_label")
    course_id = serializers.IntegerField(source="lesson.module.course_id")
    course_title = serializers.CharField(source="lesson.module.course.title")

    class Meta:
        model = LessonBookmark
        fields = ("id", "lesson_id", "title", "type", "duration", "course_id", "course_title", "created_at")


def resource_data(resource: LessonResource) -> dict:
    """A material for an enrolled student: files through the permission-checked download URL only."""
    is_link = not resource.file
    return {
        "id": resource.pk,
        "title": resource.title,
        "kind": resource.kind,
        "size_bytes": resource.size_bytes,
        "original_name": resource.original_name,
        "is_link": is_link,
        "url": resource.url if is_link else None,
        "download_url": None if is_link else f"/api/v1/learn/resources/{resource.pk}/download/",
    }
