"""Quiz rules (Phase 8) — BACKEND_PROGRESS.md §4.6.

Authoring (course owner / LMS admin, through courses.workflow ownership):
  * a quiz belongs to one course; its module and lesson must belong to that course; a lesson can
    hold one quiz and must be of type "quiz";
  * 1–100 questions; multiple choice = 2–4 choices with exactly one correct; true/false = the
    choices "True" and "False" with exactly one correct; points 1–100;
  * saving replaces the question list atomically (ids must belong to this quiz) and bumps `version`;
  * a quiz with attempts can't be deleted (deactivate it); archived courses are read-only and an
    instructor can't edit a course that is waiting for review (same rules as the curriculum).

Attempts (active enrolled students; the course must be published or archived):
  * starting returns the open attempt if there is one (resume after a reload / lost connection);
    otherwise it needs the quiz to be open (availability window), to have questions, and an attempt
    left. The questions are frozen in a snapshot (shuffled per attempt when enabled);
  * deadline = start + time limit, never after the quiz's closing time; checked on the server with
    GRACE_SECONDS for network latency. After it, answers are refused and the attempt is scored on
    the answers saved before it ("expired"). Overdue attempts are finished lazily (whenever the
    student touches the quiz) and by `manage.py expire_quiz_attempts`;
  * submitting is idempotent: a second submit (double click, retry, two tabs) returns the stored
    result and never re-grades. All attempt writes lock the attempt row inside one transaction
    (SQLite: IMMEDIATE transactions; PostgreSQL: SELECT … FOR UPDATE);
  * score = points earned / points possible × 100 (2 decimals); unanswered = incorrect;
    passed = score ≥ the pass mark frozen at the start;
  * passing a quiz linked to a lesson completes that lesson (learning service). Such a lesson can't
    be marked complete by hand (U56).
"""
import secrets
from decimal import ROUND_HALF_UP, Decimal
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max, Q, Sum
from django.dispatch import Signal
from django.utils import timezone
from rest_framework.exceptions import NotAuthenticated, NotFound, PermissionDenied, ValidationError

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.services import get_platform_settings
from apps.courses import workflow
from apps.courses.models import Course, Lesson, Module
from apps.courses.workflow import Conflict
from apps.learning import services as learning
from apps.learning.models import Enrollment

from .models import MAX_CHOICES, MAX_QUESTIONS, MIN_CHOICES, AttemptAnswer, Choice, Question, Quiz, QuizAttempt

A = AuditLog.Action
ST = QuizAttempt.Status
GRACE_SECONDS = 30
TRUE_FALSE = ("True", "False")

# Cross-app event (Phase 10 notifications, Phase 12 achievements subscribe). kwargs: attempt
quiz_attempt_submitted = Signal()


# --- Authoring ------------------------------------------------------------------------------------------------

def managed_quizzes(user):
    return Quiz.objects.filter(course__in=workflow.managed_courses(user))


def _clean_questions(questions):
    """Normalise and validate the question list. Raises ValidationError with indexed messages."""
    if not questions:
        raise ValidationError({"questions": ["Add at least one question."]})
    if len(questions) > MAX_QUESTIONS:
        raise ValidationError({"questions": [f"A quiz can have at most {MAX_QUESTIONS} questions."]})
    errors, ids = {}, set()
    for i, q in enumerate(questions):
        problems = []
        choices = [{"text": c["text"].strip(), "is_correct": bool(c.get("is_correct"))} for c in q["choices"]]
        if any(not c["text"] for c in choices):
            problems.append("Choices can't be empty.")
        if q.get("type") == Question.Type.TRUE_FALSE:
            texts = sorted(c["text"].capitalize() for c in choices)
            if len(choices) != 2 or texts != sorted(TRUE_FALSE):
                problems.append('A true/false question has exactly the choices "True" and "False".')
            else:
                correct = next((c["text"].capitalize() for c in choices if c["is_correct"]), None)
                choices = [{"text": t, "is_correct": t == correct} for t in TRUE_FALSE]  # always True, False
        elif not MIN_CHOICES <= len(choices) <= MAX_CHOICES:
            problems.append(f"Give {MIN_CHOICES} to {MAX_CHOICES} choices.")
        if len({c["text"].casefold() for c in choices}) != len(choices):
            problems.append("Two choices have the same text.")
        if sum(c["is_correct"] for c in choices) != 1:
            problems.append("Mark exactly one choice as correct.")
        if q.get("id") is not None:
            if q["id"] in ids:
                problems.append("This question appears twice.")
            ids.add(q["id"])
        if problems:
            errors[str(i)] = problems
        q["choices"] = choices
    if errors:
        raise ValidationError({"questions": errors})
    return questions


