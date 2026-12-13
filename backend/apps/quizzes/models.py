"""Quizzes (Phase 8) — BACKEND_PROGRESS.md §4.6: history-preserving attempts.

Quiz -> Question -> Choice is the *editable* content. A QuizAttempt freezes everything that decides
its result when it starts: the questions in the order shown (text, choices, correct choice, points,
explanation), the pass mark and the time limit (`questions_snapshot`, `*_snapshot`). Grading and
review read the snapshot only, so editing or deleting questions later never changes a past score,
pass/fail or review. AttemptAnswer refers to a snapshot position (not to a Choice row), and its
link to the live Question is SET_NULL. A quiz with attempts can't be deleted (PROTECT): deactivate it.

Correct answers are never sent to a student before their attempt is finished (see serializers).
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from apps.courses.models import Course, Lesson, Module

MAX_QUESTIONS = 100
MIN_CHOICES, MAX_CHOICES = 2, 4      # the quiz page and the builder show options A–D
MAX_TIME_LIMIT_MINUTES = 300
MAX_ATTEMPTS_LIMIT = 100


class Quiz(TimeStampedModel):
    """Belongs to a course; optionally placed in a module and/or linked to one quiz-type lesson."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="quizzes")
    # SET_NULL: removing a module/lesson from the curriculum never destroys a quiz that has results;
    # the quiz simply becomes a course-level quiz.
    module = models.ForeignKey(Module, on_delete=models.SET_NULL, null=True, blank=True, related_name="quizzes")
    lesson = models.OneToOneField(Lesson, on_delete=models.SET_NULL, null=True, blank=True, related_name="quiz")
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True, max_length=2000, help_text="Instructions shown before starting")
    time_limit_minutes = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(MAX_TIME_LIMIT_MINUTES)],
        help_text="Empty = no time limit")
    pass_mark = models.PositiveSmallIntegerField(default=70, validators=[MinValueValidator(1), MaxValueValidator(100)])
    max_attempts = models.PositiveSmallIntegerField(
        null=True, blank=True, default=3, validators=[MinValueValidator(1), MaxValueValidator(MAX_ATTEMPTS_LIMIT)],
        help_text="Empty = unlimited attempts")
    shuffle_questions = models.BooleanField(default=False)
    show_answers = models.BooleanField(default=True, help_text="Show correct answers and explanations after submitting")
    is_active = models.BooleanField(default=True, help_text="Inactive quizzes are hidden from students")
    available_from = models.DateTimeField(null=True, blank=True)
    available_until = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1, help_text="Increases with every saved change")

    class Meta:
        ordering = ("course", "id")
        verbose_name_plural = "quizzes"
        constraints = [
            models.CheckConstraint(condition=Q(pass_mark__gte=1, pass_mark__lte=100), name="quiz_pass_mark_range"),
            models.CheckConstraint(condition=Q(time_limit_minutes__isnull=True)
                                   | Q(time_limit_minutes__gte=1, time_limit_minutes__lte=MAX_TIME_LIMIT_MINUTES),
                                   name="quiz_time_limit_range"),
            models.CheckConstraint(condition=Q(max_attempts__isnull=True)
                                   | Q(max_attempts__gte=1, max_attempts__lte=MAX_ATTEMPTS_LIMIT),
                                   name="quiz_max_attempts_range"),
            models.CheckConstraint(condition=Q(available_from__isnull=True) | Q(available_until__isnull=True)
                                   | Q(available_until__gt=models.F("available_from")),
                                   name="quiz_availability_window"),
            models.CheckConstraint(condition=Q(version__gte=1), name="quiz_version_positive"),
        ]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.module_id and self.course_id and self.module.course_id != self.course_id:
            raise ValidationError({"module": "This module belongs to another course."})
        if self.lesson_id and self.course_id and self.lesson.module.course_id != self.course_id:
            raise ValidationError({"lesson": "This lesson belongs to another course."})

    @property
    def placement_module(self):
        """Where the quiz sits: the linked lesson's module (lessons can move), else its module."""
        return self.lesson.module if self.lesson_id else self.module


class Question(TimeStampedModel):
    class Type(models.TextChoices):
        MULTIPLE_CHOICE = "multiple_choice", "Multiple choice (one correct answer)"
        TRUE_FALSE = "true_false", "True / false"

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="questions")
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.MULTIPLE_CHOICE)
    text = models.TextField(max_length=1000)
    explanation = models.TextField(blank=True, max_length=2000, help_text="Shown after submitting (if enabled)")
    points = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(100)])
    order = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("quiz", "order")
        constraints = [
            models.UniqueConstraint(fields=("quiz", "order"), name="question_unique_order"),
            models.CheckConstraint(condition=Q(type__in=["multiple_choice", "true_false"]), name="question_type_valid"),
            models.CheckConstraint(condition=Q(points__gte=1, points__lte=100), name="question_points_range"),
            models.CheckConstraint(condition=~Q(text=""), name="question_text_not_empty"),
        ]

    def __str__(self):
        return self.text[:80]


