"""Gradebook (Phase 13, §4.10): instructor overrides on top of computed scores.

Computed scores are never stored: they come from quiz attempts (best score) and graded submissions
(most recent grade). An override replaces one item's score for one enrollment and never modifies the
attempt or submission it hides; deleting it reverts the cell to the computed score.
"""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.assignments.models import Assignment
from apps.learning.models import Enrollment
from apps.quizzes.models import Quiz


class GradeOverride(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="grade_overrides")
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, null=True, blank=True, related_name="grade_overrides")
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, null=True, blank=True,
                                   related_name="grade_overrides")
    score = models.DecimalField(max_digits=5, decimal_places=2,
                                validators=[MinValueValidator(0), MaxValueValidator(100)])
    reason = models.CharField(max_length=200, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("enrollment", "pk")
        constraints = [
            models.CheckConstraint(condition=(Q(quiz__isnull=False, assignment__isnull=True)
                                              | Q(quiz__isnull=True, assignment__isnull=False)),
                                   name="override_exactly_one_item"),
            models.CheckConstraint(condition=Q(score__gte=0, score__lte=100), name="override_score_range"),
            models.UniqueConstraint(fields=("enrollment", "quiz"), condition=Q(quiz__isnull=False),
                                    name="override_one_per_quiz"),
            models.UniqueConstraint(fields=("enrollment", "assignment"), condition=Q(assignment__isnull=False),
                                    name="override_one_per_assignment"),
        ]

    def __str__(self):
        item = self.quiz or self.assignment
        return f"Override {self.score} for enrollment {self.enrollment_id} on {item}"