def _placement(course, data, quiz=None):
    """Resolve module/lesson ids (they must belong to this course). The lesson decides the module."""
    module, lesson = (quiz.module, quiz.lesson) if quiz else (None, None)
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
            if lesson.type != Lesson.Type.QUIZ:
                raise ValidationError({"lesson": ['Only a lesson of type "Quiz" can hold a quiz.']})
            taken = Quiz.objects.filter(lesson=lesson).exclude(pk=getattr(quiz, "pk", None)).first()
            if taken is not None:
                raise ValidationError({"lesson": [f"This lesson already holds the quiz “{taken.title}”."]})
    if lesson is not None:
        module = lesson.module
    return module, lesson


SETTINGS_FIELDS = ("title", "description", "time_limit_minutes", "pass_mark", "max_attempts", "shuffle_questions",
                   "show_answers", "is_active", "available_from", "available_until")


def _check_window(available_from, available_until):
    if available_from and available_until and available_until <= available_from:
        raise ValidationError({"available_until": ["The closing time must be after the opening time."]})


@transaction.atomic
def create_quiz(course, data, user, request=None) -> Quiz:
    workflow.assert_editable(course, user)
    questions = _clean_questions(data.get("questions") or [])
    if any(q.get("id") is not None for q in questions):
        raise ValidationError({"questions": ["New quizzes can't refer to existing questions."]})
    module, lesson = _placement(course, data)
    fields = {k: data[k] for k in SETTINGS_FIELDS if k in data}
    fields.setdefault("pass_mark", get_platform_settings().default_pass_mark)
    _check_window(fields.get("available_from"), fields.get("available_until"))
    quiz = Quiz.objects.create(course=course, module=module, lesson=lesson, **fields)
    _write_questions(quiz, questions)
    audit(A.QUIZ_CREATED, request=request, actor=user, target=quiz,
          metadata={"course_id": course.pk, "questions": len(questions)})
    return quiz


@transaction.atomic
def update_quiz(quiz, data, user, request=None) -> Quiz:
    """Change settings and/or replace the questions. Past attempts are untouched (snapshots)."""
    quiz = Quiz.objects.select_for_update().select_related("course", "module", "lesson").get(pk=quiz.pk)
    workflow.assert_editable(quiz.course, user)
    module, lesson = _placement(quiz.course, data, quiz)
    changed = sorted(k for k in SETTINGS_FIELDS if k in data and getattr(quiz, k) != data[k])
    for key in SETTINGS_FIELDS:
        if key in data:
            setattr(quiz, key, data[key])
    _check_window(quiz.available_from, quiz.available_until)
    if (module, lesson) != (quiz.module, quiz.lesson):
        changed.append("placement")
    quiz.module, quiz.lesson = module, lesson
    if "questions" in data:
        questions = _clean_questions(data["questions"])
        own = set(quiz.questions.values_list("pk", flat=True))
        foreign = [q["id"] for q in questions if q.get("id") is not None and q["id"] not in own]
        if foreign:
            raise NotFound(f"Question {foreign[0]} was not found in this quiz.")
        _write_questions(quiz, questions)
        changed.append("questions")
    quiz.version += 1
    quiz.save()
    audit(A.QUIZ_UPDATED, request=request, actor=user, target=quiz, metadata={"fields": changed, "version": quiz.version})
    return quiz


