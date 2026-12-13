"""Instructor dashboard, students list/detail and analytics. Only the signed-in instructor's own courses."""
from datetime import timedelta

from django.db.models import Avg, Case, Count, F, FloatField, IntegerField, Q, Sum, Value, When
from django.db.models.functions import Least
from django.utils import timezone

from apps.assignments import services as assignment_services
from apps.assignments.models import Submission
from apps.communication.models import DiscussionThread
from apps.courses.models import Course, CourseReview, CourseRevision
from apps.gradebook import services as gradebook
from apps.learning.models import Enrollment, LessonProgress, SimulatedPurchase
from apps.quizzes.models import QuizAttempt

from .common import REAL_REVENUE, month_starts, pct, per_month, start_of, today

INACTIVE_DAYS = 7         # "inactive students" on the dashboard
AT_RISK_DAYS = 14         # at risk: not completed and no activity for 14+ days …
AT_RISK_GRADE = 60        # … or a final grade below 60 (D/F)
FEED_SIZE = 8
SCORE_BUCKETS = [("0–49", 0, 50), ("50–59", 50, 60), ("60–69", 60, 70), ("70–79", 70, 80), ("80–89", 80, 90),
                 ("90–100", 90, 101)]
PROGRESS_BUCKETS = [("Not started", None, None), ("1–25% complete", 1, 25), ("26–50% complete", 26, 50),
                    ("51–75% complete", 51, 75), ("76–99% complete", 76, 99), ("Completed", 100, 100)]
FINISHED = (QuizAttempt.Status.SUBMITTED, QuizAttempt.Status.EXPIRED)


def courses_of(user):
    return Course.objects.filter(instructor=user)


def enrollments_of(user, course_id=None):
    qs = Enrollment.objects.filter(course__instructor=user)
    return qs.filter(course_id=course_id) if course_id else qs


def _last_active(e):
    return e.last_accessed_at


def _is_inactive(e, now, days):
    if e.status == Enrollment.Status.COMPLETED:
        return False
    return (e.last_accessed_at or e.enrolled_at) < now - timedelta(days=days)


def _at_risk(e, grade, now):
    return e.status != Enrollment.Status.COMPLETED and (
        _is_inactive(e, now, AT_RISK_DAYS) or (grade is not None and grade < AT_RISK_GRADE))


def student_rows(user, course_id=None):
    """One row per enrollment in the instructor's courses, with the §4.10 final grade (constant queries)."""
    now = timezone.now()
    enrollments = list(enrollments_of(user, course_id).select_related("student", "course")
                       .order_by("-last_accessed_at", "-enrolled_at", "-pk"))
    finals = gradebook.finals(enrollments)
    rows = []
    for e in enrollments:
        grade = finals.get(e.pk)
        rows.append({
            "enrollment_id": e.pk,
            "student": {"id": e.student_id, "name": e.student.full_name, "email": e.student.email,
                        "avatar_color": e.student.avatar_color},
            "course": {"id": e.course_id, "title": e.course.title},
            "progress": e.progress, "status": e.status, "enrolled_at": e.enrolled_at,
            "completed_at": e.completed_at, "last_active_at": _last_active(e),
            "grade": grade, "letter": gradebook.letter(grade), "at_risk": _at_risk(e, grade, now),
        })
    return rows


def students_summary(rows):
    now = timezone.now()
    week = now - timedelta(days=7)
    grades = [r["grade"] for r in rows if r["grade"] is not None]
    return {
        "enrolled": len(rows),
        "students": len({r["student"]["id"] for r in rows}),
        "active_this_week": len({r["student"]["id"] for r in rows if r["last_active_at"] and r["last_active_at"] >= week}),
        "average_grade": round(sum(grades) / len(grades)) if grades else None,
        "at_risk": sum(1 for r in rows if r["at_risk"]),
    }


def student_detail(user, enrollment_id):
    e = (enrollments_of(user).select_related("student", "course").filter(pk=enrollment_id).first())
    if e is None:
        return None
    items = gradebook.items_for([e.course_id])
    row = gradebook.compute([e], items)[e.pk]
    lessons_done = LessonProgress.objects.filter(enrollment=e, completed=True).count()
    return {
        "enrollment_id": e.pk,
        "student": {"id": e.student_id, "name": e.student.full_name, "email": e.student.email,
                    "avatar_color": e.student.avatar_color},
        "course": {"id": e.course_id, "title": e.course.title, "lessons": e.course.lessons_count},
        "progress": e.progress, "status": e.status, "enrolled_at": e.enrolled_at, "completed_at": e.completed_at,
        "last_active_at": e.last_accessed_at, "lessons_completed": lessons_done,
        "grade": row.final, "letter": gradebook.letter(row.final),
        "items": [{"type": i.type, "id": i.id, "title": i.title,
                   "score": float(row.cells[i.key].effective) if row.cells[i.key].effective is not None else None,
                   "overridden": row.cells[i.key].override is not None} for i in items[e.course_id]],
    }


