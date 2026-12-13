"""Student dashboard (student/dashboard.html) and the sidebar streak card, from the student's own records."""
from datetime import timedelta

from django.db.models import Avg, Q, Sum
from django.utils import timezone

from apps.assignments import services as assignment_services
from apps.courses.models import Course
from apps.learning import services_achievements as achievements
from apps.learning.models import Certificate, Enrollment, StudyActivity
from apps.learning.services import ACCESSIBLE_STATUSES
from apps.quizzes.models import Quiz, QuizAttempt

from .common import pct, start_of, today

DEADLINES = 5
QUIZ_TREND_DAYS = 30
FINISHED = (QuizAttempt.Status.SUBMITTED, QuizAttempt.Status.EXPIRED)


def streak_card(user) -> dict:
    """Light payload for the sidebar card on every student page."""
    days = achievements.study_days(user)
    return {"streak": achievements.streak(user), "studied_today": today() in days}


def _week(per_day, monday):
    return [round(per_day.get(monday + timedelta(days=i), 0) / 3600, 1) for i in range(7)]


def _quiz_trend(user):
    """Average score of quiz attempts finished in the last 30 days minus the 30 days before (points)."""
    now = timezone.now()
    recent, previous = now - timedelta(days=QUIZ_TREND_DAYS), now - timedelta(days=2 * QUIZ_TREND_DAYS)
    row = QuizAttempt.objects.filter(student=user, status__in=FINISHED, score_percent__isnull=False).aggregate(
        recent=Avg("score_percent", filter=Q(submitted_at__gte=recent)),
        previous=Avg("score_percent", filter=Q(submitted_at__gte=previous, submitted_at__lt=recent)))
    if row["recent"] is None or row["previous"] is None:
        return None
    return round(float(row["recent"] - row["previous"]))


def _deadlines(user, now):
    """Upcoming work: assignments still to submit (incl. overdue ones that accept late work) and quizzes that
    close soon and have not been finished yet."""
    rows = []
    assignments = list(assignment_services.student_assignments(user))
    states = assignment_services.states_for(user, assignments, now)
    for a in assignments:
        s = states[a.pk]
        if s.deadline is None or s.status == "graded":
            continue
        if (s.status == "late" and not s.can_submit) or (s.status == "submitted" and s.deadline < now):
            continue
        rows.append({"type": "assignment", "id": a.pk, "title": a.title, "course_title": a.course.title,
                     "due_at": s.deadline, "status": s.status})
    enrolled = Enrollment.objects.filter(student=user, course__status__in=ACCESSIBLE_STATUSES).values("course_id")
    finished = QuizAttempt.objects.filter(student=user, status__in=FINISHED).values("quiz_id")
    for q in (Quiz.objects.filter(course_id__in=enrolled, is_active=True, available_until__gt=now)
              .exclude(pk__in=finished).select_related("course")):
        rows.append({"type": "quiz", "id": q.pk, "title": q.title, "course_title": q.course.title,
                     "course_id": q.course_id, "due_at": q.available_until, "status": "quiz"})
    rows.sort(key=lambda r: r["due_at"])
    return rows[:DEADLINES]


def dashboard(user) -> dict:
    now, day = timezone.now(), today()
    enrollments = list(Enrollment.objects.filter(student=user).select_related("course"))
    month_start = start_of(day.replace(day=1))
    completed = sum(1 for e in enrollments if e.status == Enrollment.Status.COMPLETED)
    monday = day - timedelta(days=day.weekday())
    per_day = dict(StudyActivity.objects.filter(student=user, date__gte=monday - timedelta(days=7))
                   .values_list("date", "seconds"))
    this_week, last_week = _week(per_day, monday), _week(per_day, monday - timedelta(days=7))
    total_seconds = StudyActivity.objects.filter(student=user).aggregate(s=Sum("seconds"))["s"] or 0
    prefs = getattr(user, "preferences", None)  # missing row → the model default (10 h)
    goal = prefs.weekly_goal_hours if prefs is not None else 10
    week_hours = round(sum(this_week), 1)
    extra = achievements.extra_stats(user)
    streak = streak_card(user)
    resume = next((e for e in sorted(enrollments, key=lambda e: e.last_accessed_at or e.enrolled_at, reverse=True)
                   if e.status == Enrollment.Status.IN_PROGRESS and e.course.status in ACCESSIBLE_STATUSES), None)
    return {
        "first_name": user.first_name, "program": user.program, "university": user.university,
        "email_verified": user.email_verified,
        "weekly_goal_hours": goal, "week_hours": week_hours, "goal_percent": min(100, pct(week_hours, goal)),
        **streak,
        "xp": achievements.xp(user, extra),
        "certificates": Certificate.objects.filter(enrollment__student=user, revoked_at__isnull=True).count(),
        "enrolled": len(enrollments),
        "enrolled_this_month": sum(1 for e in enrollments if e.enrolled_at >= month_start),
        "completed": completed, "completion_rate": pct(completed, len(enrollments)),
        "total_hours": round(total_seconds / 3600, 1),
        "quiz_average": extra.get("quiz_average"), "quiz_trend": _quiz_trend(user),
        "activity": {"this_week": this_week, "last_week": last_week},
        "deadlines": _deadlines(user, now),
        "resume_course_id": resume.course_id if resume else None,
    }


def recommended(user, limit=4):
    """Published courses the student is not enrolled in: their categories first, then the most popular."""
    from apps.courses.views import card_queryset

    mine = Enrollment.objects.filter(student=user)
    categories = set(Course.objects.filter(pk__in=mine.values("course_id")).values_list("category_id", flat=True))
    pool = list(card_queryset().exclude(pk__in=mine.values("course_id"))
                .order_by("-students_count", "-rating_count", "pk")[:50])
    pool.sort(key=lambda c: (c.category_id not in categories,))
    return pool[:limit]
