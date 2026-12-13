"""Assignments (Phase 9) — BACKEND_PROGRESS.md §4.7: attempts, resubmissions and lateness.

Assignment (+ RubricCriterion, AssignmentAttachment) is the *editable* content. A Submission is one
row per attempt; when it is submitted it freezes everything that decides its result: the maximum
marks, the deadline it was judged against, the late penalty, the rubric and the title/instructions
(`*_snapshot`). Grading reads the snapshot only, so editing the assignment later never changes a past
lateness flag, penalty, grade or the points shown for it. Every grading action is also appended to
GradeRecord (history of grades and resubmission requests; never updated). A submission is never
deleted (withdrawing keeps the row, without its files), and an assignment with submissions can't be
deleted (PROTECT).

Files (attachments and submissions) live in private storage: no public URL; downloads go through
permission-checked views as attachments.
"""
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from apps.core.storage import private_storage
from apps.courses.models import Course, Lesson, Module
from apps.courses.uploads import IMAGE_EXTENSIONS, TEXT_EXTENSIONS

MAX_POINTS = 1000
MAX_ATTEMPTS_LIMIT = 10
FILE_SIZE_CHOICES_MB = (10, 25, 50)          # the builder's "Max file size" options
MAX_FILES_PER_SUBMISSION = 10
MAX_ATTACHMENTS = 10
ATTACHMENT_MAX_BYTES = 25 * 1024 * 1024
MAX_RUBRIC_CRITERIA = 20
MAX_TEXT_LENGTH = 20_000                    # a written answer / comment
RESUBMIT_DEFAULT_DAYS = 7

# The builder's "Allowed file types" checkboxes -> extensions. Content is always checked too.
FILE_TYPE_GROUPS = {
    "zip": {".zip"},
    "pdf": {".pdf"},
    "code": set(TEXT_EXTENSIONS),
    "images": set(IMAGE_EXTENSIONS),
    "documents": {".docx"},
}
DEFAULT_FILE_TYPES = ["zip", "pdf"]


def extensions_for(groups) -> set[str]:
    return set().union(*(FILE_TYPE_GROUPS[g] for g in groups if g in FILE_TYPE_GROUPS)) if groups else set()


def validate_file_types(value):
    if not isinstance(value, list) or any(g not in FILE_TYPE_GROUPS for g in value) or len(set(value)) != len(value):
        raise ValidationError(f"Use a list of: {', '.join(FILE_TYPE_GROUPS)}.")


def submission_upload_to(instance, filename):
    return f"submissions/{uuid.uuid4().hex}{Path(filename).suffix.lower()[:8]}"


def attachment_upload_to(instance, filename):
    return f"assignment-attachments/{uuid.uuid4().hex}{Path(filename).suffix.lower()[:8]}"


