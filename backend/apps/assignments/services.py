"""Assignment rules (Phase 9) — BACKEND_PROGRESS.md §4.7.

Authoring (course owner / LMS admin, through courses.workflow ownership):
  * an assignment belongs to one course; its module and lesson must belong to that course; a lesson can
    hold one assignment and must be of type "assignment";
  * a rubric (optional) must add up to the assignment's points; saving replaces it as a whole;
  * every save bumps `version`; past submissions keep their snapshots; an assignment with submissions
    can't be deleted (deactivate it); archived courses are read-only, pending ones locked for instructors.

Students (active, enrolled in a published or archived course):
  1. attempts used = submissions that are submitted, graded or resubmission-requested (drafts and
     withdrawn ones don't count);
  2. a student may submit when there is no ungraded submission, AND (attempts used < max attempts OR the
     latest attempt is "resubmission requested": that grants exactly one extra attempt), AND (now is
     before the deadline OR late work is accepted);
  3. the deadline is the due date — or, after a resubmission request, the date given with the request.
     Lateness is decided ONCE, with server time, when the attempt is submitted, and never recomputed;
  4. (U25, owner decision 2026-12-08) the late penalty is applied ONCE per late submission (not per day):
     final = score × (1 − penalty/100), rounded half-up to 2 decimals. The penalty is the assignment's
     penalty frozen at submission; 0 when not late; the grader may waive it;
  5. withdraw: only an ungraded submission; its files are deleted, the row stays (history);
  6. resubmission request: on the latest submitted or graded attempt; any grade is kept for history;
  7. the grade that counts is the most recently graded attempt.
Uploads: extension allowed by the assignment AND content matching the extension (courses.uploads),
size ≤ the assignment's limit, ≤ MAX_FILES_PER_SUBMISSION files, stored privately under random names.
Lesson completion (requirement 14, consistent with U56): a lesson that holds an active assignment is
completed by submitting it, or — when the assignment says so — by a passing grade; never by hand.
"""
from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Count, Max
from django.dispatch import Signal
from django.utils import timezone
from rest_framework.exceptions import NotAuthenticated, NotFound, PermissionDenied, ValidationError

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.services import get_platform_settings
from apps.courses import workflow
from apps.courses.models import Course, Lesson, Module
from apps.courses.uploads import RESOURCE_EXTENSIONS, validate_upload
from apps.courses.workflow import Conflict
from apps.learning import services as learning
from apps.learning.models import Enrollment

from .models import (ATTACHMENT_MAX_BYTES, DEFAULT_FILE_TYPES, MAX_ATTACHMENTS, MAX_FILES_PER_SUBMISSION,
                     MAX_RUBRIC_CRITERIA, RESUBMIT_DEFAULT_DAYS, Assignment, AssignmentAttachment, GradeRecord,
                     RubricCriterion, Submission, SubmissionFile)

A = AuditLog.Action
ST = Submission.Status
MB = 1024 * 1024
CENT = Decimal("0.01")

# Cross-app events (Phase 10 notifications subscribe). kwargs: submission (+ notify)
assignment_submitted = Signal()
submission_graded = Signal()
resubmission_requested = Signal()


def _percent(value) -> Decimal:
    return Decimal(value).quantize(CENT, ROUND_HALF_UP)


def apply_late_penalty(score_percent, penalty_percent) -> Decimal:
    """U25: one deduction per late submission. final = score × (1 − penalty/100)."""
    return _percent(Decimal(score_percent) * (Decimal(100) - Decimal(penalty_percent)) / Decimal(100))


def end_of_day(day):
    """A due *date* means the end of that day in the platform's timezone."""
    tz = ZoneInfo(get_platform_settings().timezone)
    return datetime.combine(day, time(23, 59, 59), tzinfo=tz)


# --- Authoring ----------------------------------------------------------------------------------------------------

def managed_assignments(user):
    return Assignment.objects.filter(course__in=workflow.managed_courses(user))