def _write_questions(quiz, questions):
    """Make the quiz's questions exactly `questions` (order = list order). Listed ids are updated,
    others deleted; explanation/points omitted for an existing question keep their value. Choices
    are rewritten (attempts never point at Choice rows, so this can't touch any result)."""
    keep = {q["id"] for q in questions if q.get("id") is not None}
    quiz.questions.exclude(pk__in=keep).delete()
    existing = {q.pk: q for q in quiz.questions.all()}
    quiz.questions.update(order=F("order") + 1000)  # frees the (quiz, order) slots before renumbering
    for order, data in enumerate(questions, 1):
        question = existing.get(data.get("id")) or Question(quiz=quiz)
        question.type = data.get("type") or Question.Type.MULTIPLE_CHOICE
        question.text = data["text"].strip()
        question.order = order
        if "explanation" in data or question.pk is None:
            question.explanation = (data.get("explanation") or "").strip()
        if "points" in data or question.pk is None:
            question.points = data.get("points") or 1
        question.full_clean(exclude=["quiz"])
        question.save()
        question.choices.all().delete()
        Choice.objects.bulk_create(Choice(question=question, text=c["text"], is_correct=c["is_correct"], order=n)
                                   for n, c in enumerate(data["choices"]))


@transaction.atomic
def delete_quiz(quiz, user, request=None):
    workflow.assert_editable(quiz.course, user)
    if quiz.attempts.exists():
        raise Conflict("Students have already taken this quiz, so it can't be deleted. Deactivate it instead "
                       "(their results stay available).")
    snapshot = {"target_type": "quizzes.quiz", "target_id": str(quiz.pk), "target_repr": quiz.title[:200]}
    course_id = quiz.course_id
    quiz.delete()
    audit(A.QUIZ_DELETED, request=request, actor=user, metadata={"course_id": course_id}, **snapshot)


def copy_course_quizzes(source, clone):
    """Course duplication (courses.workflow.course_duplicated): copy every quiz, matched to the
    clone's modules/lessons by position (the clone is created with the same orders). No attempts."""
    modules = {m.order: m for m in clone.modules.all()}
    lessons = {(l.module.order, l.order): l for l in Lesson.objects.filter(module__course=clone).select_related("module")}
    for quiz in source.quizzes.select_related("module", "lesson__module").prefetch_related("questions__choices"):
        module = modules.get(quiz.module.order) if quiz.module_id else None
        lesson = lessons.get((quiz.lesson.module.order, quiz.lesson.order)) if quiz.lesson_id else None
        copy = Quiz.objects.create(
            course=clone, module=lesson.module if lesson else module, lesson=lesson, title=quiz.title,
            description=quiz.description, time_limit_minutes=quiz.time_limit_minutes, pass_mark=quiz.pass_mark,
            max_attempts=quiz.max_attempts, shuffle_questions=quiz.shuffle_questions, show_answers=quiz.show_answers,
            is_active=quiz.is_active, available_from=quiz.available_from, available_until=quiz.available_until)
        for question in quiz.questions.all():
            new = Question.objects.create(quiz=copy, type=question.type, text=question.text,
                                          explanation=question.explanation, points=question.points, order=question.order)
            Choice.objects.bulk_create(Choice(question=new, text=c.text, is_correct=c.is_correct, order=c.order)
                                       for c in question.choices.all())


# --- Student access ---------------------------------------------------------------------------------------------

def availability(quiz, now=None) -> str:
    now = now or timezone.now()
    if quiz.available_from and now < quiz.available_from:
        return "not_yet"
    if quiz.available_until and now >= quiz.available_until:
        return "closed"
    return "open"


def student_quiz(user, quiz_id):
    """(quiz, enrollment) for an active student enrolled in the quiz's (published or archived)
    course, or the right error without revealing quizzes of other courses."""
    if not getattr(user, "is_authenticated", False):
        raise NotAuthenticated()
    quiz = (Quiz.objects.select_related("course", "module", "lesson__module")
            .filter(pk=quiz_id, is_active=True).first())
    if quiz is not None:
        enrollment = learning.enrollment_for(user, quiz.course_id)
        if enrollment is not None:
            return quiz, enrollment
        if quiz.course.status == Course.Status.PUBLISHED:
            raise PermissionDenied("Enroll in this course to take its quizzes.")
    raise NotFound("Quiz not found.")