def _feed(user):
    """Latest events across the instructor's courses (one bounded query per event type)."""
    events = []
    mine = Q(course__instructor=user)
    for e in Enrollment.objects.filter(mine).select_related("student", "course").order_by("-enrolled_at")[:FEED_SIZE]:
        events.append(("enrolled", e.enrolled_at, e.student.full_name, e.course.title, None))
    for e in (Enrollment.objects.filter(mine, completed_at__isnull=False).select_related("student", "course")
              .order_by("-completed_at")[:FEED_SIZE]):
        events.append(("completed", e.completed_at, e.student.full_name, e.course.title, None))
    for s in (Submission.objects.filter(assignment__course__instructor=user, submitted_at__isnull=False)
              .exclude(status__in=[Submission.Status.DRAFT, Submission.Status.WITHDRAWN])
              .select_related("student", "assignment").order_by("-submitted_at")[:FEED_SIZE]):
        events.append(("submitted", s.submitted_at, s.student.full_name, s.assignment.title, None))
    for r in CourseReview.objects.filter(mine).select_related("student", "course").order_by("-created_at")[:FEED_SIZE]:
        events.append(("reviewed", r.created_at, r.student.full_name, r.course.title, r.rating))
    for t in (DiscussionThread.objects.filter(lesson__module__course__instructor=user).exclude(author=user)
              .select_related("author", "lesson").order_by("-created_at")[:FEED_SIZE]):
        events.append(("asked", t.created_at, t.author.full_name, t.lesson.title, None))
    events.sort(key=lambda x: x[1], reverse=True)
    return [{"type": k, "at": at, "who": who, "what": what, "rating": rating} for k, at, who, what, rating in events[:FEED_SIZE]]


def _progress_buckets(enrollments):
    out = []
    for label, low, high in PROGRESS_BUCKETS:
        if low is None:
            n = enrollments.filter(status=Enrollment.Status.NOT_STARTED).count()
        elif low == 100:
            n = enrollments.filter(status=Enrollment.Status.COMPLETED).count()
        else:
            n = enrollments.exclude(status__in=[Enrollment.Status.NOT_STARTED, Enrollment.Status.COMPLETED]).filter(
                progress__gte=low, progress__lte=high).count()
        out.append({"label": label, "count": n})
    return out


def dashboard(user) -> dict:
    now, day = timezone.now(), today()
    month_start = start_of(day.replace(day=1))
    courses = courses_of(user)
    by_status = dict(courses.values_list("status").annotate(n=Count("pk")))
    enrollments = enrollments_of(user)
    totals = enrollments.aggregate(
        all=Count("pk"), students=Count("student", distinct=True),
        completed=Count("pk", filter=Q(status=Enrollment.Status.COMPLETED)),
        new=Count("pk", filter=Q(enrolled_at__gte=month_start)),
        before=Count("pk", filter=Q(enrolled_at__lt=month_start)),
        completed_before=Count("pk", filter=Q(completed_at__lt=month_start)))
    rate = pct(totals["completed"], totals["all"])
    rate_before = (totals["completed_before"] * 100 / totals["before"]) if totals["before"] else None
    reviews = CourseReview.objects.filter(course__instructor=user, course__status=Course.Status.PUBLISHED)
    rating = reviews.aggregate(avg=Avg("rating"))["avg"]  # weighted by review count, same rule as the catalog
    pending_courses = list(courses.filter(status=Course.Status.PENDING).values_list("title", flat=True))
    pending_changes = list(CourseRevision.objects.filter(course__instructor=user, status="pending")
                           .values_list("course__title", flat=True))
    to_grade = assignment_services.managed_submissions(user).filter(status=Submission.Status.SUBMITTED)
    oldest = to_grade.order_by("submitted_at").values_list("submitted_at", flat=True).first()
    inactive = sum(1 for e in enrollments.only("status", "last_accessed_at", "enrolled_at")
                   if _is_inactive(e, now, INACTIVE_DAYS))
    perf = (courses.exclude(status=Course.Status.ARCHIVED)
            .annotate(n=Count("enrollments"), done=Count("enrollments", filter=Q(enrollments__status="completed")))
            .order_by("-students_count", "title"))
    return {
        "first_name": user.first_name, "display_name": user.full_name,
        "courses": {"total": sum(by_status.values()), "by_status": by_status},
        "students": totals["students"], "enrollments": totals["all"], "new_this_month": totals["new"],
        "growth_percent": round(totals["new"] * 100 / totals["before"], 1) if totals["before"] else None,
        "rating": round(float(rating), 2) if rating is not None else None, "reviews": reviews.count(),
        "completion_rate": rate,
        "completion_change": round(rate - rate_before, 1) if rate_before is not None else None,
        "enrollments_per_month": per_month(enrollments, "enrolled_at", 12),
        "attention": {
            "to_grade": to_grade.count(), "oldest_submission_at": oldest,
            "awaiting_approval": len(pending_courses) + len(pending_changes),
            "awaiting_titles": [*pending_courses, *[f"{t} (update)" for t in pending_changes]][:3],
            "inactive_students": inactive,
        },
        "performance": [{"id": c.pk, "title": c.title, "color": c.color, "icon": c.icon,
                         "thumbnail_url": c.thumbnail.url if c.thumbnail else None, "status": c.status,
                         "students": c.n, "completion": pct(c.done, c.n) if c.n else None,
                         "rating": float(c.rating_avg) if c.rating_avg is not None else None} for c in perf],
        "activity": _feed(user),
        "progress_distribution": _progress_buckets(enrollments),
    }