def _placement(course, data, assignment=None):
    """Resolve module/lesson ids (they must belong to this course). The lesson decides the module."""
    module, lesson = (assignment.module, assignment.lesson) if assignment else (None, None)
    if "module" in data:
        module = None
        if data["module"] is not None:
            module = Module.objects.filter(pk=data["module"], course=course).first()
            if module is None:
                raise ValidationError({"module": ["This module is not part of this course."]})
    if "lesson" in data:
        lesson = None
        if data["lesson"] is not None:
            lesson = Lesson.objects.select_related("module").filter(pk=data["lesson"], module__course=course).first()
            if lesson is None:
                raise ValidationError({"lesson": ["This lesson is not part of this course."]})
            if lesson.type != Lesson.Type.ASSIGNMENT:
                raise ValidationError({"lesson": ['Only a lesson of type "Assignment" can hold an assignment.']})
            taken = Assignment.objects.filter(lesson=lesson).exclude(pk=getattr(assignment, "pk", None)).first()
            if taken is not None:
                raise ValidationError({"lesson": [f"This lesson already holds the assignment “{taken.title}”."]})
    if lesson is not None:
        module = lesson.module
    return module, lesson


SETTINGS_FIELDS = ("title", "instructions", "submission_type", "allowed_file_types", "max_file_size_mb", "points",
                   "due_at", "accepts_late", "late_penalty_percent", "max_attempts", "completion_rule", "pass_mark",
                   "is_active")


def _settings(data):
    fields = {k: data[k] for k in SETTINGS_FIELDS if k in data}
    if data.get("due_date") is not None:
        fields["due_at"] = end_of_day(data["due_date"])
    elif "due_date" in data:
        fields["due_at"] = None
    return fields


def _check(assignment, rubric):
    if assignment.accepts_files and not assignment.allowed_file_types:
        raise ValidationError({"allowed_file_types": ["Choose at least one allowed file type."]})
    if rubric is None:
        return
    if len(rubric) > MAX_RUBRIC_CRITERIA:
        raise ValidationError({"rubric": [f"A rubric can have at most {MAX_RUBRIC_CRITERIA} criteria."]})
    names = [c["name"].strip() for c in rubric]
    if any(not n for n in names):
        raise ValidationError({"rubric": ["Every criterion needs a name."]})
    if len({n.casefold() for n in names}) != len(names):
        raise ValidationError({"rubric": ["Two criteria have the same name."]})
    total = sum(c["max_points"] for c in rubric)
    if rubric and total != assignment.points:
        raise ValidationError({"rubric": [f"The rubric adds up to {total} points; it must equal the assignment's "
                                          f"{assignment.points} points."]})


def _write_rubric(assignment, rubric):
    assignment.criteria.all().delete()  # submissions keep their own rubric snapshot
    RubricCriterion.objects.bulk_create(
        RubricCriterion(assignment=assignment, name=c["name"].strip(), max_points=c["max_points"], order=i)
        for i, c in enumerate(rubric))


@transaction.atomic
def create_assignment(course, data, user, request=None) -> Assignment:
    workflow.assert_editable(course, user)
    module, lesson = _placement(course, data)
    fields = _settings(data)
    platform = get_platform_settings()
    fields.setdefault("late_penalty_percent", platform.late_penalty_percent)
    fields.setdefault("pass_mark", platform.default_pass_mark)
    if fields.get("submission_type", Assignment.SubmissionType.FILE) != Assignment.SubmissionType.TEXT:
        fields.setdefault("allowed_file_types", list(DEFAULT_FILE_TYPES))
    assignment = Assignment(course=course, module=module, lesson=lesson, **fields)
    rubric = data.get("rubric")
    _check(assignment, rubric)
    assignment.full_clean()
    assignment.save()
    if rubric:
        _write_rubric(assignment, rubric)
    audit(A.ASSIGNMENT_CREATED, request=request, actor=user, target=assignment, metadata={"course_id": course.pk})
    return assignment