class Choice(models.Model):
    """Exactly one correct choice per question: "at most one" is a partial unique index in the
    database; "at least one" and the 2–4 choice count are checked by the authoring service."""

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices")
    text = models.CharField(max_length=300)
    is_correct = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("question", "order")
        constraints = [
            models.UniqueConstraint(fields=("question", "order"), name="choice_unique_order"),
            models.UniqueConstraint(fields=("question",), condition=Q(is_correct=True), name="choice_one_correct"),
            models.CheckConstraint(condition=Q(order__lt=MAX_CHOICES), name="choice_order_range"),
            models.CheckConstraint(condition=~Q(text=""), name="choice_text_not_empty"),
        ]

    def __str__(self):
        return self.text


class QuizAttempt(models.Model):
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "In progress"
        SUBMITTED = "submitted", "Submitted"
        EXPIRED = "expired", "Time expired (scored on saved answers)"

    quiz = models.ForeignKey(Quiz, on_delete=models.PROTECT, related_name="attempts")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="quiz_attempts")
    attempt_number = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.IN_PROGRESS)
    started_at = models.DateTimeField()
    deadline_at = models.DateTimeField(null=True, blank=True, help_text="Server-side deadline (time limit / closing time)")
    submitted_at = models.DateTimeField(null=True, blank=True, help_text="When the attempt was finished")

    # Frozen when the attempt starts (history: later quiz edits never change this attempt)
    quiz_version = models.PositiveIntegerField()
    questions_snapshot = models.JSONField()
    pass_mark_snapshot = models.PositiveSmallIntegerField()
    time_limit_snapshot = models.PositiveSmallIntegerField(null=True, blank=True)

    # Result (set once, when the attempt is finished)
    total_questions = models.PositiveSmallIntegerField()
    points_possible = models.PositiveIntegerField()
    points_earned = models.PositiveIntegerField(null=True, blank=True)
    correct_count = models.PositiveSmallIntegerField(null=True, blank=True)
    score_percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    passed = models.BooleanField(null=True, blank=True)
    time_taken_seconds = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ("-started_at", "-id")
        indexes = [models.Index(fields=("student", "quiz", "status"), name="attempt_student_quiz_idx")]
        constraints = [
            models.UniqueConstraint(fields=("quiz", "student", "attempt_number"), name="attempt_unique_number"),
            # A student has at most one open attempt per quiz (double-clicked "Start" can't open two).
            models.UniqueConstraint(fields=("quiz", "student"), condition=Q(status="in_progress"),
                                    name="attempt_one_in_progress"),
            models.CheckConstraint(condition=Q(status__in=["in_progress", "submitted", "expired"]),
                                   name="attempt_status_valid"),
            models.CheckConstraint(condition=Q(attempt_number__gte=1), name="attempt_number_positive"),
            models.CheckConstraint(condition=Q(score_percent__isnull=True) | Q(score_percent__gte=0, score_percent__lte=100),
                                   name="attempt_score_range"),
            models.CheckConstraint(condition=Q(pass_mark_snapshot__gte=1, pass_mark_snapshot__lte=100),
                                   name="attempt_pass_mark_range"),
            models.CheckConstraint(condition=Q(points_possible__gte=1) & Q(total_questions__gte=1),
                                   name="attempt_has_questions"),
            # in progress <=> no result yet; finished <=> a complete result and a finish time
            models.CheckConstraint(
                condition=(Q(status="in_progress") & Q(submitted_at__isnull=True) & Q(score_percent__isnull=True)
                           & Q(passed__isnull=True) & Q(points_earned__isnull=True) & Q(correct_count__isnull=True))
                | (~Q(status="in_progress") & Q(submitted_at__isnull=False) & Q(score_percent__isnull=False)
                   & Q(passed__isnull=False) & Q(points_earned__isnull=False) & Q(correct_count__isnull=False)),
                name="attempt_result_matches_status"),
        ]

    def __str__(self):
        return f"{self.quiz} — attempt {self.attempt_number} by {self.student_id} ({self.status})"

    @property
    def is_finished(self):
        return self.status != self.Status.IN_PROGRESS


class AttemptAnswer(models.Model):
    """One row per question of the attempt (created when it starts). `position` indexes the
    attempt's snapshot; `selected_index` indexes that snapshot question's choices."""

    attempt = models.ForeignKey(QuizAttempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    position = models.PositiveSmallIntegerField()
    selected_index = models.PositiveSmallIntegerField(null=True, blank=True)
    flagged = models.BooleanField(default=False)
    answered_at = models.DateTimeField(null=True, blank=True)
    is_correct = models.BooleanField(null=True, blank=True)
    points_awarded = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ("attempt", "position")
        constraints = [
            models.UniqueConstraint(fields=("attempt", "position"), name="attempt_answer_unique_position"),
            models.CheckConstraint(condition=Q(selected_index__isnull=True) | Q(selected_index__lt=MAX_CHOICES),
                                   name="attempt_answer_selected_range"),
        ]
