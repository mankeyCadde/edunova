"""Assignment serializers (Phase 9).

Inputs are strict (unknown fields -> 400). Outputs are plain functions. Students only ever receive
their own submissions and feedback; file links always point at permission-checked download views
(never at storage). Instructors receive submissions of courses they manage, never drafts.
"""
from rest_framework import serializers

from apps.quizzes.serializers import StrictSerializer  # noqa: F401  (same rule; quizzes is an earlier phase)

from .models import (FILE_SIZE_CHOICES_MB, FILE_TYPE_GROUPS, MAX_ATTEMPTS_LIMIT, MAX_FILES_PER_SUBMISSION, MAX_POINTS,
                     MAX_RUBRIC_CRITERIA, MAX_TEXT_LENGTH, Assignment, Submission)

ST = Submission.Status


# --- Inputs -----------------------------------------------------------------------------------------------------------

class RubricInput(StrictSerializer):
    name = serializers.CharField(max_length=120, trim_whitespace=True, allow_blank=True)
    max_points = serializers.IntegerField(min_value=1, max_value=MAX_POINTS)


class AssignmentInput(StrictSerializer):
    title = serializers.CharField(min_length=3, max_length=150, trim_whitespace=True)
    instructions = serializers.CharField(min_length=20, max_length=10_000, trim_whitespace=True)
    module = serializers.IntegerField(allow_null=True, required=False, min_value=1)
    lesson = serializers.IntegerField(allow_null=True, required=False, min_value=1)
    submission_type = serializers.ChoiceField(choices=Assignment.SubmissionType.choices, required=False)
    allowed_file_types = serializers.ListField(child=serializers.ChoiceField(choices=list(FILE_TYPE_GROUPS)),
                                               max_length=len(FILE_TYPE_GROUPS), required=False)
    max_file_size_mb = serializers.ChoiceField(choices=FILE_SIZE_CHOICES_MB, required=False)
    points = serializers.IntegerField(min_value=1, max_value=MAX_POINTS, required=False)
    due_at = serializers.DateTimeField(allow_null=True, required=False)
    due_date = serializers.DateField(allow_null=True, required=False, help_text="End of this day, platform time")
    accepts_late = serializers.BooleanField(required=False)
    late_penalty_percent = serializers.IntegerField(min_value=0, max_value=100, required=False)
    max_attempts = serializers.IntegerField(min_value=1, max_value=MAX_ATTEMPTS_LIMIT, required=False)
    completion_rule = serializers.ChoiceField(choices=Assignment.Completion.choices, required=False)
    pass_mark = serializers.IntegerField(min_value=1, max_value=100, required=False)
    is_active = serializers.BooleanField(required=False)
    rubric = serializers.ListField(child=RubricInput(), max_length=MAX_RUBRIC_CRITERIA, required=False)

    def validate_allowed_file_types(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("A file type is listed twice.")
        return value

    def validate(self, attrs):
        if "due_at" in attrs and "due_date" in attrs:
            raise serializers.ValidationError({"due_date": ["Send either dueAt or dueDate, not both."]})
        return attrs


class TextInput(StrictSerializer):
    text = serializers.CharField(max_length=MAX_TEXT_LENGTH, allow_blank=True, trim_whitespace=False, required=False)


class RubricScoreInput(StrictSerializer):
    criterion = serializers.IntegerField(min_value=1)
    points = serializers.IntegerField(min_value=0, max_value=MAX_POINTS)


class GradeInput(StrictSerializer):
    score_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False,
                                             allow_null=True)
    rubric_scores = serializers.ListField(child=RubricScoreInput(), max_length=MAX_RUBRIC_CRITERIA, required=False)
    feedback = serializers.CharField(max_length=5000, allow_blank=True, required=False, default="")
    waive_late_penalty = serializers.BooleanField(required=False, default=False)
    notify = serializers.BooleanField(required=False, default=True)


class ResubmitInput(StrictSerializer):
    note = serializers.CharField(max_length=5000, allow_blank=True, required=False, default="")
    resubmit_until = serializers.DateTimeField(allow_null=True, required=False, default=None)
    notify = serializers.BooleanField(required=False, default=True)


# --- Shared pieces -----------------------------------------------------------------------------------------------------

def _course(a):
    return {"id": a.course_id, "title": a.course.title}


def _placement(a):
    module = a.placement_module
    return {"module_id": module.pk if module else None, "module_number": module.order if module else None,
            "lesson_id": a.lesson_id}


def attachment_row(att, area):
    return {"id": att.pk, "name": att.original_name, "size_bytes": att.size_bytes,
            "download_url": f"/api/v1/{area}/assignment-attachments/{att.pk}/download/"}


def file_row(f, area):
    return {"id": f.pk, "name": f.original_name, "size_bytes": f.size_bytes,
            "download_url": f"/api/v1/{area}/submission-files/{f.pk}/download/"}


def grade_block(sub):
    if sub.graded_at is None:
        return None
    return {"score_percent": sub.score_percent, "late_penalty_percent": sub.late_penalty_percent,
            "final_percent": sub.final_percent, "points_awarded": sub.points_awarded,
            "points_possible": sub.points_snapshot, "feedback": sub.feedback, "graded_at": sub.graded_at,
            "graded_by": sub.graded_by.full_name if sub.graded_by else None,
            "rubric": [{"name": r["name"], "max_points": r["max_points"], "points": r["points"]} for r in sub.rubric_scores]}