def own_attempt(user, attempt_id, *, write=False) -> QuizAttempt:
    """The student's own attempt (another student's id -> 404). Writes also need the course access."""
    attempt = (QuizAttempt.objects.select_related("quiz__course", "quiz__lesson")
               .filter(pk=attempt_id, student=user).first())
    if attempt is None:
        raise NotFound("Attempt not found.")
    if write and learning.enrollment_for(user, attempt.quiz.course_id) is None:
        raise PermissionDenied("You no longer have access to this course.")
    return attempt


def attempts_used(quiz, student) -> int:
    return QuizAttempt.objects.filter(quiz=quiz, student=student).count()


def attempts_left(quiz, student, used=None):
    if quiz.max_attempts is None:
        return None
    used = attempts_used(quiz, student) if used is None else used
    return max(0, quiz.max_attempts - used)


def is_overdue(attempt, now=None) -> bool:
    now = now or timezone.now()
    return bool(attempt.deadline_at and now > attempt.deadline_at + timedelta(seconds=GRACE_SECONDS))


def expire_overdue(quiz=None, student=None) -> int:
    """Finish every overdue open attempt (scored on saved answers). Returns how many."""
    rows = QuizAttempt.objects.filter(status=ST.IN_PROGRESS, deadline_at__isnull=False,
                                      deadline_at__lt=timezone.now() - timedelta(seconds=GRACE_SECONDS))
    if quiz is not None:
        rows = rows.filter(quiz=quiz)
    if student is not None:
        rows = rows.filter(student=student)
    done = 0
    for pk in rows.values_list("pk", flat=True):
        _, finished = finish_attempt(pk)
        done += finished
    return done


def _snapshot(quiz):
    questions = list(quiz.questions.prefetch_related("choices").order_by("order"))
    if quiz.shuffle_questions:
        secrets.SystemRandom().shuffle(questions)
    return [{
        "question_id": q.pk, "type": q.type, "text": q.text, "points": q.points, "explanation": q.explanation,
        "choices": [c.text for c in q.choices.all()],
        "correct": next(i for i, c in enumerate(q.choices.all()) if c.is_correct),
    } for q in questions]


def start_attempt(user, quiz_id) -> tuple[QuizAttempt, bool]:
    """(attempt, created). Resumes the open attempt instead of opening a second one."""
    quiz, _ = student_quiz(user, quiz_id)
    expire_overdue(quiz, user)
    with transaction.atomic():
        quiz = Quiz.objects.select_for_update().get(pk=quiz.pk)
        current = QuizAttempt.objects.filter(quiz=quiz, student=user, status=ST.IN_PROGRESS).first()
        if current is not None:
            return current, False
        now = timezone.now()
        state = availability(quiz, now)
        if state == "not_yet":
            raise Conflict("This quiz is not open yet.")
        if state == "closed":
            raise Conflict("This quiz is closed.")
        used = attempts_used(quiz, user)
        if quiz.max_attempts is not None and used >= quiz.max_attempts:
            raise Conflict("You have used all your attempts for this quiz.")
        snapshot = _snapshot(quiz)
        if not snapshot:
            raise Conflict("This quiz has no questions yet.")
        deadline = now + timedelta(minutes=quiz.time_limit_minutes) if quiz.time_limit_minutes else None
        if quiz.available_until and (deadline is None or deadline > quiz.available_until):
            deadline = quiz.available_until
        try:
            with transaction.atomic():
                attempt = QuizAttempt.objects.create(
                    quiz=quiz, student=user, attempt_number=used + 1, started_at=now, deadline_at=deadline,
                    quiz_version=quiz.version, questions_snapshot=snapshot, pass_mark_snapshot=quiz.pass_mark,
                    time_limit_snapshot=quiz.time_limit_minutes, total_questions=len(snapshot),
                    points_possible=sum(q["points"] for q in snapshot))
                AttemptAnswer.objects.bulk_create(
                    AttemptAnswer(attempt=attempt, position=i, question_id=q["question_id"]) for i, q in enumerate(snapshot))
        except IntegrityError:  # a concurrent "Start" won the race (unique constraints)
            current = QuizAttempt.objects.filter(quiz=quiz, student=user, status=ST.IN_PROGRESS).first()
            if current is None:
                raise Conflict("The attempt could not be started. Please try again.")
            return current, False
    return attempt, True


