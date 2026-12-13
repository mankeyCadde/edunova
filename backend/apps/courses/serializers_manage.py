"""Course management serializers (Phase 6): instructor course builder + admin management.

Validation mirrors the course builder's form rules (create-course.html) so the server rejects
exactly what the page would, plus everything a crafted request could try.
"""
import re
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import COLOR_CHOICES, Category, Course, CourseReviewDecision, Lesson, LessonResource, Module
from .serializers import InstructorSummarySerializer
from .video import MESSAGE as VIDEO_MESSAGE
from .video import parse_video_url

DURATION_RE = re.compile(r"^(\d{1,2}:\d{2}|\d+ ?min|Project|\d+ Qs)$")  # same pattern as the lesson modal
ICON_RE = re.compile(r"^bi-[a-z0-9-]{1,40}$")
def text_item():
    """A fresh child field per list (a DRF field instance can belong to one parent only)."""
    # Blank entries are allowed here and dropped in validate() (the builder starts with an empty field).
    return serializers.CharField(max_length=200, trim_whitespace=True, allow_blank=True)


def https_url(value):
    if value and urlsplit(value).scheme != "https":
        raise serializers.ValidationError("Use an https:// link.")
    return value


def approved_video(value):
    """U33: https YouTube/Vimeo links only (no uploads, no other hosts)."""
    if value and parse_video_url(value) is None:
        raise serializers.ValidationError(VIDEO_MESSAGE)
    return value


class ResourceSerializer(serializers.ModelSerializer):
    """A learning material as the course owner sees it. Files never expose their storage path."""

    has_file = serializers.SerializerMethodField()

    class Meta:
        model = LessonResource
        fields = ("id", "title", "kind", "original_name", "size_bytes", "url", "has_file", "order")
        read_only_fields = ("kind", "original_name", "size_bytes", "has_file")

    def get_has_file(self, obj) -> bool:
        return bool(obj.file)


class LessonManageSerializer(serializers.ModelSerializer):
    duration = serializers.CharField(source="duration_label", max_length=20)
    video_url = serializers.URLField(required=False, allow_blank=True, max_length=500, validators=[approved_video])
    key_takeaways = serializers.ListField(child=serializers.CharField(max_length=300), required=False, max_length=10)
    resources = ResourceSerializer(many=True, read_only=True)
    module = serializers.PrimaryKeyRelatedField(queryset=Module.objects.all(), required=False,
                                                help_text="Move the lesson to another module of the same course")

    class Meta:
        model = Lesson
        fields = ("id", "module", "title", "type", "duration", "duration_seconds", "is_preview", "video_url", "body",
                  "key_takeaways", "order", "resources")
        read_only_fields = ("duration_seconds", "order")
        extra_kwargs = {"title": {"min_length": 3, "max_length": 150}, "body": {"required": False, "max_length": 50000}}

    def validate_duration(self, value):
        if not DURATION_RE.match(value.strip()):
            raise serializers.ValidationError('Use 12:30, 8 min, 10 Qs or Project.')
        return value.strip()


class ModuleManageSerializer(serializers.ModelSerializer):
    lessons = LessonManageSerializer(many=True, read_only=True)

    class Meta:
        model = Module
        fields = ("id", "title", "order", "lessons")
        read_only_fields = ("order",)
        extra_kwargs = {"title": {"min_length": 1, "max_length": 120}}


class CourseWriteSerializer(serializers.ModelSerializer):
    """Create (draft) / update the course basics (builder step 1, the instructor's edit modal)."""

    category = serializers.SlugRelatedField(slug_field="slug", queryset=Category.objects.all())
    objectives = serializers.ListField(child=text_item(), required=False, max_length=20)
    requirements = serializers.ListField(child=text_item(), required=False, max_length=20)
    price = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=0, max_value=500)
    color = serializers.ChoiceField(choices=COLOR_CHOICES, required=False)
    instructor = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(role="instructor", status="active"), required=False,
        help_text="LMS administrators only: the instructor who owns the course",
    )

    class Meta:
        model = Course
        fields = ("title", "subtitle", "description", "category", "level", "language", "price", "color", "icon",
                  "objectives", "requirements", "instructor")
        extra_kwargs = {
            "title": {"min_length": 10, "max_length": 120},
            "subtitle": {"min_length": 30, "max_length": 300},
            "description": {"required": False, "max_length": 10000},
        }

    def validate_icon(self, value):
        if not ICON_RE.match(value):
            raise serializers.ValidationError("Use a Bootstrap Icons class, e.g. bi-code-slash.")
        return value

    def validate(self, attrs):
        for key in ("objectives", "requirements"):
            if key in attrs:
                attrs[key] = [item.strip() for item in attrs[key] if item and item.strip()]
        return attrs


