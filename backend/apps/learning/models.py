"""Enrollment and learning progress (Phase 7) — BACKEND_PROGRESS.md §4.5.

Rules that the database itself enforces (CheckConstraint / UniqueConstraint) are repeated in the
services for friendly errors; the constraints are the last line of defence against bugs and
crafted requests.

Money (§4.9): a paid course creates a SimulatedPurchase. No money moves and these rows are NEVER
counted as revenue. Real payments would live in a separate future `payments` app.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Length
from django.db.models.lookups import Exact

from apps.courses.models import Course, Lesson


class Enrollment(models.Model):
    class Status(models.TextChoices):
        NOT_STARTED = "not-started", "Not started"
        IN_PROGRESS = "in-progress", "In progress"
        COMPLETED = "completed", "Completed"

    class AccessType(models.TextChoices):
        FREE = "free", "Free course"
        SIMULATED = "simulated", "Simulated purchase (no payment)"
        ADMIN_GRANT = "admin_grant", "Granted by an administrator"

    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="enrollments")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="enrollments")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NOT_STARTED)
    progress = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)])
    access_type = models.CharField(max_length=12, choices=AccessType.choices)
    enrolled_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    last_accessed_at = models.DateTimeField(null=True, blank=True)
    last_lesson = models.ForeignKey(Lesson, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ("-last_accessed_at", "-enrolled_at")
        constraints = [
            models.UniqueConstraint(fields=("student", "course"), name="enrollment_unique_student_course"),
            models.CheckConstraint(condition=Q(progress__gte=0, progress__lte=100), name="enrollment_progress_range"),
            models.CheckConstraint(condition=Q(status__in=["not-started", "in-progress", "completed"]),
                                   name="enrollment_status_valid"),
            models.CheckConstraint(condition=Q(access_type__in=["free", "simulated", "admin_grant"]),
                                   name="enrollment_access_type_valid"),
            # completed <=> completed_at is set
            models.CheckConstraint(condition=(Q(status="completed") & Q(completed_at__isnull=False))
                                   | (~Q(status="completed") & Q(completed_at__isnull=True)),
                                   name="enrollment_completed_has_date"),
        ]

    def __str__(self):
        return f"{self.student_id} → {self.course_id} ({self.status}, {self.progress}%)"


class SimulatedPurchase(models.Model):
    """Demo "purchase" of a paid course (D5). Not revenue, ever (§4.9)."""

    enrollment = models.OneToOneField(Enrollment, on_delete=models.CASCADE, related_name="simulated_purchase")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="simulated_purchases")
    list_price = models.DecimalField(max_digits=6, decimal_places=2)
    currency = models.CharField(max_length=3)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(list_price__gt=0), name="simulated_purchase_price_positive")]

    def __str__(self):
        return f"Simulated purchase {self.list_price} {self.currency} (not revenue)"


class LessonProgress(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="lesson_progress")
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="+")
    completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    position_seconds = models.PositiveIntegerField(default=0)
    last_viewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("enrollment", "lesson"), name="lesson_progress_unique"),
            models.CheckConstraint(condition=Q(position_seconds__gte=0), name="lesson_progress_position_positive"),
            models.CheckConstraint(condition=(Q(completed=True) & Q(completed_at__isnull=False))
                                   | (Q(completed=False) & Q(completed_at__isnull=True)),
                                   name="lesson_progress_completed_has_date"),
        ]

    def clean(self):
        if self.lesson_id and self.enrollment_id and self.lesson.module.course_id != self.enrollment.course_id:
            raise ValidationError("This lesson belongs to another course.")


class LessonNote(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_notes")
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="+")
    timestamp_seconds = models.PositiveIntegerField(default=0)
    text = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("timestamp_seconds", "created_at")
        indexes = [models.Index(fields=("student", "lesson"))]
        constraints = [models.CheckConstraint(condition=~Q(text=""), name="lesson_note_not_empty")]


class CourseBookmark(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_bookmarks")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [models.UniqueConstraint(fields=("student", "course"), name="course_bookmark_unique")]


class LessonBookmark(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_bookmarks")
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [models.UniqueConstraint(fields=("student", "lesson"), name="lesson_bookmark_unique")]


class StudyActivity(models.Model):
    """Seconds studied per student per day (platform timezone). Feeds streaks/charts in Phases 12–13."""

    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="study_activity")
    date = models.DateField()
    seconds = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-date",)
        constraints = [
            models.UniqueConstraint(fields=("student", "date"), name="study_activity_unique_day"),
            models.CheckConstraint(condition=Q(seconds__gte=0, seconds__lte=86400), name="study_activity_seconds_range"),
        ]


class Certificate(models.Model):
    """Certificate of completion (Phase 12, §4.8). Issued exactly once per enrollment (1-1).

    `code` is the ONLY public identifier: EDN-XXXX-XXXX from 8 random Crockford base32 characters
    (secrets), never sequential. Name, course, instructor and hours are snapshots taken at issue time,
    so later renames don't alter an issued certificate. Revoked certificates verify as not valid."""

    enrollment = models.OneToOneField(Enrollment, on_delete=models.PROTECT, related_name="certificate")
    code = models.CharField(max_length=13, unique=True)
    issued_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=200, blank=True, default="")
    student_name = models.CharField(max_length=150)
    course_title = models.CharField(max_length=200)
    instructor_name = models.CharField(max_length=150, blank=True, default="")
    hours = models.DecimalField(max_digits=6, decimal_places=1, default=0)

    class Meta:
        ordering = ("-issued_at", "-id")
        constraints = [
            # Portable (no REGEXP in SQLite outside Django); the full format is enforced by the service.
            models.CheckConstraint(condition=Q(code__startswith="EDN-") & Q(Exact(Length("code"), 13)), name="certificate_code_format"),
            models.CheckConstraint(condition=Q(hours__gte=0), name="certificate_hours_positive"),
            models.CheckConstraint(condition=Q(revoked_at__isnull=True) | Q(revoked_at__gte=models.F("issued_at")),
                                   name="certificate_revoked_after_issue"),
        ]

    def __str__(self):
        return f"{self.code} — {self.course_title}"

    @property
    def is_valid(self):
        return self.revoked_at is None


class UserAchievement(models.Model):
    """An achievement a student earned (Phase 12). The catalogue (titles, rules, XP) lives in code,
    apps.learning.services_achievements.ACHIEVEMENTS, so no reference rows are needed in the database."""

    class Code(models.TextChoices):
        FIRST_LESSON = "first_lesson", "First steps"
        STREAK_7 = "streak_7", "7-day streak"
        PERFECT_SCORE = "perfect_score", "Perfect score"
        FAST_LEARNER = "fast_learner", "Fast learner"
        NIGHT_OWL = "night_owl", "Night owl"
        CERTIFIED = "certified", "Certified"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="achievements")
    code = models.CharField(max_length=30, choices=Code.choices)
    earned_at = models.DateTimeField()
    detail = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        ordering = ("-earned_at", "-id")
        constraints = [
            models.UniqueConstraint(fields=("user", "code"), name="achievement_once_per_user"),
            models.CheckConstraint(condition=Q(code__in=["first_lesson", "streak_7", "perfect_score", "fast_learner",
                                                          "night_owl", "certified"]), name="achievement_code_valid"),
        ]

    def __str__(self):
        return f"{self.user} — {self.get_code_display()}"