def _validate_answers(attempt, answers):
    snapshot = attempt.questions_snapshot
    seen = set()
    for a in answers:
        pos = a["position"]
        if pos >= len(snapshot) or pos in seen:
            raise ValidationError({"answers": [f"Question position {pos} is not part of this attempt."]})
        seen.add(pos)
        sel = a.get("selected")
        if sel is not None and sel >= len(snapshot[pos]["choices"]):
            raise ValidationError({"answers": [f"Choice {sel} does not exist for question {pos + 1}."]})


def _apply_answers(attempt, answers, now):
    rows = {r.position: r for r in attempt.answers.all()}
    for a in answers:
        row = rows[a["position"]]
        fields = []
        if "selected" in a and a["selected"] != row.selected_index:
            row.selected_index, row.answered_at = a["selected"], now
            fields += ["selected_index", "answered_at"]
        if "flagged" in a and a["flagged"] != row.flagged:
            row.flagged = a["flagged"]
            fields.append("flagged")
        if fields:
            row.save(update_fields=fields)


def save_answers(user, attempt_id, answers) -> QuizAttempt:
    """Autosave while the attempt runs (selected choice and flag per position)."""
    attempt = own_attempt(user, attempt_id, write=True)
    if attempt.is_finished:
        raise Conflict("This attempt has already been submitted.")
    if is_overdue(attempt):
        finish_attempt(attempt.pk)
        raise Conflict("Time is up. Your attempt was submitted with the answers saved before the deadline.")
    _validate_answers(attempt, answers)
    with transaction.atomic():
        locked = QuizAttempt.objects.select_for_update().get(pk=attempt.pk)
        if locked.is_finished:
            raise Conflict("This attempt has already been submitted.")
        _apply_answers(locked, answers, timezone.now())
    return locked


def submit_attempt(user, attempt_id, answers=None) -> tuple[QuizAttempt, bool]:
    """(attempt, newly_finished). Final answers are accepted only before the deadline (+ grace)."""
    attempt = own_attempt(user, attempt_id, write=True)
    if attempt.is_finished:
        return attempt, False  # duplicate submission: the stored result, never re-graded
    if answers:
        _validate_answers(attempt, answers)
    return finish_attempt(attempt.pk, answers=answers)


def finish_attempt(attempt_id, answers=None) -> tuple[QuizAttempt, bool]:
    """Grade and close an open attempt exactly once (row lock + status re-check)."""
    with transaction.atomic():
        attempt = QuizAttempt.objects.select_for_update().select_related("quiz__lesson").get(pk=attempt_id)
        if attempt.is_finished:
            return attempt, False
        now = timezone.now()
        late = is_overdue(attempt, now)
        if answers and not late:
            _apply_answers(attempt, answers, now)
        _grade(attempt)
        end = min(now, attempt.deadline_at) if attempt.deadline_at else now
        attempt.status = ST.EXPIRED if late else ST.SUBMITTED
        attempt.submitted_at = now
        attempt.time_taken_seconds = max(0, int((end - attempt.started_at).total_seconds()))
        attempt.save()
        if attempt.passed and attempt.quiz.lesson_id:
            enrollment = learning.enrollment_for(attempt.student, attempt.quiz.course_id)
            if enrollment is not None:
                learning.complete_lesson(enrollment, attempt.quiz.lesson)
        transaction.on_commit(lambda: quiz_attempt_submitted.send(sender=QuizAttempt, attempt=attempt))
    return attempt, True


