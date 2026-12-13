"""Gradebook calculation (§4.10) and overrides.

* Items: every active quiz and every assignment of the course, by module order then lesson order.
* Computed score: quiz = best score of the student's submitted/expired attempts; assignment = final
  percent of the most recently graded submission; nothing yet = None.
* Effective score = override if present, else computed. Final = 0.4·Q + 0.6·A when both categories
  have scores, the one that exists otherwise, None when neither; rounded half-up to an integer.

`compute()` works on any set of enrollments (several courses at once) in a fixed number of queries,
so the gradebook, the students list and the dashboards never run one query per student.
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.db.models import Max

from apps.assignments.models import Assignment, Submission
from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.courses.workflow import Conflict
from apps.learning.models import Enrollment
from apps.quizzes.models import Quiz, QuizAttempt

from .models import GradeOverride

QUIZ, ASSIGNMENT = "quiz", "assignment"
LAST = 10 ** 6
FINISHED = (QuizAttempt.Status.SUBMITTED, QuizAttempt.Status.EXPIRED)


@dataclass
class Item:
    type: str
    id: int
    title: str
    course_id: int
    order: tuple

    @property
    def key(self):
        return (self.type, self.id)


@dataclass
class Cell:
    computed: Decimal | None = None
    override: Decimal | None = None
    reason: str = ""

    @property
    def effective(self):
        return self.override if self.override is not None else self.computed


@dataclass
class Row:
    enrollment: Enrollment
    cells: dict = field(default_factory=dict)  # item key -> Cell
    final: int | None = None


def letter(grade):
    if grade is None:
        return ""
    return "A" if grade >= 90 else "B" if grade >= 80 else "C" if grade >= 70 else "D" if grade >= 60 else "F"


def _mean(values):
    return sum(values) / len(values) if values else None


def final_grade(quiz_scores, assignment_scores):
    """Final grade from effective scores (None entries are ignored). Exact decimal arithmetic."""
    q = _mean([Decimal(v) for v in quiz_scores if v is not None])
    a = _mean([Decimal(v) for v in assignment_scores if v is not None])
    if q is None and a is None:
        return None
    if q is not None and a is not None:
        value = (Decimal(str(settings.GRADEBOOK_QUIZ_WEIGHT)) * q
                 + Decimal(str(settings.GRADEBOOK_ASSIGNMENT_WEIGHT)) * a)
    else:
        value = q if q is not None else a
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _order(obj, kind):
    lesson = obj.lesson
    module = lesson.module if lesson is not None else obj.module
    return (module.order if module is not None else LAST, lesson.order if lesson is not None else LAST,
            0 if kind == QUIZ else 1, obj.pk)


def items_for(course_ids) -> dict:
    """course id -> ordered list of Items (2 queries)."""
    out = {cid: [] for cid in course_ids}
    for q in Quiz.objects.filter(course_id__in=course_ids, is_active=True).select_related("lesson__module", "module"):
        out[q.course_id].append(Item(QUIZ, q.pk, q.title, q.course_id, _order(q, QUIZ)))
    for a in Assignment.objects.filter(course_id__in=course_ids).select_related("lesson__module", "module"):
        out[a.course_id].append(Item(ASSIGNMENT, a.pk, a.title, a.course_id, _order(a, ASSIGNMENT)))
    for rows in out.values():
        rows.sort(key=lambda i: i.order)
    return out


def compute(enrollments, items=None) -> dict:
    """enrollment id -> Row for the given enrollments (any courses). Fixed number of queries."""
    enrollments = list(enrollments)
    if not enrollments:
        return {}
    course_ids = {e.course_id for e in enrollments}
    items = items if items is not None else items_for(course_ids)
    student_ids = {e.student_id for e in enrollments}
    by_pair = {(e.student_id, e.course_id): e for e in enrollments}
    rows = {e.pk: Row(e, {i.key: Cell() for i in items.get(e.course_id, [])}) for e in enrollments}
    quiz_course = {i.id: i.course_id for lst in items.values() for i in lst if i.type == QUIZ}
    assignment_course = {i.id: i.course_id for lst in items.values() for i in lst if i.type == ASSIGNMENT}

    best = (QuizAttempt.objects.filter(quiz_id__in=quiz_course, student_id__in=student_ids, status__in=FINISHED,
                                       score_percent__isnull=False)
            .values("quiz_id", "student_id").annotate(best=Max("score_percent")))
    for r in best:
        e = by_pair.get((r["student_id"], quiz_course[r["quiz_id"]]))
        if e is not None:
            rows[e.pk].cells[(QUIZ, r["quiz_id"])].computed = r["best"]

    graded = (Submission.objects.filter(assignment_id__in=assignment_course, student_id__in=student_ids,
                                        graded_at__isnull=False, final_percent__isnull=False)
              .order_by("student_id", "assignment_id", "-graded_at", "-pk")
              .values_list("student_id", "assignment_id", "final_percent"))
    seen = set()
    for student_id, assignment_id, percent in graded:
        if (student_id, assignment_id) in seen:
            continue  # an older grade: the most recent one counts
        seen.add((student_id, assignment_id))
        e = by_pair.get((student_id, assignment_course[assignment_id]))
        if e is not None:
            rows[e.pk].cells[(ASSIGNMENT, assignment_id)].computed = percent

    for o in GradeOverride.objects.filter(enrollment_id__in=rows):
        key = (QUIZ, o.quiz_id) if o.quiz_id else (ASSIGNMENT, o.assignment_id)
        cell = rows[o.enrollment_id].cells.get(key)
        if cell is not None:  # an override on a quiz that was since deactivated is kept but not counted
            cell.override, cell.reason = o.score, o.reason

    for row in rows.values():
        quiz = [c.effective for k, c in row.cells.items() if k[0] == QUIZ]
        assignment = [c.effective for k, c in row.cells.items() if k[0] == ASSIGNMENT]
        row.final = final_grade(quiz, assignment)
    return rows


def finals(enrollments) -> dict:
    """enrollment id -> final grade (or None)."""
    return {pk: row.final for pk, row in compute(enrollments).items()}


def _number(value):
    return float(value) if value is not None else None


def course_gradebook(course) -> dict:
    """The editable gradebook of one course (instructor view)."""
    items = items_for([course.pk])
    enrollments = list(Enrollment.objects.filter(course=course).select_related("student")
                       .order_by("student__first_name", "student__last_name", "pk"))
    rows = compute(enrollments, items)
    return {
        "course": {"id": course.pk, "title": course.title},
        "weights": {"quiz": settings.GRADEBOOK_QUIZ_WEIGHT, "assignment": settings.GRADEBOOK_ASSIGNMENT_WEIGHT},
        "items": [{"type": i.type, "id": i.id, "title": i.title} for i in items[course.pk]],
        "rows": [{
            "enrollment_id": e.pk,
            "student": {"id": e.student_id, "name": e.student.full_name, "avatar_color": e.student.avatar_color},
            "cells": [{"type": i.type, "id": i.id, "computed": _number(rows[e.pk].cells[i.key].computed),
                       "override": _number(rows[e.pk].cells[i.key].override),
                       "effective": _number(rows[e.pk].cells[i.key].effective),
                       "reason": rows[e.pk].cells[i.key].reason} for i in items[course.pk]],
            "final": rows[e.pk].final, "letter": letter(rows[e.pk].final),
        } for e in enrollments],
    }


def _score(value):
    if value is None:
        return None
    try:
        score = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise Conflict("Scores must be numbers between 0 and 100.")
    if not score.is_finite() or score < 0 or score > 100 or score != score.quantize(Decimal("0.01")):
        raise Conflict("Scores must be between 0 and 100 with at most 2 decimals.")
    return score


@transaction.atomic
def save_overrides(course, changes, user, reason="", request=None) -> dict:
    """Apply cell edits in one transaction: a number sets the override, None deletes it (back to the
    computed score). All or nothing; every change is audited. Returns {"set": n, "cleared": n}."""
    enrollments = {e.pk: e for e in Enrollment.objects.filter(course=course).select_related("student")}
    items = {i.key: i for i in items_for([course.pk])[course.pk]}
    existing = {((QUIZ, o.quiz_id) if o.quiz_id else (ASSIGNMENT, o.assignment_id), o.enrollment_id): o
                for o in GradeOverride.objects.select_for_update().filter(enrollment__course=course)}
    plan = []
    for change in changes:
        key = (change["type"], change["id"])
        if change["enrollment_id"] not in enrollments or key not in items:
            raise Conflict("A changed cell does not belong to this course's gradebook.")
        plan.append((enrollments[change["enrollment_id"]], items[key], _score(change["score"])))
    computed = compute(list(enrollments.values()), {course.pk: list(items.values())})
    counts = {"set": 0, "cleared": 0}
    for enrollment, item, score in plan:
        current = existing.get((item.key, enrollment.pk))
        target = {"quiz_id": item.id} if item.type == QUIZ else {"assignment_id": item.id}
        meta = {"course_id": course.pk, "enrollment_id": enrollment.pk, "student_id": enrollment.student_id,
                "item_type": item.type, "item_id": item.id,
                "computed": str(computed[enrollment.pk].cells[item.key].computed)
                if computed[enrollment.pk].cells[item.key].computed is not None else None,
                "previous": str(current.score) if current else None}
        if score is None:
            if current is None:
                continue  # nothing to clear: the cell already shows the computed score
            current.delete()
            existing.pop((item.key, enrollment.pk))
            counts["cleared"] += 1
            audit(AuditLog.Action.GRADE_OVERRIDE_CLEARED, request=request, actor=user, target=enrollment,
                  target_repr=f"{enrollment.student.full_name} — {item.title}"[:200], metadata=meta)
            continue
        if current is not None and current.score == score:
            continue
        if current is None:
            current = GradeOverride(enrollment=enrollment, **target)
            existing[(item.key, enrollment.pk)] = current
        current.score, current.updated_by = score, user
        current.reason = (reason or current.reason or "Edited in the gradebook")[:200]
        current.save()
        counts["set"] += 1
        audit(AuditLog.Action.GRADE_OVERRIDE_SET, request=request, actor=user, target=enrollment,
              target_repr=f"{enrollment.student.full_name} — {item.title}"[:200], metadata={**meta, "score": str(score)})
    return counts
