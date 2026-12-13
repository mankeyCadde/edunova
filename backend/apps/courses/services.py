"""Course catalog business rules (Phase 4)."""
import re

from django.db.models import Sum
from django.utils.text import slugify

from .models import Course, Lesson

_CLOCK = re.compile(r"^(\d{1,2}):(\d{2})$")
_MINUTES = re.compile(r"^(\d+)\s*min$", re.I)
_QUESTIONS = re.compile(r"^(\d+)\s*Qs$", re.I)


def parse_duration_label(label: str) -> int:
    """Seconds for the duration labels the frontend uses: "12:30" (video), "8 min" (reading),
    "10 Qs" (quiz: estimated 1 minute per question), "Project" (assignment: 0, untimed)."""
    label = (label or "").strip()
    if m := _CLOCK.match(label):
        return int(m.group(1)) * 60 + int(m.group(2))
    if m := _MINUTES.match(label):
        return int(m.group(1)) * 60
    if m := _QUESTIONS.match(label):
        return int(m.group(1)) * 60
    return 0


def recompute_course_stats(course: Course) -> Course:
    """Recount lessons and total duration from the real lesson rows."""
    lessons = Lesson.objects.filter(module__course=course)
    course.lessons_count = lessons.count()
    course.total_duration_seconds = lessons.aggregate(total=Sum("duration_seconds"))["total"] or 0
    Course.objects.filter(pk=course.pk).update(
        lessons_count=course.lessons_count, total_duration_seconds=course.total_duration_seconds
    )
    return course


def recompute_rating(course_id) -> None:
    """Course.rating_avg / rating_count from the real CourseReview rows (Phase 12). Null while there are none."""
    from decimal import ROUND_HALF_UP, Decimal

    from django.db.models import Avg, Count

    from .models import CourseReview

    agg = CourseReview.objects.filter(course_id=course_id).aggregate(avg=Avg("rating"), n=Count("id"))
    avg = (Decimal(str(agg["avg"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if agg["n"] else None)
    Course.objects.filter(pk=course_id).update(rating_avg=avg, rating_count=agg["n"])


def instructor_rating(user) -> float | None:
    """Weighted average of the instructor's published courses' ratings (needs instructors_with_stats())."""
    total = getattr(user, "rating_total", None)
    if not total:
        return None
    return round(float(user.rating_points) / total, 1)


def unique_course_slug(title: str, exclude_pk=None) -> str:
    base = slugify(title)[:120] or "course"
    slug, n = base, 2
    qs = Course.objects.all()
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    while qs.filter(slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def instructors_with_stats():
    """Active instructors annotated with their published-course count and total students."""
    from django.contrib.auth import get_user_model
    from django.db.models import Count, DecimalField, F, Q

    User = get_user_model()
    published = Q(courses_taught__status=Course.Status.PUBLISHED)
    return (
        User.objects.filter(role="instructor", status="active", deleted_at__isnull=True)
        .select_related("instructor_profile")
        .annotate(published_courses=Count("courses_taught", filter=published, distinct=True),
                  total_students=Sum("courses_taught__students_count", filter=published, default=0),
                  # Phase 12: instructor rating = review-weighted average of their published courses
                  rating_points=Sum(F("courses_taught__rating_avg") * F("courses_taught__rating_count"), filter=published,
                                    output_field=DecimalField(max_digits=14, decimal_places=2), default=0),
                  rating_total=Sum("courses_taught__rating_count", filter=published, default=0))
    )
