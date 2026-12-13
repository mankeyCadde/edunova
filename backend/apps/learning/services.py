"""Enrollment, lesson access and progress rules (Phase 7) — BACKEND_PROGRESS.md §4.5.

Access to lesson content:
  * enrolled, active student + course published or archived  -> every lesson ("enrolled")
  * anyone (also anonymous) + lesson.is_preview + course published -> that lesson only ("preview");
    preview never includes downloadable materials and never records progress
  * the course owner / an LMS admin -> every lesson ("manager", read-only, no progress)
  * everyone else -> 404 if the course is not public, 403 (401 when anonymous) otherwise.

Archived courses stay available to students who were already enrolled (they are retired, not
removed). A course taken back to draft/pending/rejected is unavailable to everyone but its
managers until it is published again (U51; the versioning plan U43 removes that gap).
"""
import math
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.dispatch import Signal
from django.utils import timezone
from rest_framework.exceptions import NotAuthenticated, NotFound, PermissionDenied

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.services import get_platform_settings
from apps.courses.models import Course, Lesson
from apps.courses.permissions import can_manage_course
from apps.courses.workflow import Conflict

from .models import Enrollment, LessonProgress, SimulatedPurchase, StudyActivity

A = AuditLog.Action
S = Course.Status
ACCESSIBLE_STATUSES = (S.PUBLISHED, S.ARCHIVED)

# Phase 10 (notifications) subscribes to these.
student_enrolled = Signal()   # kwargs: enrollment
lesson_completed = Signal()   # kwargs: enrollment, lesson
course_completed = Signal()   # kwargs: enrollment
# Sent by the certificates feature (Phase 12) when a certificate is issued; notifications (Phase 10) listen.
certificate_earned = Signal()  # kwargs: enrollment, code (the certificate's public identifier)

# Rules from later apps that keep a lesson from being completed by hand. Each is a callable
# (enrollment, lesson) -> refusal message or None. Phase 8: a lesson holding a quiz is completed by
# passing the quiz (U56). Registered at start-up by those apps; learning never imports them.
manual_completion_guards: list = []


def manual_completion_refusal(enrollment, lesson) -> str | None:
    for guard in manual_completion_guards:
        message = guard(enrollment, lesson)
        if message:
            return message
    return None


MAX_HEARTBEAT_SECONDS = 120   # one progress ping can add at most this much study time
MAX_POSITION_SECONDS = 24 * 3600


def is_active_student(user) -> bool:
    return bool(getattr(user, "is_authenticated", False) and getattr(user, "role", None) == "student"
                and getattr(user, "status", None) == "active")


def platform_today():
    tz = ZoneInfo(get_platform_settings().timezone)
    return timezone.now().astimezone(tz).date()


# --- Enrollment ---------------------------------------------------------------------------------------------------