def analytics(user, course_id=None, months=12) -> dict:
    """instructor/analytics.html: scope = one of the instructor's courses or all of them; range in months."""
    courses = courses_of(user)
    enrollments = enrollments_of(user, course_id)
    since = start_of(month_starts(months)[0])
    series = per_month(enrollments, "enrolled_at", months)
    totals = enrollments.aggregate(all=Count("pk"), done=Count("pk", filter=Q(status=Enrollment.Status.COMPLETED)))

    progress = LessonProgress.objects.filter(enrollment__in=enrollments)
    watched = Case(When(completed=True, then=F("lesson__duration_seconds")),
                   default=Least(F("position_seconds"), F("lesson__duration_seconds")), output_field=IntegerField())
    watch = progress.filter(lesson__duration_seconds__gt=0).aggregate(seconds=Sum(watched),
                                                                      learners=Count("enrollment", distinct=True))
    avg_watch_minutes = round(watch["seconds"] / 60 / watch["learners"]) if watch["learners"] else None

    attempts = QuizAttempt.objects.filter(quiz__course__instructor=user, status__in=FINISHED, score_percent__isnull=False)
    if course_id:
        attempts = attempts.filter(quiz__course_id=course_id)
    buckets = attempts.aggregate(**{f"b{i}": Count("pk", filter=Q(score_percent__gte=lo, score_percent__lt=hi))
                                    for i, (_, lo, hi) in enumerate(SCORE_BUCKETS)})

    share = Case(When(completed=True, then=Value(100.0)),
                 When(lesson__duration_seconds__gt=0,
                      then=Least(F("position_seconds") * 100.0 / F("lesson__duration_seconds"), Value(100.0))),
                 default=Value(0.0), output_field=FloatField())
    top = (progress.values("lesson_id", "lesson__title").annotate(views=Count("pk"), completion=Avg(share))
           .order_by("-views", "lesson__title")[:5])

    by_course = (courses.filter(status__in=[Course.Status.PUBLISHED, Course.Status.ARCHIVED])
                 .annotate(n=Count("enrollments"), done=Count("enrollments", filter=Q(enrollments__status="completed")))
                 .order_by("-n", "title"))
    sales = SimulatedPurchase.objects.filter(course__instructor=user, created_at__gte=since)
    if course_id:
        sales = sales.filter(course_id=course_id)
    sold = sales.aggregate(total=Sum("list_price"), count=Count("pk"))
    return {
        "months": months, "course_id": course_id,
        "new_enrollments": sum(r["count"] for r in series), "enrollments_per_month": series,
        "completion_rate": pct(totals["done"], totals["all"]),
        "avg_watch_minutes": avg_watch_minutes,
        "revenue": REAL_REVENUE,
        "simulated_sales": float(sold["total"] or 0), "simulated_sales_count": sold["count"],
        "completion_by_course": [{"id": c.pk, "title": c.title, "completion": pct(c.done, c.n), "enrollments": c.n}
                                 for c in by_course],
        "score_distribution": [{"label": label, "count": buckets[f"b{i}"]} for i, (label, _, _) in enumerate(SCORE_BUCKETS)],
        "top_lessons": [{"id": r["lesson_id"], "title": r["lesson__title"], "views": r["views"],
                         "completion": round(r["completion"] or 0)} for r in top],
        "courses": [{"id": c.pk, "title": c.title} for c in by_course],
    }