def rules(a):
    return {
        "submission_type": a.submission_type, "allowed_file_types": a.allowed_file_types if a.accepts_files else [],
        "allowed_extensions": sorted(a.allowed_extensions), "max_file_size_mb": a.max_file_size_mb,
        "max_files": MAX_FILES_PER_SUBMISSION if a.accepts_files else 0, "accepts_late": a.accepts_late,
        "late_penalty_percent": a.late_penalty_percent, "max_attempts": a.max_attempts,
        "completion_rule": a.completion_rule, "pass_mark": a.pass_mark,
    }


# --- Students ------------------------------------------------------------------------------------------------------------

def student_submission(sub):
    return {
        "id": sub.pk, "attempt_number": sub.attempt_number, "status": sub.status, "text": sub.text,
        "submitted_at": sub.submitted_at, "is_late": sub.is_late, "deadline_at": sub.deadline_snapshot,
        "files": [file_row(f, "learn") for f in sub.files.all()],
        "grade": grade_block(sub),
        "resubmission_note": sub.resubmission_note if sub.status == ST.RESUBMISSION_REQUESTED else "",
        "resubmit_until": sub.resubmit_until if sub.status == ST.RESUBMISSION_REQUESTED else None,
        "withdrawn_at": sub.withdrawn_at,
    }


def _student_state(a, state):
    counting = state.counting
    return {
        "status": state.status, "status_note": state.note, "deadline_at": state.deadline, "past_due": state.past_due,
        "attempts_used": state.used, "attempts_left": state.attempts_left, "can_submit": state.can_submit,
        "blocked_reason": state.reason or "", "will_be_late": state.will_be_late,
        "grade": grade_block(counting) if counting else None,
    }


def student_assignment_row(a, state):
    return {"id": a.pk, "title": a.title, "course": _course(a), **_placement(a), "due_at": a.due_at,
            "points": a.points, "submission_type": a.submission_type, "completion_rule": a.completion_rule,
            **_student_state(a, state)}


def student_assignment_detail(a, state):
    draft = state.draft
    return {
        "id": a.pk, "title": a.title, "instructions": a.instructions, "course": _course(a), **_placement(a),
        "due_at": a.due_at, "points": a.points, **rules(a), **_student_state(a, state),
        "rubric": [{"name": c.name, "max_points": c.max_points} for c in a.criteria.all()],
        "attachments": [attachment_row(att, "learn") for att in a.attachments.all()],
        "draft": ({"id": draft.pk, "text": draft.text, "files": [file_row(f, "learn") for f in draft.files.all()]}
                  if draft else None),
        "submissions": [student_submission(s) for s in state.history],
    }


# --- Course owners / LMS admins ------------------------------------------------------------------------------------------

def manage_assignment_summary(a):
    return {"id": a.pk, "title": a.title, **_placement(a), "due_at": a.due_at, "points": a.points,
            "is_active": a.is_active, "version": a.version,
            "submission_count": getattr(a, "submission_count", None), "to_review": getattr(a, "to_review", None)}


def manage_assignment_detail(a):
    return {**manage_assignment_summary(a), "course": _course(a), "instructions": a.instructions, **rules(a),
            "rubric": [{"id": c.pk, "name": c.name, "max_points": c.max_points} for c in a.criteria.all()],
            "attachments": [attachment_row(att, "manage") for att in a.attachments.all()],
            "updated_at": a.updated_at}


REVIEW_LABEL = {ST.GRADED: "Graded", ST.RESUBMISSION_REQUESTED: "Resubmission requested", ST.WITHDRAWN: "Withdrawn"}


def review_status(sub):
    if sub.status == ST.SUBMITTED:
        return "Late" if sub.is_late else "Needs review"
    return REVIEW_LABEL.get(sub.status, sub.status)


def _student(user):
    return {"id": user.pk, "name": user.full_name, "email": user.email, "avatar_color": user.avatar_color}


def manage_submission_row(sub):
    a = sub.assignment
    return {"id": sub.pk, "student": _student(sub.student), "assignment": {"id": a.pk, "title": a.title},
            "course": _course(a), "attempt_number": sub.attempt_number, "status": sub.status,
            "review_status": review_status(sub), "submitted_at": sub.submitted_at, "is_late": sub.is_late,
            "score_percent": sub.score_percent, "final_percent": sub.final_percent,
            "file_count": getattr(sub, "file_count", None)}


def manage_submission_detail(sub, attempts):
    return {
        **manage_submission_row(sub), "text": sub.text, "deadline_at": sub.deadline_snapshot,
        "points_possible": sub.points_snapshot, "late_penalty_if_late": sub.late_penalty_snapshot,
        "rubric": sub.rubric_snapshot, "assignment_at_submission": sub.assignment_snapshot,
        "files": [file_row(f, "manage") for f in sub.files.all()],
        "grade": grade_block(sub), "resubmission_note": sub.resubmission_note, "resubmit_until": sub.resubmit_until,
        "history": [{"action": g.action, "by": g.grader_name, "at": g.created_at, "score_percent": g.score_percent,
                     "late_penalty_percent": g.late_penalty_percent, "final_percent": g.final_percent,
                     "points_possible": g.points_possible, "feedback": g.feedback, "rubric": g.rubric_scores,
                     "notify_student": g.notify_student} for g in sub.grade_history.all()],
        "attempts": [{"id": s.pk, "attempt_number": s.attempt_number, "status": s.status, "submitted_at": s.submitted_at,
                      "is_late": s.is_late, "final_percent": s.final_percent} for s in attempts],
    }