class Assignment(TimeStampedModel):
    """Belongs to a course; optionally placed in a module and/or linked to one assignment-type lesson."""

    class SubmissionType(models.TextChoices):
        FILE = "file", "File upload"
        TEXT = "text", "Written answer"
        TEXT_AND_FILE = "text_and_file", "Written answer and/or files"

    class Completion(models.TextChoices):
        SUBMIT = "submit", "Submitting completes the lesson"
        PASS = "pass", "A passing grade completes the lesson"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="assignments")
    # SET_NULL: removing a module/lesson never destroys an assignment that has submissions.
    module = models.ForeignKey(Module, on_delete=models.SET_NULL, null=True, blank=True, related_name="assignments")
    lesson = models.OneToOneField(Lesson, on_delete=models.SET_NULL, null=True, blank=True, related_name="assignment")
    title = models.CharField(max_length=150)
    instructions = models.TextField(max_length=10_000)
    submission_type = models.CharField(max_length=20, choices=SubmissionType.choices, default=SubmissionType.FILE)
    allowed_file_types = models.JSONField(default=list, blank=True, validators=[validate_file_types])
    max_file_size_mb = models.PositiveSmallIntegerField(default=25)
    points = models.PositiveIntegerField(default=100, validators=[MinValueValidator(1), MaxValueValidator(MAX_POINTS)])
    due_at = models.DateTimeField(null=True, blank=True, help_text="Empty = no deadline")
    accepts_late = models.BooleanField(default=True, help_text="Accept submissions after the deadline (with the penalty)")
    late_penalty_percent = models.PositiveSmallIntegerField(
        default=10, validators=[MaxValueValidator(100)], help_text="Deducted once from a late submission's score (U25)")
    max_attempts = models.PositiveSmallIntegerField(
        default=2, validators=[MinValueValidator(1), MaxValueValidator(MAX_ATTEMPTS_LIMIT)],
        help_text="Submissions a student may make; a resubmission request grants one more")
    completion_rule = models.CharField(max_length=10, choices=Completion.choices, default=Completion.SUBMIT)
    pass_mark = models.PositiveSmallIntegerField(default=70, validators=[MinValueValidator(1), MaxValueValidator(100)],
                                                 help_text="Used when a passing grade completes the lesson")
    is_active = models.BooleanField(default=True, help_text="Inactive assignments are hidden from students")
    version = models.PositiveIntegerField(default=1, help_text="Increases with every saved change")

    class Meta:
        ordering = ("course", "id")
        constraints = [
            models.CheckConstraint(condition=Q(points__gte=1, points__lte=MAX_POINTS), name="assignment_points_range"),
            models.CheckConstraint(condition=Q(late_penalty_percent__lte=100), name="assignment_penalty_range"),
            models.CheckConstraint(condition=Q(max_attempts__gte=1, max_attempts__lte=MAX_ATTEMPTS_LIMIT),
                                   name="assignment_attempts_range"),
            models.CheckConstraint(condition=Q(pass_mark__gte=1, pass_mark__lte=100), name="assignment_pass_mark_range"),
            models.CheckConstraint(condition=Q(max_file_size_mb__in=FILE_SIZE_CHOICES_MB), name="assignment_file_size_choice"),
            models.CheckConstraint(condition=Q(submission_type__in=["file", "text", "text_and_file"]),
                                   name="assignment_submission_type_valid"),
            models.CheckConstraint(condition=Q(completion_rule__in=["submit", "pass"]), name="assignment_completion_valid"),
            models.CheckConstraint(condition=Q(version__gte=1), name="assignment_version_positive"),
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
        """Where the assignment sits: the linked lesson's module (lessons can move), else its module."""
        return self.lesson.module if self.lesson_id else self.module

    @property
    def accepts_files(self):
        return self.submission_type != self.SubmissionType.TEXT

    @property
    def allowed_extensions(self) -> set[str]:
        return extensions_for(self.allowed_file_types) if self.accepts_files else set()


class RubricCriterion(models.Model):
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name="criteria")
    name = models.CharField(max_length=120)
    max_points = models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(MAX_POINTS)])
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("assignment", "order", "id")
        constraints = [
            models.UniqueConstraint(fields=["assignment", "order"], name="rubric_unique_order"),
            models.CheckConstraint(condition=Q(max_points__gte=1), name="rubric_max_points_positive"),
        ]

    def __str__(self):
        return self.name


class AssignmentAttachment(TimeStampedModel):
    """A file the instructor gives with the assignment (brief, starter files). Private storage."""

    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=attachment_upload_to, storage=private_storage)
    original_name = models.CharField(max_length=150)
    size_bytes = models.PositiveIntegerField(default=0)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("assignment", "order", "id")

    def __str__(self):
        return self.original_name


