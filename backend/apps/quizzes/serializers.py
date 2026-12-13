"""Quiz serializers (Phase 8).

Student-facing data is built by plain functions from the attempt's SNAPSHOT, and only
`attempt_review()` ever reads the correct choice or the explanation — and only for a finished
attempt of a quiz that shows answers (`services.can_review`). Nothing else returns them.
"""
from django.utils import timezone
from rest_framework import serializers

from .models import MAX_ATTEMPTS_LIMIT, MAX_CHOICES, MAX_QUESTIONS, MAX_TIME_LIMIT_MINUTES, Question, Quiz
from . import services


# --- Authoring (course owner / LMS admin) ---------------------------------------------------------------------

class StrictSerializer(serializers.Serializer):
    """Unknown fields are an error, never silently ignored (a typo must not look like a saved change)."""

    def to_internal_value(self, data):
        if isinstance(data, dict):  # also runs for nested items (questions, choices, answers)
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError({k: ["Unknown field."] for k in unknown})
        return super().to_internal_value(data)


class ChoiceInput(StrictSerializer):
    text = serializers.CharField(max_length=300, trim_whitespace=True, allow_blank=True)
    is_correct = serializers.BooleanField(default=False)


class QuestionInput(StrictSerializer):
    id = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    type = serializers.ChoiceField(choices=Question.Type.choices, default=Question.Type.MULTIPLE_CHOICE)
    text = serializers.CharField(max_length=1000, trim_whitespace=True)
    explanation = serializers.CharField(max_length=2000, allow_blank=True, required=False, trim_whitespace=True)
    points = serializers.IntegerField(min_value=1, max_value=100, required=False)
    choices = serializers.ListField(child=ChoiceInput(), min_length=2, max_length=MAX_CHOICES)


class QuizInput(StrictSerializer):
    title = serializers.CharField(min_length=3, max_length=120, trim_whitespace=True)
    description = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    module = serializers.IntegerField(allow_null=True, required=False, min_value=1)
    lesson = serializers.IntegerField(allow_null=True, required=False, min_value=1)
    time_limit_minutes = serializers.IntegerField(allow_null=True, required=False, min_value=1,
                                                  max_value=MAX_TIME_LIMIT_MINUTES, help_text="null = no limit")
    pass_mark = serializers.IntegerField(min_value=1, max_value=100, required=False)
    max_attempts = serializers.IntegerField(allow_null=True, required=False, min_value=1, max_value=MAX_ATTEMPTS_LIMIT,
                                            help_text="null = unlimited")
    shuffle_questions = serializers.BooleanField(required=False)
    show_answers = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)
    available_from = serializers.DateTimeField(allow_null=True, required=False)
    available_until = serializers.DateTimeField(allow_null=True, required=False)
    questions = serializers.ListField(child=QuestionInput(), max_length=MAX_QUESTIONS, required=False)


def _placement(quiz):
    module = quiz.placement_module
    return {
        "module_id": module.pk if module else None,
        "module_title": module.title if module else None,
        "module_number": module.order if module else None,
        "lesson_id": quiz.lesson_id,
        "lesson_title": quiz.lesson.title if quiz.lesson_id else None,
    }


def _settings(quiz):
    return {
        "title": quiz.title, "description": quiz.description, "time_limit_minutes": quiz.time_limit_minutes,
        "pass_mark": quiz.pass_mark, "max_attempts": quiz.max_attempts, "shuffle_questions": quiz.shuffle_questions,
        "show_answers": quiz.show_answers, "is_active": quiz.is_active, "available_from": quiz.available_from,
        "available_until": quiz.available_until,
    }


def manage_quiz_summary(quiz) -> dict:
    """List row for the builder (annotated question_count / attempts_count / total_points)."""
    return {"id": quiz.pk, "course_id": quiz.course_id, **_settings(quiz), **_placement(quiz),
            "question_count": getattr(quiz, "question_count", None), "total_points": getattr(quiz, "total_points", None) or 0,
            "attempts_count": getattr(quiz, "attempts_count", None), "version": quiz.version,
            "availability": services.availability(quiz), "updated_at": quiz.updated_at}


def manage_quiz_detail(quiz) -> dict:
    questions = list(quiz.questions.prefetch_related("choices").order_by("order"))
    return {
        "id": quiz.pk, "course_id": quiz.course_id, **_settings(quiz), **_placement(quiz),
        "version": quiz.version, "availability": services.availability(quiz),
        "attempts_count": quiz.attempts.count(), "question_count": len(questions),
        "total_points": sum(q.points for q in questions), "updated_at": quiz.updated_at,
        "questions": [{
            "id": q.pk, "type": q.type, "text": q.text, "explanation": q.explanation, "points": q.points,
            "choices": [{"text": c.text, "is_correct": c.is_correct} for c in q.choices.all()],
        } for q in questions],
    }


# --- Students ---------------------------------------------------------------------------------------------------

class AnswerInput(StrictSerializer):
    position = serializers.IntegerField(min_value=0, max_value=MAX_QUESTIONS - 1)
    selected = serializers.IntegerField(min_value=0, max_value=MAX_CHOICES - 1, allow_null=True, required=False)
    flagged = serializers.BooleanField(required=False)


class AnswersInput(StrictSerializer):
    answers = serializers.ListField(child=AnswerInput(), max_length=MAX_QUESTIONS, required=False, default=list)