@transaction.atomic
def update_assignment(assignment, data, user, request=None) -> Assignment:
    """Change settings and/or replace the rubric. Past submissions are untouched (snapshots)."""
    assignment = Assignment.objects.select_for_update().select_related("course", "module", "lesson").get(pk=assignment.pk)
    workflow.assert_editable(assignment.course, user)
    module, lesson = _placement(assignment.course, data, assignment)
    fields = _settings(data)
    changed = sorted(k for k, v in fields.items() if getattr(assignment, k) != v)
    for key, value in fields.items():
        setattr(assignment, key, value)
    if (module, lesson) != (assignment.module, assignment.lesson):
        changed.append("placement")
    assignment.module, assignment.lesson = module, lesson
    rubric = data.get("rubric")
    if rubric is None and "points" in fields and assignment.criteria.exists():
        rubric_now = [{"name": c.name, "max_points": c.max_points} for c in assignment.criteria.all()]
        _check(assignment, rubric_now)  # changing the points must keep an existing rubric consistent
    _check(assignment, rubric)
    assignment.version += 1
    assignment.full_clean()
    assignment.save()
    if rubric is not None:
        _write_rubric(assignment, rubric)
        changed.append("rubric")
    audit(A.ASSIGNMENT_UPDATED, request=request, actor=user, target=assignment,
          metadata={"fields": changed, "version": assignment.version})
    return assignment


@transaction.atomic
def delete_assignment(assignment, user, request=None):
    workflow.assert_editable(assignment.course, user)
    if assignment.submissions.exists():
        raise Conflict("Students have already started or submitted work for this assignment, so it can't be deleted. "
                       "Deactivate it instead (their work and grades stay available).")
    snapshot = {"target_type": "assignments.assignment", "target_id": str(assignment.pk),
                "target_repr": assignment.title[:200]}
    course_id = assignment.course_id
    assignment.delete()
    audit(A.ASSIGNMENT_DELETED, request=request, actor=user, metadata={"course_id": course_id}, **snapshot)


@transaction.atomic
def add_attachment(assignment, upload, user) -> AssignmentAttachment:
    assignment = Assignment.objects.select_for_update().select_related("course").get(pk=assignment.pk)
    workflow.assert_editable(assignment.course, user)
    if assignment.attachments.count() >= MAX_ATTACHMENTS:
        raise ValidationError({"file": [f"An assignment can have at most {MAX_ATTACHMENTS} attachments."]})
    data, original, ext = validate_upload(upload, RESOURCE_EXTENSIONS, ATTACHMENT_MAX_BYTES)
    order = (assignment.attachments.aggregate(m=Max("order"))["m"] or 0) + 1
    return AssignmentAttachment.objects.create(assignment=assignment, original_name=original, size_bytes=len(data),
                                               order=order, file=ContentFile(data, name=f"attachment{ext}"))


@transaction.atomic
def remove_attachment(attachment, user):
    workflow.assert_editable(attachment.assignment.course, user)
    attachment.delete()  # the stored file is removed on commit (signals)


def copy_course_assignments(source, clone):
    """Course duplication (courses.workflow.course_duplicated): copy every assignment, its rubric and its
    attachments (files copied), matched to the clone's modules/lessons by position. No submissions."""
    modules = {m.order: m for m in clone.modules.all()}
    lessons = {(l.module.order, l.order): l for l in Lesson.objects.filter(module__course=clone).select_related("module")}
    fields = [f for f in SETTINGS_FIELDS]
    for a in source.assignments.select_related("module", "lesson__module").prefetch_related("criteria", "attachments"):
        module = modules.get(a.module.order) if a.module_id else None
        lesson = lessons.get((a.lesson.module.order, a.lesson.order)) if a.lesson_id else None
        copy = Assignment.objects.create(course=clone, module=lesson.module if lesson else module, lesson=lesson,
                                         **{f: getattr(a, f) for f in fields})
        RubricCriterion.objects.bulk_create(RubricCriterion(assignment=copy, name=c.name, max_points=c.max_points,
                                                            order=c.order) for c in a.criteria.all())
        for att in a.attachments.all():
            try:
                with att.file.open("rb") as fh:
                    content = ContentFile(fh.read(), name=f"attachment{att.file.name[att.file.name.rfind('.'):]}")
            except FileNotFoundError:
                continue
            AssignmentAttachment.objects.create(assignment=copy, original_name=att.original_name,
                                                size_bytes=att.size_bytes, order=att.order, file=content)


# --- Student access -------------------------------------------------------------------------------------------------

def student_assignment(user, assignment_id):
    """(assignment, enrollment) for an active student enrolled in the assignment's (published or
    archived) course, or the right error without revealing assignments of other courses."""
    if not getattr(user, "is_authenticated", False):
        raise NotAuthenticated()
    assignment = (Assignment.objects.select_related("course", "module", "lesson__module")
                  .filter(pk=assignment_id, is_active=True).first())
    if assignment is not None:
        enrollment = learning.enrollment_for(user, assignment.course_id)
        if enrollment is not None:
            return assignment, enrollment
        if assignment.course.status == Course.Status.PUBLISHED:
            raise PermissionDenied("Enroll in this course to see its assignments.")
    raise NotFound("Assignment not found.")


