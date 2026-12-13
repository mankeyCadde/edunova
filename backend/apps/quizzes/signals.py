"""Hooks into earlier apps (they never import this app):

* courses.workflow.course_duplicated -> copy the source course's quizzes into the clone;
* learning.services.manual_completion_guards -> a lesson that holds an active quiz is completed by
  passing that quiz, not by "Mark as complete" (U56);
* Phase 12: quizzes.services.quiz_attempt_submitted -> "Perfect score" achievement;
  learning.services_achievements.stat_providers -> quiz stats and XP on the progress page.
"""
from django.dispatch import receiver

from apps.courses.workflow import course_duplicated
from apps.learning import services as learning
from apps.learning import services_achievements as achievements

from . import services


@receiver(course_duplicated, dispatch_uid="quizzes.copy_on_duplicate")
def copy_quizzes(sender, source, clone, **kwargs):
    services.copy_course_quizzes(source, clone)


if services.quiz_lesson_guard not in learning.manual_completion_guards:
    learning.manual_completion_guards.append(services.quiz_lesson_guard)


@receiver(services.quiz_attempt_submitted, dispatch_uid="quizzes.perfect_score")
def perfect_score(sender, attempt, **kwargs):
    if attempt.score_percent is not None and attempt.score_percent >= 100:
        achievements.award(attempt.student, achievements.C.PERFECT_SCORE, detail=f"100% on {attempt.quiz.title}",
                           when=attempt.submitted_at)


def evaluate_perfect_score(user):
    """Re-check for achievements.evaluate() (demo seed, repairs): the first 100% attempt earns the badge."""
    attempt = services.first_perfect_attempt(user)
    if attempt is not None:
        perfect_score(sender=None, attempt=attempt)


if evaluate_perfect_score not in achievements.evaluators:
    achievements.evaluators.append(evaluate_perfect_score)
if services.progress_stats not in achievements.stat_providers:
    achievements.stat_providers.append(services.progress_stats)