def attempt_summary(attempt) -> dict:
    return {
        "id": attempt.pk, "number": attempt.attempt_number, "status": attempt.status,
        "started_at": attempt.started_at, "submitted_at": attempt.submitted_at,
        "score_percent": attempt.score_percent, "passed": attempt.passed,
        "correct_count": attempt.correct_count, "total_questions": attempt.total_questions,
    }


def student_quiz_row(quiz, summary) -> dict:
    """A quiz in the student's quiz list (no questions)."""
    left = None if quiz.max_attempts is None else max(0, quiz.max_attempts - summary["used"])
    return {
        "id": quiz.pk, "title": quiz.title,
        "course": {"id": quiz.course_id, "title": quiz.course.title},
        **_placement(quiz),
        "question_count": quiz.question_count, "total_points": quiz.total_points or 0,
        "time_limit_minutes": quiz.time_limit_minutes, "pass_mark": quiz.pass_mark,
        "max_attempts": quiz.max_attempts, "attempts_used": summary["used"], "attempts_left": left,
        "best_score": summary["best"], "passed": summary["passed"], "open_attempt_id": summary["open_attempt_id"],
        "last_attempt_at": summary["last"], "availability": services.availability(quiz),
        "available_from": quiz.available_from, "available_until": quiz.available_until,
    }


def student_quiz_detail(quiz, student) -> dict:
    """The quiz intro screen: settings, my attempts and what I can do next. No questions."""
    attempts = list(quiz.attempts.filter(student=student).order_by("attempt_number"))
    used = len(attempts)
    left = services.attempts_left(quiz, student, used)
    open_attempt = next((a for a in attempts if not a.is_finished), None)
    state = services.availability(quiz)
    questions = quiz.questions.all()
    finished = [a for a in attempts if a.is_finished]
    return {
        "id": quiz.pk, "title": quiz.title, "description": quiz.description,
        "course": {"id": quiz.course_id, "title": quiz.course.title},
        **_placement(quiz),
        "question_count": questions.count(), "total_points": sum(q.points for q in questions),
        "time_limit_minutes": quiz.time_limit_minutes, "pass_mark": quiz.pass_mark,
        "max_attempts": quiz.max_attempts, "attempts_used": used, "attempts_left": left,
        "availability": state, "available_from": quiz.available_from, "available_until": quiz.available_until,
        "show_answers": quiz.show_answers,
        "open_attempt_id": open_attempt.pk if open_attempt else None,
        "can_start": open_attempt is not None or (state == "open" and (left is None or left > 0)),
        "best_score": max((a.score_percent for a in finished), default=None),
        "passed": any(a.passed for a in finished),
        "attempts": [attempt_summary(a) for a in reversed(attempts)],
    }


def attempt_detail(attempt) -> dict:
    """An attempt for its owner. While running: the questions WITHOUT the correct choice, explanation
    or points awarded, plus the saved answers and the server deadline. Once finished: the result and,
    when the quiz allows it, the review."""
    quiz = attempt.quiz
    rows = {r.position: r for r in attempt.answers.all()}
    data = {
        "id": attempt.pk, "quiz_id": quiz.pk, "quiz_title": quiz.title,
        "course_id": quiz.course_id, "lesson_id": quiz.lesson_id,
        "number": attempt.attempt_number, "status": attempt.status,
        "started_at": attempt.started_at, "deadline_at": attempt.deadline_at, "server_now": timezone.now(),
        "time_limit_minutes": attempt.time_limit_snapshot, "pass_mark": attempt.pass_mark_snapshot,
        "total_questions": attempt.total_questions, "points_possible": attempt.points_possible,
        "questions": None, "answers": None, "result": None, "review": None, "review_available": False,
    }
    if not attempt.is_finished:
        data["questions"] = [{"position": i, "type": q["type"], "text": q["text"], "points": q["points"],
                              "choices": list(q["choices"])} for i, q in enumerate(attempt.questions_snapshot)]
        data["answers"] = [{"position": p, "selected": r.selected_index, "flagged": r.flagged}
                           for p, r in sorted(rows.items())]
        return data
    left = services.attempts_left(quiz, attempt.student)
    data["result"] = {
        "score_percent": attempt.score_percent, "passed": attempt.passed, "points_earned": attempt.points_earned,
        "points_possible": attempt.points_possible, "correct_count": attempt.correct_count,
        "incorrect_count": attempt.total_questions - attempt.correct_count,
        "time_taken_seconds": attempt.time_taken_seconds, "submitted_at": attempt.submitted_at,
        "expired": attempt.status == attempt.Status.EXPIRED,
        "attempts_left": left,
        "can_retake": quiz.is_active and services.availability(quiz) == "open" and (left is None or left > 0),
    }
    if services.can_review(attempt):
        data["review_available"] = True
        data["review"] = attempt_review(attempt, rows)
    return data


def attempt_review(attempt, rows) -> list:
    """Correct choices and explanations. Callers must check services.can_review(attempt) first."""
    if not services.can_review(attempt):
        raise PermissionError("Review is not available for this attempt.")
    review = []
    for i, q in enumerate(attempt.questions_snapshot):
        row = rows.get(i)
        review.append({
            "position": i, "type": q["type"], "text": q["text"], "points": q["points"], "choices": list(q["choices"]),
            "correct_index": q["correct"], "explanation": q["explanation"],
            "selected": row.selected_index if row else None,
            "is_correct": bool(row and row.is_correct), "points_awarded": row.points_awarded if row else 0,
        })
    return review
