"""Demo seeder for learning (Phase 7) — DEMO DATABASE ONLY (seed_demo refuses the real database).

The demo student's courses follow js/data.js `enrollments` (progress is produced by really
completing lessons, so the percentages are computed, not typed in). Other demo students get a few
enrollments so course student counts are real numbers. Every course is free (U137): enrollments
go through the normal free enrollment. Idempotent: re-running changes nothing that already exists.
"""
from datetime import timedelta

from django.utils import timezone

from apps.courses.models import Course, Lesson

from . import services
from .models import CourseBookmark, Enrollment, LessonBookmark, LessonNote, LessonProgress, StudyActivity

# (course id, share of lessons completed, last access: days ago) — js/data.js enrollments
STUDENT_ENROLLMENTS = [(1, 0.68, 0.08), (2, 0.34, 1), (3, 1.0, 21), (9, 0.12, 4), (8, 1.0, 30), (14, 0.0, None)]
# other demo students: (user key, [(course id, share completed)])
OTHER_ENROLLMENTS = [
    ("fartun", [(1, 0.9), (3, 0.5), (11, 0.2)]),
    ("layla", [(3, 1.0), (13, 0.25), (1, 0.1)]),
    ("ifrah", [(2, 0.6), (10, 0.3)]),
    ("nimco", [(5, 0.4), (8, 0.8), (1, 0.0)]),
    ("bashir", [(1, 0.45), (9, 0.2), (14, 0.7)]),
    ("sagal", [(6, 0.15), (11, 1.0)]),
    ("omar", [(4, 0.3), (7, 0.1), (2, 0.05)]),
]
NOTES = [("Flexbox Layouts in Practice", 192, "justify-content = main axis, align-items = cross axis."),
         ("Flexbox Layouts in Practice", 580, "Use flex: 1 to make items share remaining space equally.")]
COURSE_BOOKMARKS = [2, 7, 6]                     # LMS.bookmarks default in the prototype
LESSON_BOOKMARKS = [(1, "Flexbox Layouts in Practice"), (1, "Forms and Input Types")]
WEEK_HOURS = [1.5, 2.2, 0.8, 3.1, 2.4, 4.0, 1.2]  # js/data.js activity, oldest day first


def _enroll(ctx, user, course_id, share, days_ago=None):
    course = Course.objects.filter(pk=course_id, status=Course.Status.PUBLISHED).first()
    if course is None or user is None or not services.is_active_student(user):
        return None
    enrollment = Enrollment.objects.filter(student=user, course=course).first()
    if enrollment is not None:
        ctx.count("enrollments", False)
        return enrollment
    enrollment = services.enroll(user, course.pk)
    ctx.count("enrollments", True)
    lessons = list(Lesson.objects.filter(module__course=course).order_by("module__order", "order"))
    for lesson in lessons[: round(len(lessons) * share)]:
        services.complete_lesson(enrollment, lesson)
    if 0 < share < 1 and lessons:  # resume point = the next lesson, as if the student stopped there
        services.open_lesson(enrollment, lessons[min(len(lessons) - 1, round(len(lessons) * share))])
    if days_ago is not None:
        when = timezone.now() - timedelta(days=days_ago)
        Enrollment.objects.filter(pk=enrollment.pk).update(last_accessed_at=when)
        LessonProgress.objects.filter(enrollment=enrollment).update(last_viewed_at=when)
        Enrollment.objects.filter(pk=enrollment.pk, completed_at__isnull=False).update(completed_at=when)
    return enrollment


def run(ctx):
    student = ctx.users.get("student")
    for course_id, share, days_ago in STUDENT_ENROLLMENTS:
        _enroll(ctx, student, course_id, share, days_ago)
    for key, rows in OTHER_ENROLLMENTS:
        for course_id, share in rows:
            _enroll(ctx, ctx.users.get(key), course_id, share, days_ago=(course_id % 5) + 1)

    if student is None:
        return
    for title, seconds, text in NOTES:
        lesson = Lesson.objects.filter(module__course_id=1, title=title).first()
        if lesson:
            _, created = LessonNote.objects.get_or_create(student=student, lesson=lesson, timestamp_seconds=seconds,
                                                          defaults={"text": text})
            ctx.count("notes", created)
    for course_id in COURSE_BOOKMARKS:
        if Course.objects.filter(pk=course_id, status=Course.Status.PUBLISHED).exists():
            _, created = CourseBookmark.objects.get_or_create(student=student, course_id=course_id)
            ctx.count("bookmarks", created)
    for course_id, title in LESSON_BOOKMARKS:
        lesson = Lesson.objects.filter(module__course_id=course_id, title=title).first()
        if lesson:
            _, created = LessonBookmark.objects.get_or_create(student=student, lesson=lesson)
            ctx.count("bookmarks", created)
    today = services.platform_today()
    for offset, hours in enumerate(reversed(WEEK_HOURS)):
        _, created = StudyActivity.objects.get_or_create(student=student, date=today - timedelta(days=offset),
                                                         defaults={"seconds": round(hours * 3600)})
        ctx.count("study days", created)