def _price(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def enroll(student, course_id, *, expected_price=None, request=None) -> Enrollment:
    """Enrol an active student in a published course. Free -> access "free"; paid -> a simulated
    purchase (no payment, never revenue). `expected_price` (what the page showed) must match the
    current price, so a price change between viewing and enrolling is never silently accepted."""
    if not is_active_student(student):
        raise PermissionDenied("Only active student accounts can enroll in courses.")
    course = Course.objects.filter(pk=course_id, status=S.PUBLISHED).first()
    if course is None:
        raise NotFound("Course not found.")
    if expected_price is not None and _price(expected_price) != course.price:
        raise Conflict("The price of this course has changed. Reload the page to see the current price.")
    if Enrollment.objects.filter(student=student, course=course).exists():
        raise Conflict("You are already enrolled in this course.")

    paid = course.price > 0
    try:
        with transaction.atomic():
            enrollment = Enrollment.objects.create(
                student=student, course=course,
                access_type=Enrollment.AccessType.SIMULATED if paid else Enrollment.AccessType.FREE,
            )
            if paid:
                SimulatedPurchase.objects.create(enrollment=enrollment, student=student, course=course,
                                                 list_price=course.price, currency=get_platform_settings().currency)
            refresh_students_count(course.pk)
    except IntegrityError:  # a concurrent double-click lost the race against the unique constraint
        raise Conflict("You are already enrolled in this course.")
    audit(A.ENROLLMENT_CREATED, request=request, actor=student, target=course,
          metadata={"access_type": enrollment.access_type, "simulated_price": str(course.price) if paid else None})
    transaction.on_commit(lambda: student_enrolled.send(sender=Enrollment, enrollment=enrollment))
    return enrollment


def refresh_students_count(course_id):
    Course.objects.filter(pk=course_id).update(students_count=Enrollment.objects.filter(course_id=course_id).count())


# --- Access -------------------------------------------------------------------------------------------------------

def enrollment_for(user, course_id) -> Enrollment | None:
    """The user's usable enrollment: active student, course still available."""
    if not is_active_student(user):
        return None
    return (Enrollment.objects.select_related("course")
            .filter(student=user, course_id=course_id, course__status__in=ACCESSIBLE_STATUSES).first())


def get_learn_course(user, course_id) -> Enrollment:
    """The enrollment behind the learning page, or the right error (no existence leaks)."""
    if not getattr(user, "is_authenticated", False):
        raise NotAuthenticated()
    enrollment = enrollment_for(user, course_id)
    if enrollment is not None:
        return enrollment
    if Course.objects.filter(pk=course_id, status=S.PUBLISHED).exists():
        raise PermissionDenied("Enroll in this course to open its lessons.")
    raise NotFound("Course not found.")


def lesson_access(user, lesson_id):
    """(lesson, mode, enrollment) with mode "enrolled" | "manager" | "preview", or the right error."""
    lesson = (Lesson.objects.select_related("module__course__instructor").filter(pk=lesson_id).first())
    if lesson is None:
        raise NotFound("Lesson not found.")
    course = lesson.module.course
    enrollment = enrollment_for(user, course.pk)
    if enrollment is not None:
        return lesson, "enrolled", enrollment
    if can_manage_course(user, course):
        return lesson, "manager", None
    if course.status == S.PUBLISHED:
        if lesson.is_preview:
            return lesson, "preview", None
        if not getattr(user, "is_authenticated", False):
            raise NotAuthenticated("Log in and enroll to open this lesson.")
        raise PermissionDenied("Enroll in this course to open this lesson.")
    raise NotFound("Lesson not found.")


def require_enrolled_lesson(user, lesson_id):
    """For writes (progress, notes, bookmarks, downloads): enrolled students only."""
    lesson, mode, enrollment = lesson_access(user, lesson_id)
    if mode != "enrolled":
        raise PermissionDenied("Enroll in this course to do this.")
    return lesson, enrollment


# --- Progress -----------------------------------------------------------------------------------------------------

def _apply(enrollment, total, done, now, *, started=False) -> bool:
    """Set progress/status from lesson counts. Returns True when the course was just completed.
    Completed stays completed (certificates stay valid) even if lessons are added later."""
    progress = 100 if total and done >= total else (done * 100 // total if total else 0)
    just_completed = False
    if total and done >= total and enrollment.status != Enrollment.Status.COMPLETED \
            and (started or enrollment.status == Enrollment.Status.IN_PROGRESS):
        enrollment.status, enrollment.completed_at = Enrollment.Status.COMPLETED, now
        just_completed = True
    elif started and enrollment.status == Enrollment.Status.NOT_STARTED:
        enrollment.status = Enrollment.Status.IN_PROGRESS
    enrollment.progress = progress
    return just_completed


def course_lesson_ids(course_id) -> list[int]:
    return list(Lesson.objects.filter(module__course_id=course_id)
                .order_by("module__order", "order").values_list("pk", flat=True))


def completed_lesson_ids(enrollment) -> set[int]:
    return set(enrollment.lesson_progress.filter(completed=True).values_list("lesson_id", flat=True))


def open_lesson(enrollment, lesson) -> LessonProgress:
    """A student opened a lesson: resume point, last access, started."""
    now = timezone.now()
    row, _ = LessonProgress.objects.get_or_create(enrollment=enrollment, lesson=lesson)
    LessonProgress.objects.filter(pk=row.pk).update(last_viewed_at=now)
    enrollment.last_lesson, enrollment.last_accessed_at = lesson, now
    if enrollment.status == Enrollment.Status.NOT_STARTED:
        enrollment.status = Enrollment.Status.IN_PROGRESS
    enrollment.save(update_fields=["last_lesson", "last_accessed_at", "status"])
    return row


@transaction.atomic
def complete_lesson(enrollment, lesson, request=None) -> bool:
    """Mark a lesson complete (idempotent). Returns True when this completed the whole course."""
    now = timezone.now()
    row, _ = LessonProgress.objects.select_for_update().get_or_create(enrollment=enrollment, lesson=lesson)
    newly = not row.completed
    if newly:
        row.completed, row.completed_at, row.last_viewed_at = True, now, now
        row.save(update_fields=["completed", "completed_at", "last_viewed_at"])
    total = Lesson.objects.filter(module__course_id=enrollment.course_id).count()
    done = enrollment.lesson_progress.filter(completed=True).count()
    just_completed = _apply(enrollment, total, done, now, started=True)
    enrollment.last_lesson, enrollment.last_accessed_at = lesson, now
    enrollment.save(update_fields=["progress", "status", "completed_at", "last_lesson", "last_accessed_at"])
    if newly:
        transaction.on_commit(lambda: lesson_completed.send(sender=Enrollment, enrollment=enrollment, lesson=lesson))
    if just_completed:
        audit(A.COURSE_COMPLETED, request=request, actor=enrollment.student, target=enrollment.course)
        transaction.on_commit(lambda: course_completed.send(sender=Enrollment, enrollment=enrollment))
    return just_completed


def record_progress(enrollment, lesson, *, position_seconds=None, watched_seconds=0):
    """Heartbeat from the player: resume position + study time.

    Study time can't be inflated by a crafted request: one ping adds at most MAX_HEARTBEAT_SECONDS
    and never more than the real time elapsed since the student's previous ping today."""
    now = timezone.now()
    row, _ = LessonProgress.objects.get_or_create(enrollment=enrollment, lesson=lesson)
    if position_seconds is not None:
        limit = lesson.duration_seconds if lesson.duration_seconds else MAX_POSITION_SECONDS
        row.position_seconds = max(0, min(int(position_seconds), limit))
    row.last_viewed_at = now
    row.save(update_fields=["position_seconds", "last_viewed_at"])
    Enrollment.objects.filter(pk=enrollment.pk).update(last_accessed_at=now, last_lesson=lesson)

    added = 0
    watched = max(0, min(int(watched_seconds or 0), MAX_HEARTBEAT_SECONDS))
    if watched:
        with transaction.atomic():
            activity, created = StudyActivity.objects.select_for_update().get_or_create(
                student_id=enrollment.student_id, date=platform_today())
            if not created:
                elapsed = math.floor((now - activity.updated_at).total_seconds())
                watched = min(watched, max(0, elapsed))
            added = min(watched, 86400 - activity.seconds)
            if added > 0:
                StudyActivity.objects.filter(pk=activity.pk).update(seconds=F("seconds") + added, updated_at=now)
    if added > 0:  # Phase 12: a new study day may complete a 7-day streak
        from .services_achievements import check_streak

        check_streak(enrollment.student)
    return row, added


def recompute_course_progress(course_id):
    """After lessons are added or removed: every enrollment's percentage follows the new curriculum.
    Status 'completed' never reverts; an in-progress student who has now done every lesson completes."""
    total = Lesson.objects.filter(module__course_id=course_id).count()
    now = timezone.now()
    rows = (Enrollment.objects.filter(course_id=course_id)
            .annotate(done=Count("lesson_progress", filter=Q(lesson_progress__completed=True))))
    for enrollment in rows:
        before = (enrollment.progress, enrollment.status)
        just_completed = _apply(enrollment, total, enrollment.done, now)
        if (enrollment.progress, enrollment.status) != before:
            enrollment.save(update_fields=["progress", "status", "completed_at"])
        if just_completed:
            transaction.on_commit(lambda e=enrollment: course_completed.send(sender=Enrollment, enrollment=e))


def resume_lesson_id(enrollment, lesson_ids=None, done=None) -> int | None:
    """Where "Continue" goes: the last opened lesson, else the first unfinished one, else the first."""
    lesson_ids = lesson_ids if lesson_ids is not None else course_lesson_ids(enrollment.course_id)
    if enrollment.last_lesson_id in lesson_ids:
        return enrollment.last_lesson_id
    done = done if done is not None else completed_lesson_ids(enrollment)
    return next((pk for pk in lesson_ids if pk not in done), lesson_ids[0] if lesson_ids else None)