class Submission(TimeStampedModel):
    """One attempt by one student. Drafts are private to the student; the rest is the attempt history."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        GRADED = "graded", "Graded"
        RESUBMISSION_REQUESTED = "resubmission_requested", "Resubmission requested"
        WITHDRAWN = "withdrawn", "Withdrawn"

    COUNTED = (Status.SUBMITTED, Status.GRADED, Status.RESUBMISSION_REQUESTED)  # attempts used (§4.7 rule 1)

    assignment = models.ForeignKey(Assignment, on_delete=models.PROTECT, related_name="submissions")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="submissions")
    attempt_number = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.DRAFT, db_index=True)
    text = models.TextField(blank=True, max_length=MAX_TEXT_LENGTH, help_text="Written answer or note to the instructor")
    submitted_at = models.DateTimeField(null=True, blank=True)
    # Frozen when submitted (history; later edits of the assignment never change them)
    is_late = models.BooleanField(default=False)
    deadline_snapshot = models.DateTimeField(null=True, blank=True, help_text="The deadline this attempt was judged against")
    points_snapshot = models.PositiveIntegerField(null=True, blank=True)
    late_penalty_snapshot = models.PositiveSmallIntegerField(null=True, blank=True)
    rubric_snapshot = models.JSONField(default=list, blank=True)
    assignment_snapshot = models.JSONField(default=dict, blank=True, help_text="title, instructions, version")
    # Current grade (every change is also appended to GradeRecord)
    score_percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    late_penalty_percent = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Penalty actually applied")
    final_percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    rubric_scores = models.JSONField(default=list, blank=True)
    feedback = models.TextField(blank=True, max_length=5000)
    graded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    graded_at = models.DateTimeField(null=True, blank=True)
    # Resubmission request
    resubmission_note = models.TextField(blank=True, max_length=5000)
    resubmit_until = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("assignment", "student", "-attempt_number")
        indexes = [models.Index(fields=["assignment", "student", "status"], name="submission_lookup_idx")]
        constraints = [
            models.UniqueConstraint(fields=["assignment", "student", "attempt_number"], name="submission_unique_attempt"),
            models.UniqueConstraint(fields=["assignment", "student"], condition=Q(status="draft"),
                                    name="submission_one_draft"),
            models.UniqueConstraint(fields=["assignment", "student"], condition=Q(status="submitted"),
                                    name="submission_one_awaiting_grade"),
            models.CheckConstraint(condition=Q(attempt_number__gte=1), name="submission_attempt_positive"),
            models.CheckConstraint(condition=Q(score_percent__isnull=True) | Q(score_percent__gte=0, score_percent__lte=100),
                                   name="submission_score_range"),
            models.CheckConstraint(condition=Q(final_percent__isnull=True) | Q(final_percent__gte=0, final_percent__lte=100),
                                   name="submission_final_range"),
            models.CheckConstraint(condition=Q(late_penalty_percent__isnull=True) | Q(late_penalty_percent__lte=100),
                                   name="submission_penalty_range"),
            models.CheckConstraint(condition=Q(late_penalty_snapshot__isnull=True) | Q(late_penalty_snapshot__lte=100),
                                   name="submission_penalty_snapshot_range"),
            # A draft has not been submitted; everything else (except a withdrawn draft-less row) has.
            models.CheckConstraint(condition=Q(status="draft", submitted_at__isnull=True)
                                   | (~Q(status="draft") & Q(submitted_at__isnull=False)),
                                   name="submission_submitted_at_matches_status"),
            # A graded attempt carries its whole grade.
            models.CheckConstraint(condition=~Q(status="graded") | Q(score_percent__isnull=False, final_percent__isnull=False,
                                                                    late_penalty_percent__isnull=False, graded_at__isnull=False),
                                   name="submission_graded_has_grade"),
            # Lateness can only be set on a submitted attempt.
            models.CheckConstraint(condition=~Q(status="draft") | Q(is_late=False), name="submission_draft_not_late"),
        ]

    def __str__(self):
        return f"{self.assignment} · attempt {self.attempt_number}"

    @property
    def counted(self):
        return self.status in self.COUNTED

    @property
    def points_awarded(self):
        """Final percent × the maximum marks frozen at submission (shown as "92 / 100")."""
        if self.final_percent is None or self.points_snapshot is None:
            return None
        return round(float(self.final_percent) * self.points_snapshot / 100, 2)


class SubmissionFile(TimeStampedModel):
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to=submission_upload_to, storage=private_storage)
    original_name = models.CharField(max_length=150)
    size_bytes = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("submission", "id")

    def __str__(self):
        return self.original_name


class GradeRecord(models.Model):
    """Append-only grading history: every grade, regrade and resubmission request."""

    class Action(models.TextChoices):
        GRADED = "graded", "Graded"
        REGRADED = "regraded", "Grade changed"
        RESUBMISSION_REQUESTED = "resubmission_requested", "Resubmission requested"

    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="grade_history")
    action = models.CharField(max_length=30, choices=Action.choices)
    grader = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    grader_name = models.CharField(max_length=150, blank=True)
    score_percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    late_penalty_percent = models.PositiveSmallIntegerField(null=True, blank=True)
    final_percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    points_possible = models.PositiveIntegerField(null=True, blank=True)
    rubric_scores = models.JSONField(default=list, blank=True)
    feedback = models.TextField(blank=True, max_length=5000)
    notify_student = models.BooleanField(default=True, help_text="Stored now; notifications are sent from Phase 10")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("submission", "created_at", "id")
        constraints = [
            models.CheckConstraint(condition=Q(score_percent__isnull=True) | Q(score_percent__gte=0, score_percent__lte=100),
                                   name="grade_record_score_range"),
            models.CheckConstraint(condition=Q(final_percent__isnull=True) | Q(final_percent__gte=0, final_percent__lte=100),
                                   name="grade_record_final_range"),
        ]

    def __str__(self):
        return f"{self.get_action_display()} · {self.submission}"