class DecisionSerializer(serializers.ModelSerializer):
    reviewer = serializers.CharField(source="reviewer.full_name", default=None)

    class Meta:
        model = CourseReviewDecision
        fields = ("decision", "reason", "message", "reviewer", "created_at")


class ManageCourseListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display")
    category = serializers.CharField(source="category.slug")
    category_name = serializers.CharField(source="category.name")
    instructor_info = InstructorSummarySerializer(source="instructor")
    modules = serializers.IntegerField(source="module_count", default=0)
    lessons = serializers.IntegerField(source="lessons_count")
    students = serializers.IntegerField(source="students_count")
    rating = serializers.SerializerMethodField()
    price = serializers.FloatField()
    hours = serializers.FloatField()
    featured = serializers.BooleanField(source="is_featured")
    thumbnail_url = serializers.SerializerMethodField()
    last_decision = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = ("id", "title", "slug", "subtitle", "status", "status_label", "category", "category_name", "level",
                  "language", "price", "color", "icon", "thumbnail_url", "modules", "lessons", "hours", "students",
                  "rating", "featured", "instructor_info", "submitted_at", "published_at", "updated_at", "last_decision")

    def get_rating(self, course) -> float | None:
        return float(course.rating_avg) if course.rating_avg is not None else None

    def get_thumbnail_url(self, course) -> str | None:
        return course.thumbnail.url if course.thumbnail else None

    def get_last_decision(self, course) -> dict | None:
        decision = course.review_decisions.first()
        return DecisionSerializer(decision).data if decision else None


class ManageCourseDetailSerializer(ManageCourseListSerializer):
    curriculum = ModuleManageSerializer(source="modules", many=True, read_only=True)
    submission_problems = serializers.SerializerMethodField()

    class Meta(ManageCourseListSerializer.Meta):
        fields = ManageCourseListSerializer.Meta.fields + (
            "description", "objectives", "requirements", "curriculum", "submission_problems")

    def get_submission_problems(self, course) -> list[str]:
        from .workflow import submission_problems

        return submission_problems(course)


# --- Request bodies -------------------------------------------------------------------------------------------------

class CurriculumLessonInput(serializers.Serializer):
    id = serializers.IntegerField(required=False, allow_null=True)
    title = serializers.CharField(min_length=3, max_length=150)
    type = serializers.ChoiceField(choices=Lesson.Type.choices)
    duration = serializers.CharField(max_length=20)
    is_preview = serializers.BooleanField(default=False)
    video_url = serializers.URLField(required=False, allow_blank=True, max_length=500, validators=[approved_video])

    def validate_duration(self, value):
        if not DURATION_RE.match(value.strip()):
            raise serializers.ValidationError('Use 12:30, 8 min, 10 Qs or Project.')
        return value.strip()

    def to_internal_value(self, data):
        values = super().to_internal_value(data)
        values["duration_label"] = values.pop("duration")
        return values


class CurriculumModuleInput(serializers.Serializer):
    id = serializers.IntegerField(required=False, allow_null=True)
    title = serializers.CharField(min_length=1, max_length=120)
    lessons = CurriculumLessonInput(many=True, required=False, default=list)


class CurriculumInput(serializers.Serializer):
    modules = CurriculumModuleInput(many=True)


class RejectInput(serializers.Serializer):
    reason = serializers.ChoiceField(choices=CourseReviewDecision.Reason.choices)
    message = serializers.CharField(min_length=15, max_length=2000)


class ReorderInput(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), min_length=1, max_length=500)


class ResourceLinkInput(serializers.Serializer):
    title = serializers.CharField(max_length=150)
    url = serializers.URLField(max_length=200, validators=[https_url])