def own_submission(user, submission_id, *, write=False) -> Submission:
    """The student's own submission (another student's id -> 404). Writes also need course access."""
    sub = (Submission.objects.select_related("assignment__course", "assignment__lesson")
           .filter(pk=submission_id, student=user).first())
    if sub is None:
        raise NotFound("Submission not found.")
    if write and (learning.enrollment_for(user, sub.assignment.course_id) is None or not sub.assignment.is_active):
        raise PermissionDenied("You no longer have access to this assignment.")
    return sub


class State:
    """Where one student stands with one assignment (§4.7 rules 1–3, 7, 8)."""

    def __init__(self, assignment, rows, now=None):
        self.now = now or timezone.now()
        self.rows = sorted(rows, key=lambda r: -r.attempt_number)
        counted = [r for r in self.rows if r.status in Submission.COUNTED]
        self.history = [r for r in self.rows if r.status != ST.DRAFT]
        self.latest = counted[0] if counted else None
        self.used = len(counted)
        self.draft = next((r for r in self.rows if r.status == ST.DRAFT), None)
        self.granted = self.latest is not None and self.latest.status == ST.RESUBMISSION_REQUESTED
        self.deadline = (self.latest.resubmit_until if self.granted and self.latest.resubmit_until
                         else assignment.due_at)
        self.past_due = self.deadline is not None and self.now > self.deadline
        awaiting = any(r.status == ST.SUBMITTED for r in counted)
        base_left = max(0, assignment.max_attempts - self.used)
        self.attempts_left = base_left or (1 if self.granted else 0)
        if not assignment.is_active:
            self.reason = "This assignment is closed."
        elif awaiting:
            self.reason = "Your submission is waiting to be graded. Withdraw it first if you want to change it."
        elif not self.attempts_left:
            self.reason = "You have used all your attempts for this assignment."
        elif self.past_due and not assignment.accepts_late:
            self.reason = "The deadline has passed and this assignment does not accept late submissions."
        else:
            self.reason = None
        graded = [r for r in self.rows if r.graded_at is not None]
        self.counting = max(graded, key=lambda r: r.graded_at) if graded else None
        # Derived status for the student page: pending / submitted / graded / late ("Overdue")
        self.note = ""
        if self.latest is None or self.latest.status == ST.RESUBMISSION_REQUESTED:
            self.status = "late" if self.past_due else "pending"
            if self.granted:
                self.note = "Your instructor asked you to revise and resubmit this assignment."
        else:
            self.status = "submitted" if self.latest.status == ST.SUBMITTED else "graded"

    @property
    def can_submit(self):
        return self.reason is None

    @property
    def will_be_late(self):
        return self.can_submit and self.past_due


def state_for(assignment, student, now=None) -> State:
    return State(assignment, list(Submission.objects.filter(assignment=assignment, student=student)), now)


def states_for(student, assignments, now=None) -> dict:
    rows = {}
    for r in Submission.objects.filter(student=student, assignment__in=assignments):
        rows.setdefault(r.assignment_id, []).append(r)
    now = now or timezone.now()
    return {a.pk: State(a, rows.get(a.pk, []), now) for a in assignments}


def student_assignments(student, course_id=None):
    """Active assignments of every course the student can currently learn in."""
    courses = Enrollment.objects.filter(student=student, course__status__in=learning.ACCESSIBLE_STATUSES)
    if course_id is not None:
        courses = courses.filter(course_id=course_id)
    return (Assignment.objects.filter(course_id__in=courses.values("course_id"), is_active=True)
            .select_related("course", "module", "lesson__module")
            .order_by("due_at", "course_id", "pk"))


def _lock(assignment_id, student):
    """Serialise one student's writes on one assignment (row lock on the assignment)."""
    return Assignment.objects.select_for_update().get(pk=assignment_id)


def _next_attempt_number(assignment, student):
    return (Submission.objects.filter(assignment=assignment, student=student)
            .aggregate(m=Max("attempt_number"))["m"] or 0) + 1