def _grade(attempt):
    """Score from the snapshot and the saved answers only. Unanswered = incorrect."""
    snapshot = attempt.questions_snapshot
    earned = correct = 0
    for row in attempt.answers.all():
        q = snapshot[row.position]
        row.is_correct = row.selected_index is not None and row.selected_index == q["correct"]
        row.points_awarded = q["points"] if row.is_correct else 0
        row.save(update_fields=["is_correct", "points_awarded"])
        earned += row.points_awarded
        correct += row.is_correct
    possible = attempt.points_possible
    attempt.points_earned, attempt.correct_count = earned, correct
    attempt.score_percent = (Decimal(earned * 100) / Decimal(possible)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    attempt.passed = attempt.score_percent >= attempt.pass_mark_snapshot


# --- Read helpers ---------------------------------------------------------------------------------------------------

def can_review(attempt) -> bool:
    """Correct answers/explanations: only for a finished attempt of a quiz that shows answers."""
    return attempt.is_finished and attempt.quiz.show_answers


def summaries(student, quiz_ids):
    """Per quiz: attempts used, best score, passed at least once, open attempt id, last activity."""
    rows = (QuizAttempt.objects.filter(student=student, quiz_id__in=quiz_ids).values("quiz_id")
            .annotate(used=Count("id"), best=Max("score_percent"), passes=Count("id", filter=Q(passed=True)),
                      last=Max("started_at")))
    data = {r["quiz_id"]: r for r in rows}
    open_ids = dict(QuizAttempt.objects.filter(student=student, quiz_id__in=quiz_ids, status=ST.IN_PROGRESS)
                    .values_list("quiz_id", "id"))
    return {qid: {"used": data.get(qid, {}).get("used", 0), "best": data.get(qid, {}).get("best"),
                  "passed": bool(data.get(qid, {}).get("passes")), "last": data.get(qid, {}).get("last"),
                  "open_attempt_id": open_ids.get(qid)} for qid in quiz_ids}


def student_quizzes(student, course_id=None):
    """Active quizzes (with questions) of every course the student can currently learn in."""
    courses = Enrollment.objects.filter(student=student, course__status__in=learning.ACCESSIBLE_STATUSES)
    if course_id is not None:
        courses = courses.filter(course_id=course_id)
    return (Quiz.objects.filter(course_id__in=courses.values("course_id"), is_active=True)
            .annotate(question_count=Count("questions", distinct=True), total_points=Sum("questions__points"))
            .filter(question_count__gt=0)
            .select_related("course", "module", "lesson__module")
            .order_by("course_id", "module__order", "lesson__order", "pk"))


# --- U56: lessons that hold a quiz are completed by passing it ---------------------------------------------------

def quiz_lesson_guard(enrollment, lesson):
    quiz = Quiz.objects.filter(lesson=lesson, is_active=True, questions__isnull=False).first()
    if quiz is not None:
        return f"Pass the quiz “{quiz.title}” to complete this lesson."
    return None


XP_PER_QUIZ_PASSED = 25


def progress_stats(user) -> dict:
    """Phase 12 progress page: quizzes taken / passed (distinct quizzes), average of the best score per quiz,
    and 25 XP per quiz passed. Finished attempts only."""
    from django.db.models import Max

    best = (QuizAttempt.objects.filter(student=user, status__in=[QuizAttempt.Status.SUBMITTED, QuizAttempt.Status.EXPIRED],
                                       score_percent__isnull=False)
            .values("quiz").annotate(best=Max("score_percent")))
    passed = (QuizAttempt.objects.filter(student=user, passed=True).values("quiz").distinct().count())
    scores = [row["best"] for row in best]
    return {"quizzes_taken": len(scores), "quizzes_passed": passed,
            "quiz_average": round(float(sum(scores)) / len(scores)) if scores else None,
            "xp": passed * XP_PER_QUIZ_PASSED}


def first_perfect_attempt(user):
    """The earliest finished 100% attempt (perfect-score achievement re-check), or None."""
    return (QuizAttempt.objects.filter(student=user, status__in=[QuizAttempt.Status.SUBMITTED, QuizAttempt.Status.EXPIRED],
                                       score_percent__gte=100)
            .select_related("quiz", "student").order_by("submitted_at", "pk").first())
