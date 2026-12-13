"""Achievements, study streak and XP (Phase 12).

* The catalogue lives here (no reference rows in the database). Earned achievements are
  UserAchievement rows, unique per (user, code): awarding twice changes nothing.
* Rules are evaluated on events: lesson completed, study time recorded, course completed,
  certificate issued (this app) and quiz submitted (the quizzes app calls award(); learning never
  imports later apps).
* Streak = consecutive study days in the PLATFORM time zone, ending today, or yesterday when the
  student has not studied yet today (the streak survives until the day ends). A study day is a day
  with recorded study time or a completed lesson.
* XP is derived from real records on every read (nothing to tamper with): see xp().
"""
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.services import get_platform_settings

from .models import Enrollment, LessonProgress, StudyActivity, UserAchievement

C = UserAchievement.Code
# code -> (title, description, icon, tone, xp)
ACHIEVEMENTS = {
    C.FIRST_LESSON: ("First steps", "Complete your first lesson", "bi-flag", "primary", 20),
    C.STREAK_7: ("7-day streak", "Study 7 days in a row", "bi-fire", "warning", 100),
    C.PERFECT_SCORE: ("Perfect score", "Score 100% on a quiz", "bi-bullseye", "success", 100),
    C.FAST_LEARNER: ("Fast learner", "Finish a course in under 3 weeks", "bi-rocket-takeoff", "primary", 150),
    C.NIGHT_OWL: ("Night owl", "Complete 10 lessons after 10 PM", "bi-moon-stars", "navy", 50),
    C.CERTIFIED: ("Certified", "Earn your first certificate", "bi-award", "success", 100),
}
XP_PER_LESSON = 10
XP_PER_COURSE = 100
STREAK_GOAL = 7
FAST_LEARNER_DAYS = 21
NIGHT_OWL_LESSONS = 10
NIGHT_START, NIGHT_END = 22, 5  # 22:00–04:59 platform time

# Later apps add XP and progress stats without learning importing them: callables (user) -> dict.
# quizzes: {"xp": …, "quizzes_passed": …, "quizzes_taken": …, "quiz_average": …}
stat_providers: list = []
# Later apps' rule re-checks for evaluate() (quizzes: perfect score), so learning never imports them.
evaluators: list = []


def zone():
    try:
        return ZoneInfo(get_platform_settings().timezone)
    except Exception:  # noqa: BLE001
        return ZoneInfo("UTC")


def award(user, code, detail="", when=None) -> bool:
    """Idempotent. True when newly earned."""
    if code not in ACHIEVEMENTS or getattr(user, "role", None) != "student":
        return False
    if UserAchievement.objects.filter(user=user, code=code).exists():
        return False
    try:
        with transaction.atomic():
            UserAchievement.objects.create(user=user, code=code, earned_at=when or timezone.now(), detail=detail[:200])
    except IntegrityError:  # earned in a parallel request
        return False
    return True


# --- Streak -------------------------------------------------------------------------------------------------------

def study_days(user, since=None) -> set:
    tz = zone()
    days = set(StudyActivity.objects.filter(student=user, seconds__gt=0).values_list("date", flat=True))
    done = LessonProgress.objects.filter(enrollment__student=user, completed=True, completed_at__isnull=False)
    if since:
        done = done.filter(completed_at__gte=since)
    days |= {t.astimezone(tz).date() for t in done.values_list("completed_at", flat=True)}
    return days


def streak(user, now=None) -> int:
    today = (now or timezone.now()).astimezone(zone()).date()
    days = study_days(user)
    day = today if today in days else today - timedelta(days=1)
    count = 0
    while day in days:
        count += 1
        day -= timedelta(days=1)
    return count


# --- Rules ------------------------------------------------------------------------------------------------------

def check_streak(user):
    if not UserAchievement.objects.filter(user=user, code=C.STREAK_7).exists() and streak(user) >= STREAK_GOAL:
        award(user, C.STREAK_7, detail=f"Studied {STREAK_GOAL} days in a row")


def on_lesson_completed(enrollment, lesson):
    user = enrollment.student
    award(user, C.FIRST_LESSON, detail=lesson.title)
    if not UserAchievement.objects.filter(user=user, code=C.NIGHT_OWL).exists():
        tz = zone()
        times = LessonProgress.objects.filter(enrollment__student=user, completed=True).values_list("completed_at", flat=True)
        night = sum(1 for t in times if t and (t.astimezone(tz).hour >= NIGHT_START or t.astimezone(tz).hour < NIGHT_END))
        if night >= NIGHT_OWL_LESSONS:
            award(user, C.NIGHT_OWL, detail=f"{night} lessons completed after 10 PM")
    check_streak(user)


def on_course_completed(enrollment):
    if enrollment.completed_at and enrollment.completed_at - enrollment.enrolled_at < timedelta(days=FAST_LEARNER_DAYS):
        award(enrollment.student, C.FAST_LEARNER, detail=enrollment.course.title)


# --- Read side ----------------------------------------------------------------------------------------------------

def achievements(user) -> list:
    earned = {a.code: a for a in UserAchievement.objects.filter(user=user)}
    rows = []
    for code, (title, description, icon, tone, xp) in ACHIEVEMENTS.items():
        a = earned.get(code)
        rows.append({"code": code, "title": title, "description": description, "icon": icon, "tone": tone, "xp": xp,
                     "earned": a is not None, "earned_at": a.earned_at if a else None, "detail": a.detail if a else ""})
    rows.sort(key=lambda r: (not r["earned"], -(r["earned_at"].timestamp()) if r["earned_at"] else 0))
    return rows


def extra_stats(user) -> dict:
    out = {}
    for provider in stat_providers:
        out.update(provider(user) or {})
    return out


def xp(user, extra=None) -> int:
    """10 per completed lesson + 100 per completed course + the XP of earned achievements + later apps'
    points (quizzes: 25 per quiz passed)."""
    extra = extra if extra is not None else extra_stats(user)
    lessons = LessonProgress.objects.filter(enrollment__student=user, completed=True).count()
    courses = Enrollment.objects.filter(student=user, status=Enrollment.Status.COMPLETED).count()
    badges = sum(ACHIEVEMENTS[c][4] for c in UserAchievement.objects.filter(user=user).values_list("code", flat=True)
                 if c in ACHIEVEMENTS)
    return lessons * XP_PER_LESSON + courses * XP_PER_COURSE + badges + int(extra.get("xp", 0))


def evaluate(user):
    """Re-check every data-derived rule (demo seed, repairs). Event receivers cover normal use."""
    first = LessonProgress.objects.filter(enrollment__student=user, completed=True).order_by("completed_at").first()
    if first:
        on_lesson_completed(first.enrollment, first.lesson)
    for enrollment in Enrollment.objects.filter(student=user, status=Enrollment.Status.COMPLETED).select_related("course"):
        on_course_completed(enrollment)
    check_streak(user)
    for check in evaluators:
        check(user)