def save_draft(user, assignment_id, text=None) -> Submission:
    """Get or create the student's draft (the next attempt) and optionally save its text."""
    assignment, _ = student_assignment(user, assignment_id)
    for _try in range(2):
        try:
            with transaction.atomic():
                assignment = _lock(assignment.pk, user)
                state = state_for(assignment, user)
                if not state.can_submit:
                    raise Conflict(state.reason)
                draft = state.draft or Submission.objects.create(
                    assignment=assignment, student=user, attempt_number=_next_attempt_number(assignment, user))
                if text is not None and text != draft.text:
                    draft.text = text
                    draft.save(update_fields=["text", "updated_at"])
                return draft
        except IntegrityError:  # a concurrent request created the draft first: use it
            continue
    raise Conflict("Your draft could not be saved. Please try again.")


def add_file(user, submission_id, upload) -> SubmissionFile:
    sub = own_submission(user, submission_id, write=True)
    assignment = sub.assignment
    if sub.status != ST.DRAFT:
        raise Conflict("Files can only be added before submitting.")
    if not assignment.accepts_files:
        raise ValidationError({"file": ["This assignment takes a written answer, not files."]})
    data, original, ext = validate_upload(upload, assignment.allowed_extensions, assignment.max_file_size_mb * MB)
    with transaction.atomic():
        _lock(assignment.pk, user)
        sub = Submission.objects.select_for_update().get(pk=sub.pk)
        if sub.status != ST.DRAFT:
            raise Conflict("Files can only be added before submitting.")
        if sub.files.count() >= MAX_FILES_PER_SUBMISSION:
            raise ValidationError({"file": [f"You can attach at most {MAX_FILES_PER_SUBMISSION} files."]})
        return SubmissionFile.objects.create(submission=sub, original_name=original, size_bytes=len(data),
                                             file=ContentFile(data, name=f"submission{ext}"))


def remove_file(user, file_id):
    row = SubmissionFile.objects.select_related("submission").filter(pk=file_id, submission__student=user).first()
    if row is None:
        raise NotFound("File not found.")
    own_submission(user, row.submission_id, write=True)
    with transaction.atomic():
        sub = Submission.objects.select_for_update().get(pk=row.submission_id)
        if sub.status != ST.DRAFT:
            raise Conflict("Submitted files can't be removed. Withdraw the submission instead.")
        row.delete()  # the stored file is removed on commit (signals)


def submit(user, submission_id, text=None) -> tuple[Submission, bool]:
    """(submission, newly_submitted). A repeated submit returns the stored submission unchanged."""
    sub = own_submission(user, submission_id, write=True)
    if sub.status in Submission.COUNTED:
        return sub, False
    if sub.status != ST.DRAFT:
        raise Conflict("This submission was withdrawn.")
    with transaction.atomic():
        assignment = _lock(sub.assignment_id, user)
        sub = Submission.objects.select_for_update().get(pk=sub.pk)
        if sub.status in Submission.COUNTED:
            return sub, False
        if sub.status != ST.DRAFT:
            raise Conflict("This submission was withdrawn.")
        if text is not None:
            sub.text = text
        state = state_for(assignment, user)
        if not state.can_submit:
            raise Conflict(state.reason)
        files = sub.files.count()
        has_text = bool(sub.text.strip())
        kind = assignment.submission_type
        if kind == Assignment.SubmissionType.FILE and not files:
            raise ValidationError({"files": ["Attach at least one file before submitting."]})
        if kind == Assignment.SubmissionType.TEXT and not has_text:
            raise ValidationError({"text": ["Write your answer before submitting."]})
        if kind == Assignment.SubmissionType.TEXT_AND_FILE and not (files or has_text):
            raise ValidationError({"text": ["Write an answer or attach a file before submitting."]})
        now = timezone.now()
        sub.status = ST.SUBMITTED
        sub.submitted_at = now
        sub.is_late = state.deadline is not None and now > state.deadline
        sub.deadline_snapshot = state.deadline
        sub.points_snapshot = assignment.points
        sub.late_penalty_snapshot = assignment.late_penalty_percent
        sub.rubric_snapshot = [{"id": c.pk, "name": c.name, "max_points": c.max_points} for c in assignment.criteria.all()]
        sub.assignment_snapshot = {"title": assignment.title, "instructions": assignment.instructions,
                                   "version": assignment.version}
        sub.save()
        if assignment.completion_rule == Assignment.Completion.SUBMIT:
            _complete_lesson(assignment, user)
        transaction.on_commit(lambda: assignment_submitted.send(sender=Submission, submission=sub))
    return sub, True


