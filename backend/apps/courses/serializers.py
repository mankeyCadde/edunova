"""Public catalog serializers (Phase 4).

Field names mirror js/data.js so the existing pages can switch to the API with minimal changes
(Phase 5). Lesson *content* (video URL, body, takeaways, resources) is deliberately absent from
every serializer here: the catalog shows the outline only.
"""
from rest_framework import serializers

from apps.core.models import Testimonial

from .models import Category, Course, Lesson, Module


def _float_or_none(value):
    return float(value) if value is not None else None


class InstructorSummarySerializer(serializers.Serializer):
    """Embedded in courses: what a course card and the course hero need about the instructor."""

    id = serializers.IntegerField()
    name = serializers.CharField(source="full_name")
    title = serializers.SerializerMethodField()
    color = serializers.CharField(source="avatar_color")
    avatar_url = serializers.SerializerMethodField()

    def get_title(self, user) -> str:
        profile = getattr(user, "instructor_profile", None)
        return profile.headline if profile else ""

    def get_avatar_url(self, user) -> str | None:
        return user.avatar.url if user.avatar else None


class CategorySerializer(serializers.ModelSerializer):
    id = serializers.CharField(source="slug")
    courses = serializers.IntegerField(source="published_courses", read_only=True, default=0)

    class Meta:
        model = Category
        fields = ("id", "name", "name_so", "icon", "color", "courses")


class CourseListSerializer(serializers.ModelSerializer):
    """A course card (catalog, home page, related courses)."""

    description = serializers.CharField(source="subtitle")
    category = serializers.CharField(source="category.slug")
    category_name = serializers.CharField(source="category.name")
    instructor = serializers.IntegerField(source="instructor_id")
    instructor_info = InstructorSummarySerializer(source="instructor")
    hours = serializers.FloatField()
    lessons = serializers.IntegerField(source="lessons_count")
    rating = serializers.SerializerMethodField(help_text="Average rating, or null while there are no reviews.")
    reviews = serializers.IntegerField(source="rating_count")
    students = serializers.IntegerField(source="students_count")
    price = serializers.FloatField()
    featured = serializers.BooleanField(source="is_featured")
    updated = serializers.DateField(source="content_updated_on")
    thumbnail_url = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = ("id", "slug", "title", "description", "category", "category_name", "level", "instructor",
                  "instructor_info", "hours", "lessons", "rating", "reviews", "students", "price", "color", "icon",
                  "thumbnail_url", "featured", "updated")

    def get_rating(self, course) -> float | None:
        return _float_or_none(course.rating_avg)

    def get_thumbnail_url(self, course) -> str | None:
        return course.thumbnail.url if course.thumbnail else None


class LessonOutlineSerializer(serializers.ModelSerializer):
    """Outline only — never video_url, body, key_takeaways or resources."""

    duration = serializers.CharField(source="duration_label")

    class Meta:
        model = Lesson
        fields = ("id", "title", "type", "duration", "is_preview")


class ModuleOutlineSerializer(serializers.ModelSerializer):
    lessons = LessonOutlineSerializer(many=True)

    class Meta:
        model = Module
        fields = ("id", "title", "order", "lessons")


class InstructorDetailSerializer(InstructorSummarySerializer):
    bio = serializers.CharField()
    expertise = serializers.SerializerMethodField()
    courses = serializers.IntegerField(source="published_courses", default=0)
    students = serializers.IntegerField(source="total_students", default=0)
    rating = serializers.SerializerMethodField()

    def get_expertise(self, user) -> str:
        profile = getattr(user, "instructor_profile", None)
        return profile.expertise if profile else ""

    def get_rating(self, user) -> float | None:
        from .services import instructor_rating

        return instructor_rating(user)  # from course reviews (Phase 12)


class CourseDetailSerializer(CourseListSerializer):
    long_description = serializers.CharField(source="description")
    instructor_info = serializers.SerializerMethodField()
    curriculum = ModuleOutlineSerializer(source="modules", many=True)
    quizzes = serializers.SerializerMethodField()
    preview_lessons = serializers.SerializerMethodField()
    total_duration_seconds = serializers.IntegerField()
    published_at = serializers.DateTimeField()
    status = serializers.SerializerMethodField()

    class Meta(CourseListSerializer.Meta):
        fields = CourseListSerializer.Meta.fields + (
            "long_description", "language", "objectives", "requirements", "curriculum", "quizzes",
            "preview_lessons", "total_duration_seconds", "published_at", "status",
        )

    def get_instructor_info(self, course) -> dict:
        return InstructorDetailSerializer(self.context["instructor"]).data

    def _lessons(self, course):
        return [lesson for module in course.modules.all() for lesson in module.lessons.all()]

    def get_quizzes(self, course) -> int:
        return sum(1 for lesson in self._lessons(course) if lesson.type == Lesson.Type.QUIZ)

    def get_preview_lessons(self, course) -> int:
        return sum(1 for lesson in self._lessons(course) if lesson.is_preview)

    def get_status(self, course) -> str | None:
        # Only the owner and LMS admins see the workflow status (others only ever see published courses).
        return course.status if self.context.get("can_manage") else None


class PublicInstructorSerializer(InstructorDetailSerializer):
    """Home page "Learn from the best" cards (data.js instructors shape)."""


class TestimonialSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source="role_text")

    class Meta:
        model = Testimonial
        fields = ("id", "name", "role", "text", "rating")