def withdraw(user, submission_id) -> Submission:
    sub = own_submission(user, submission_id, write=True)
    with transaction.atomic():
        _lock(sub.assignment_id, user)
        sub = Submission.objects.select_for_update().get(pk=sub.pk)
        if sub.status != ST.SUBMITTED:
            raise Conflict("Only a submission that has not been graded yet can be withdrawn.")
        sub.status = ST.WITHDRAWN
        sub.withdrawn_at = timezone.now()
        sub.save(update_fields=["status", "withdrawn_at", "updated_at"])
        for row in sub.files.all():
            row.delete()  # files removed on commit
    return sub


def _complete_lesson(assignment, student):
    if assignment.lesson_id:
        enrollment = learning.enrollment_for(student, assignment.course_id)
        if enrollment is not None:
            learning.complete_lesson(enrollment, assignment.lesson)


# --- Course owners / LMS admins: review and grading --------------------------------------------------------------------

def managed_submissions(user):
    """Submissions of courses the user manages. Drafts are the student's private work: never listed."""
    return (Submission.objects.filter(assignment__course__in=workflow.managed_courses(user))
            .exclude(status=ST.DRAFT))


def _rubric_score(sub, rubric_scores):
    criteria = {c["id"]: c for c in sub.rubric_snapshot}
    if not criteria:
        raise ValidationError({"rubric_scores": ["This submission has no rubric; give a score instead."]})
    given = {}
    for item in rubric_scores:
        c = criteria.get(item["criterion"])
        if c is None or item["criterion"] in given:
            raise ValidationError({"rubric_scores": [f"Criterion {item['criterion']} is not part of this rubric."]})
        if not 0 <= item["points"] <= c["max_points"]:
            raise ValidationError({"rubric_scores": [f"“{c['name']}” is scored 0–{c['max_points']} points."]})
        given[item["criterion"]] = item["points"]
    if set(given) != set(criteria):
        raise ValidationError({"rubric_scores": ["Score every criterion of the rubric."]})
    rows = [{**criteria[cid], "points": pts} for cid, pts in given.items()]
    total_max = sum(c["max_points"] for c in criteria.values())
    return _percent(Decimal(sum(given.values()) * 100) / Decimal(total_max)), rows


def grade(user, submission_id, *, score_percent=None, rubric_scores=None, feedback="", waive_late_penalty=False,
          notify=True, request=None) -> Submission:
    sub = managed_submissions(user).filter(pk=submission_id).first()
    if sub is None:
        raise NotFound("Submission not found.")
    with transaction.atomic():
        sub = (Submission.objects.select_for_update().select_related("assignment__lesson", "student")
               .get(pk=sub.pk))
        if sub.status not in (ST.SUBMITTED, ST.GRADED):
            raise Conflict("Only a submitted or graded attempt can be graded."
                           if sub.status != ST.RESUBMISSION_REQUESTED else
                           "A resubmission was requested for this attempt; grade the student's new attempt instead.")
        rows = []
        if rubric_scores:
            score, rows = _rubric_score(sub, rubric_scores)
        elif score_percent is not None:
            score = _percent(score_percent)
        else:
            raise ValidationError({"score_percent": ["Give a score (0–100) or score every rubric criterion."]})
        penalty = 0 if (not sub.is_late or waive_late_penalty) else (sub.late_penalty_snapshot or 0)
        action = GradeRecord.Action.REGRADED if sub.status == ST.GRADED else GradeRecord.Action.GRADED
        now = timezone.now()
        sub.status = ST.GRADED
        sub.score_percent = score
        sub.late_penalty_percent = penalty
        sub.final_percent = apply_late_penalty(score, penalty)
        sub.rubric_scores = rows
        sub.feedback = feedback
        sub.graded_by, sub.graded_at = user, now
        sub.save()
        GradeRecord.objects.create(submission=sub, action=action, grader=user, grader_name=user.full_name,
                                   score_percent=score, late_penalty_percent=penalty, final_percent=sub.final_percent,
                                   points_possible=sub.points_snapshot, rubric_scores=rows, feedback=feedback,
                                   notify_student=notify)
        audit(A.SUBMISSION_GRADED, request=request, actor=user, target=sub,
              metadata={"assignment_id": sub.assignment_id, "student_id": sub.student_id, "final_percent": str(sub.final_percent),
                        "late_penalty_percent": penalty, "regrade": action == GradeRecord.Action.REGRADED})
        assignment = sub.assignment
        if assignment.completion_rule == Assignment.Completion.PASS and sub.final_percent >= assignment.pass_mark:
            _complete_lesson(assignment, sub.student)
        transaction.on_commit(lambda: submission_graded.send(sender=Submission, submission=sub, notify=notify))
    return sub


def request_resubmission(user, submission_id, *, note="", resubmit_until=None, notify=True, request=None) -> Submission:
    sub = managed_submissions(user).filter(pk=submission_id).first()
    if sub is None:
        raise NotFound("Submission not found.")
    with transaction.atomic():
        _lock(sub.assignment_id, sub.student)
        sub = Submission.objects.select_for_update().select_related("assignment").get(pk=sub.pk)
        if sub.status not in (ST.SUBMITTED, ST.GRADED):
            raise Conflict("A resubmission can be requested only for a submitted or graded attempt.")
        newer = (Submission.objects.filter(assignment=sub.assignment, student=sub.student,
                                           attempt_number__gt=sub.attempt_number, status__in=Submission.COUNTED).exists())
        if newer:
            raise Conflict("The student has already submitted a newer attempt.")
        now = timezone.now()
        if resubmit_until is not None and resubmit_until <= now:
            raise ValidationError({"resubmit_until": ["Choose a date in the future."]})
        default = now + timedelta(days=RESUBMIT_DEFAULT_DAYS)
        if sub.assignment.due_at and sub.assignment.due_at > default:
            default = sub.assignment.due_at
        sub.status = ST.RESUBMISSION_REQUESTED
        sub.resubmission_note = note
        sub.resubmit_until = resubmit_until or default
        sub.save(update_fields=["status", "resubmission_note", "resubmit_until", "updated_at"])
        GradeRecord.objects.create(submission=sub, action=GradeRecord.Action.RESUBMISSION_REQUESTED, grader=user,
                                   grader_name=user.full_name, score_percent=sub.score_percent,
                                   late_penalty_percent=sub.late_penalty_percent, final_percent=sub.final_percent,
                                   points_possible=sub.points_snapshot, feedback=note, notify_student=notify)
        audit(A.SUBMISSION_RESUBMISSION_REQUESTED, request=request, actor=user, target=sub,
              metadata={"assignment_id": sub.assignment_id, "student_id": sub.student_id,
                        "resubmit_until": sub.resubmit_until.isoformat()})
        transaction.on_commit(lambda: resubmission_requested.send(sender=Submission, submission=sub, notify=notify))
    return sub


def needs_review_count(user) -> int:
    return managed_submissions(user).filter(status=ST.SUBMITTED).count()


def todo_count(student) -> int:
    """Assignments the student can still submit and hasn't (pending or overdue): the sidebar badge."""
    assignments = list(student_assignments(student))
    states = states_for(student, assignments)
    return sum(1 for s in states.values() if s.can_submit and s.status in ("pending", "late"))


# --- Lesson completion (requirement 14, consistent with U56) ----------------------------------------------------------

def assignment_lesson_guard(enrollment, lesson):
    assignment = Assignment.objects.filter(lesson=lesson, is_active=True).first()
    if assignment is None:
        return None
    if assignment.completion_rule == Assignment.Completion.PASS:
        return (f"Get a passing grade ({assignment.pass_mark}% or more) on the assignment “{assignment.title}” "
                "to complete this lesson.")
    return f"Submit the assignment “{assignment.title}” to complete this lesson."


def course_counts(course):
    """Per assignment of a course (builder / instructor lists): submissions to review and total."""
    return {r["assignment_id"]: r for r in (Submission.objects.filter(assignment__course=course).exclude(status=ST.DRAFT)
                                            .values("assignment_id").annotate(n=Count("id")))}
