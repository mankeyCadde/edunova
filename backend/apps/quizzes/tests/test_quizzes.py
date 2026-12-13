"""Phase 8: quiz authoring, attempts, grading, attempt limits, deadlines, history (snapshots),
privacy and the database rules behind them. BACKEND_PROGRESS.md §4.6."""
import json
import os
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.tests.test_auth_api import BrowserClient
from apps.core.models import AuditLog, PlatformSettings
from apps.courses import workflow
from apps.courses.models import Category, Course, Lesson, Module
from apps.learning import services as learning
from apps.learning.models import Enrollment, LessonProgress
from apps.quizzes import services
from apps.quizzes.models import AttemptAnswer, Choice, Question, Quiz, QuizAttempt

User = get_user_model()
LEARN, MANAGE = "/api/v1/learn", "/api/v1/manage"
EXPLANATION = "EXPLANATION-SECRET-TEXT"


def mc(text, choices, correct, points=None, explanation=None, **extra):
    q = {"text": text, "choices": [{"text": c, "isCorrect": i == correct} for i, c in enumerate(choices)], **extra}
    if points is not None:
        q["points"] = points
    if explanation is not None:
        q["explanation"] = explanation
    return q


class QuizFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.amina = User.objects.create_user("amina@edunova.so", "x", first_name="Amina", last_name="Yusuf", role="instructor")
        cls.farah = User.objects.create_user("farah@edunova.so", "x", first_name="Mohamed", last_name="Farah", role="instructor")
        cls.admin = User.objects.create_user("khadar@edunova.so", "x", role="admin")
        cls.student = User.objects.create_user("student@edunova.so", "x", first_name="Abdirahman", last_name="Ali")
        cls.other = User.objects.create_user("fartun@mail.so", "x", first_name="Fartun", last_name="Mohamud")
        cls.web = Category.objects.create(slug="web", name="Web Development", icon="bi-code-slash", color="c-blue")

    def setUp(self):
        cache.clear()
        self.course = self.make_course("Complete Web Basics Course")
        self.module1, self.module2 = self.course.modules.order_by("order")
        self.quiz_lesson = Lesson.objects.get(module=self.module2, type="quiz")
        self.quiz = self.make_quiz()
        learning.enroll(self.student, self.course.pk)
        self.enrollment = Enrollment.objects.get(student=self.student, course=self.course)

    def make_course(self, title, status="published", instructor=None):
        course = Course.objects.create(instructor=instructor or self.amina, category=self.web, title=title,
                                       subtitle="A complete short description for this test course.",
                                       objectives=["Learn"], price=0, status=status,
                                       published_at=timezone.now() if status == "published" else None)
        for m in (1, 2):
            module = Module.objects.create(course=course, title=f"Module {m}", order=m)
            Lesson.objects.create(module=module, title=f"{title} {m}.1", type="video", duration_label="10:00", order=1)
            Lesson.objects.create(module=module, title=f"{title} {m} quiz", type="quiz", duration_label="3 Qs", order=2)
        return course

    def make_quiz(self, course=None, lesson="default", **settings):
        """Three questions worth 1, 2 and 3 points; correct choices B, A, True."""
        course = course or self.course
        lesson = self.quiz_lesson if lesson == "default" else lesson
        quiz = Quiz.objects.create(course=course, lesson=lesson, module=lesson.module if lesson else None,
                                   title=settings.pop("title", "Module 2 Quiz"),
                                   **{"time_limit_minutes": 10, "pass_mark": 70, "max_attempts": 3, **settings})
        spec = [("2 + 2 = ?", ["3", "4", "5"], 1, 1, "Because 2 + 2 is 4."),
                ("Capital of Somalia?", ["Mogadishu", "Hargeisa", "Kismayo", "Baidoa"], 0, 2, EXPLANATION),
                ("HTML is a markup language.", ["True", "False"], 0, 3, "")]
        for order, (text, choices, correct, points, explanation) in enumerate(spec, 1):
            q = Question.objects.create(quiz=quiz, text=text, points=points, explanation=explanation, order=order,
                                        type="true_false" if len(choices) == 2 else "multiple_choice")
            for i, c in enumerate(choices):
                Choice.objects.create(question=q, text=c, is_correct=i == correct, order=i)
        return quiz

    def client_for(self, user=None):
        client = BrowserClient()
        if user is not None:
            client.force_login(user)
        client.get("/api/v1/auth/csrf/")
        return client

    def api(self, user, method, url, data=None, client=None):
        client = client or self.client_for(user)
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value} if "csrftoken" in client.cookies else {}
        body = json.dumps(data) if data is not None else None
        return getattr(client, method)(url, body, content_type="application/json", headers=headers)

    # student helpers
    def start(self, user=None, quiz=None):
        return self.api(user or self.student, "post", f"{LEARN}/quizzes/{(quiz or self.quiz).pk}/attempts/")

    def answer_correctly(self, attempt_json, wrong=()):
        """Answers for every position: the correct choice, except positions in `wrong`."""
        attempt = QuizAttempt.objects.get(pk=attempt_json["id"])
        return [{"position": i, "selected": (q["correct"] + 1) % len(q["choices"]) if i in wrong else q["correct"]}
                for i, q in enumerate(attempt.questions_snapshot)]

    def submit(self, attempt_id, answers=None, user=None):
        return self.api(user or self.student, "post", f"{LEARN}/attempts/{attempt_id}/submit/", {"answers": answers or []})


# --- Authoring --------------------------------------------------------------------------------------------------

class AuthoringTests(QuizFixture):
    def payload(self, **extra):
        return {"title": "Module 1 Quiz", "module": self.module1.pk, "timeLimitMinutes": 15, "passMark": 60,
                "questions": [mc("Which tag makes a link?", ["<a>", "<link>", "<href>"], 0, explanation="Anchor"),
                              mc("CSS is a programming language.", ["True", "False"], 1, type="true_false", points=2)],
                **extra}

    def test_owner_creates_a_quiz_with_questions(self):
        res = self.api(self.amina, "post", f"{MANAGE}/courses/{self.course.pk}/quizzes/", self.payload())
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        quiz = Quiz.objects.get(pk=body["id"])
        self.assertEqual((quiz.title, quiz.module, quiz.time_limit_minutes, quiz.pass_mark, quiz.max_attempts, quiz.version),
                         ("Module 1 Quiz", self.module1, 15, 60, 3, 1))
        q1, q2 = quiz.questions.order_by("order")
        self.assertEqual([c.text for c in q1.choices.all()], ["<a>", "<link>", "<href>"])
        self.assertEqual([c.is_correct for c in q2.choices.all()], [False, True])
        self.assertEqual((q2.type, q2.points, q1.explanation), ("true_false", 2, "Anchor"))
        self.assertEqual((body["questionCount"], body["totalPoints"]), (2, 3))
        self.assertTrue(body["questions"][0]["choices"][0]["isCorrect"])  # managers see the answer key
        log = AuditLog.objects.get(action=AuditLog.Action.QUIZ_CREATED)
        self.assertEqual((log.actor_id, log.target_id), (self.amina.pk, str(quiz.pk)))

    def test_pass_mark_defaults_to_the_platform_setting(self):
        PlatformSettings.objects.filter(pk=1).update(default_pass_mark=55)
        cache.clear()
        data = self.payload()
        del data["passMark"]
        res = self.api(self.amina, "post", f"{MANAGE}/courses/{self.course.pk}/quizzes/", data)
        self.assertEqual(res.json()["passMark"], 55)

    def test_invalid_quizzes_are_rejected_and_nothing_is_saved(self):
        good = mc("Q", ["a", "b"], 0)
        cases = {
            "no questions": {"questions": []},
            "one choice": {"questions": [mc("Q", ["a"], 0)]},
            "five choices": {"questions": [mc("Q", ["a", "b", "c", "d", "e"], 0)]},
            "no correct": {"questions": [{"text": "Q", "choices": [{"text": "a"}, {"text": "b"}]}]},
            "two correct": {"questions": [{"text": "Q", "choices": [{"text": "a", "isCorrect": True},
                                                                   {"text": "b", "isCorrect": True}]}]},
            "empty choice": {"questions": [mc("Q", ["a", " "], 0)]},
            "same choice twice": {"questions": [mc("Q", ["a", "A"], 0)]},
            "bad true/false": {"questions": [mc("Q", ["Yes", "No"], 0, type="true_false")]},
            "unknown question type": {"questions": [mc("Q", ["a", "b"], 0, type="essay")]},
            "points 0": {"questions": [mc("Q", ["a", "b"], 0, points=0)]},
            "points 101": {"questions": [mc("Q", ["a", "b"], 0, points=101)]},
            "empty text": {"questions": [mc("", ["a", "b"], 0)]},
            "pass mark 0": {"passMark": 0, "questions": [good]},
            "pass mark 101": {"passMark": 101, "questions": [good]},
            "time limit 0": {"timeLimitMinutes": 0, "questions": [good]},
            "attempts 0": {"maxAttempts": 0, "questions": [good]},
            "window reversed": {"availableFrom": "2030-01-02T00:00:00Z", "availableUntil": "2030-01-01T00:00:00Z",
                                "questions": [good]},
            "unknown field": {"questions": [good], "secretField": 1},
            "unknown choice field": {"questions": [{"text": "Q", "choices": [{"text": "a", "isCorrect": True, "x": 1},
                                                                            {"text": "b"}]}]},
            "existing question id": {"questions": [{**good, "id": self.quiz.questions.first().pk}]},
        }
        for name, extra in cases.items():
            with self.subTest(name):
                res = self.api(self.amina, "post", f"{MANAGE}/courses/{self.course.pk}/quizzes/",
                               {"title": "Broken quiz", **extra})
                self.assertEqual(res.status_code, 400, res.content)
        self.assertEqual(Quiz.objects.filter(title="Broken quiz").count(), 0)

    def test_true_false_choices_are_normalised(self):
        data = self.payload(questions=[mc("Water is wet.", ["false", "TRUE"], 1, type="true_false")])
        quiz = Quiz.objects.get(pk=self.api(self.amina, "post", f"{MANAGE}/courses/{self.course.pk}/quizzes/", data).json()["id"])
        self.assertEqual([(c.text, c.is_correct) for c in quiz.questions.get().choices.all()], [("True", True), ("False", False)])

    def test_placement_must_belong_to_the_course(self):
        other = self.make_course("Another Course By Farah", instructor=self.farah)
        video = Lesson.objects.get(module=self.module1, type="video")
        cases = {
            "foreign module": {"module": other.modules.first().pk},
            "foreign lesson": {"lesson": Lesson.objects.filter(module__course=other, type="quiz").first().pk},
            "not a quiz lesson": {"lesson": video.pk},
            "lesson already holds a quiz": {"lesson": self.quiz_lesson.pk},
        }
        for name, extra in cases.items():
            with self.subTest(name):
                res = self.api(self.amina, "post", f"{MANAGE}/courses/{self.course.pk}/quizzes/", self.payload(**extra))
                self.assertEqual(res.status_code, 400, res.content)
        lesson = Lesson.objects.get(module=self.module1, type="quiz")
        res = self.api(self.amina, "post", f"{MANAGE}/courses/{self.course.pk}/quizzes/",
                       self.payload(module=None, lesson=lesson.pk))
        self.assertEqual((res.json()["lessonId"], res.json()["moduleId"]), (lesson.pk, self.module1.pk))  # lesson decides

    def test_only_the_owner_and_admins_can_manage(self):
        url, detail = f"{MANAGE}/courses/{self.course.pk}/quizzes/", f"{MANAGE}/quizzes/{self.quiz.pk}/"
        before = (Quiz.objects.count(), self.quiz.version, self.quiz.title)
        for user, expected in ((self.farah, 404), (self.student, 403), (None, 401)):
            with self.subTest(user=getattr(user, "email", "anonymous")):
                self.assertEqual(self.api(user, "get", url).status_code, expected)
                self.assertEqual(self.api(user, "post", url, self.payload()).status_code, expected)
                self.assertEqual(self.api(user, "get", detail).status_code, expected)
                self.assertEqual(self.api(user, "patch", detail, {"title": "Hijacked"}).status_code, expected)
                self.assertEqual(self.api(user, "delete", detail).status_code, expected)
        self.quiz.refresh_from_db()
        self.assertEqual(before, (Quiz.objects.count(), self.quiz.version, self.quiz.title))
        self.assertEqual(self.api(self.admin, "patch", detail, {"title": "Renamed by admin"}).status_code, 200)
        self.assertEqual(self.api(self.amina, "get", url).json()[0]["title"], "Renamed by admin")

    def test_replacing_questions_keeps_unsent_explanations_and_bumps_the_version(self):
        detail = self.api(self.amina, "get", f"{MANAGE}/quizzes/{self.quiz.pk}/").json()
        q1, q2, q3 = detail["questions"]
        # the builder sends text + choices only; q2 is dropped, a new question is added, order changes
        questions = [{"id": q3["id"], "type": "true_false", "text": q3["text"], "choices": q3["choices"]},
                     {"id": q1["id"], "text": "2 + 2 equals?", "choices": q1["choices"]},
                     mc("New question?", ["yes", "no"], 0)]
        res = self.api(self.amina, "patch", f"{MANAGE}/quizzes/{self.quiz.pk}/", {"questions": questions, "passMark": 80})
        self.assertEqual(res.status_code, 200, res.content)
        quiz = Quiz.objects.get(pk=self.quiz.pk)
        rows = list(quiz.questions.order_by("order"))
        self.assertEqual([q.text for q in rows], ["HTML is a markup language.", "2 + 2 equals?", "New question?"])
        self.assertEqual((rows[1].pk, rows[1].explanation, rows[1].points), (q1["id"], "Because 2 + 2 is 4.", 1))
        self.assertEqual((rows[0].points, rows[2].points, quiz.pass_mark, quiz.version), (3, 1, 80, 2))
        self.assertFalse(Question.objects.filter(pk=q2["id"]).exists())
        self.assertEqual(AuditLog.objects.get(action=AuditLog.Action.QUIZ_UPDATED).metadata["version"], 2)

    def test_question_ids_of_another_quiz_change_nothing(self):
        other_quiz = self.make_quiz(lesson=Lesson.objects.get(module=self.module1, type="quiz"), title="Other")
        foreign = other_quiz.questions.first()
        res = self.api(self.amina, "patch", f"{MANAGE}/quizzes/{self.quiz.pk}/",
                       {"questions": [{"id": foreign.pk, "text": "Stolen", "choices": [{"text": "a", "isCorrect": True},
                                                                                         {"text": "b"}]}]})
        self.assertEqual(res.status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual((foreign.text, foreign.quiz_id, self.quiz.questions.count()), ("2 + 2 = ?", other_quiz.pk, 3))

    def test_course_state_rules_apply_to_quizzes(self):
        workflow.archive(self.course, self.amina)
        self.assertEqual(self.api(self.amina, "patch", f"{MANAGE}/quizzes/{self.quiz.pk}/", {"title": "Nope"}).status_code, 409)
        workflow.restore(self.course, self.amina)
        Course.objects.filter(pk=self.course.pk).update(status="pending")
        self.assertEqual(self.api(self.amina, "patch", f"{MANAGE}/quizzes/{self.quiz.pk}/", {"title": "Nope"}).status_code, 409)
        self.assertEqual(self.api(self.admin, "patch", f"{MANAGE}/quizzes/{self.quiz.pk}/", {"title": "Admin fix"}).status_code, 200)

    def test_a_quiz_with_attempts_cannot_be_deleted(self):
        self.start()
        res = self.api(self.amina, "delete", f"{MANAGE}/quizzes/{self.quiz.pk}/")
        self.assertEqual(res.status_code, 409)
        self.assertTrue(Quiz.objects.filter(pk=self.quiz.pk).exists())
        self.assertEqual(self.api(self.amina, "patch", f"{MANAGE}/quizzes/{self.quiz.pk}/", {"isActive": False}).status_code, 200)
        fresh = self.make_quiz(lesson=None, title="Unused")
        self.assertEqual(self.api(self.amina, "delete", f"{MANAGE}/quizzes/{fresh.pk}/").status_code, 204)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.QUIZ_DELETED, target_id=str(fresh.pk)).exists())

    def test_removing_the_module_or_lesson_keeps_the_quiz_and_its_results(self):
        attempt = self.start().json()
        self.submit(attempt["id"], self.answer_correctly(attempt))
        self.quiz_lesson.delete()
        self.module2.delete()
        quiz = Quiz.objects.get(pk=self.quiz.pk)
        self.assertEqual((quiz.module, quiz.lesson), (None, None))
        self.assertEqual(QuizAttempt.objects.get(pk=attempt["id"]).score_percent, Decimal("100.00"))

    def test_duplicating_a_course_copies_its_quizzes(self):
        clone = workflow.duplicate(self.course, self.amina)
        copy = clone.quizzes.get()
        self.assertEqual((copy.title, copy.lesson.module.course_id, copy.lesson.title, copy.questions.count()),
                         (self.quiz.title, clone.pk, self.quiz_lesson.title, 3))
        self.assertEqual(copy.attempts.count(), 0)
        self.assertEqual([c.is_correct for c in copy.questions.get(order=2).choices.all()], [True, False, False, False])


# --- Taking a quiz -----------------------------------------------------------------------------------------------

class AttemptTests(QuizFixture):
    def test_intro_and_running_attempt_never_contain_the_answers(self):
        intro = self.api(self.student, "get", f"{LEARN}/quizzes/{self.quiz.pk}/")
        self.assertEqual(intro.status_code, 200)
        body = intro.json()
        self.assertEqual((body["questionCount"], body["totalPoints"], body["attemptsLeft"], body["canStart"]), (3, 6, 3, True))
        self.assertNotIn("questions", body)
        res = self.start()
        self.assertEqual(res.status_code, 201, res.content)
        raw = res.content.decode()
        for secret in (EXPLANATION, "Because 2 + 2", "isCorrect", "correct\"", "correctIndex", "explanation"):
            self.assertNotIn(secret, raw)
        data = res.json()
        self.assertEqual([q["choices"] for q in data["questions"]][0], ["3", "4", "5"])
        self.assertEqual(data["answers"][0], {"position": 0, "selected": None, "flagged": False})
        self.assertIsNone(data["result"])
        self.assertEqual(res["Cache-Control"], "private, no-store")
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/attempts/{data['id']}/").content.decode().count(EXPLANATION), 0)

    def test_grading_uses_points_and_unanswered_is_incorrect(self):
        attempt = self.start().json()
        # 2 + 2 correct (1 pt), capital wrong (0 of 2), True/False unanswered (0 of 3) -> 1/6
        res = self.submit(attempt["id"], [{"position": 0, "selected": 1}, {"position": 1, "selected": 2}])
        self.assertEqual(res.status_code, 200, res.content)
        result = res.json()["result"]
        self.assertEqual((result["scorePercent"], result["pointsEarned"], result["pointsPossible"]), (16.67, 1, 6))
        self.assertEqual((result["correctCount"], result["incorrectCount"], result["passed"]), (1, 2, False))
        rows = list(AttemptAnswer.objects.filter(attempt_id=attempt["id"]).order_by("position"))
        self.assertEqual([(r.is_correct, r.points_awarded) for r in rows], [(True, 1), (False, 0), (False, 0)])

    def test_pass_mark_boundary(self):
        self.quiz.pass_mark = 50
        self.quiz.save()
        attempt = self.start().json()  # exactly 50 %: questions 1 + 2 = 3 of 6 points
        res = self.submit(attempt["id"], [{"position": 0, "selected": 1}, {"position": 1, "selected": 0}])
        self.assertEqual((res.json()["result"]["scorePercent"], res.json()["result"]["passed"]), (50.0, True))
        attempt = self.start().json()  # 49.99… would fail: 1 + 0 + 0
        res = self.submit(attempt["id"], [{"position": 0, "selected": 1}])
        self.assertFalse(res.json()["result"]["passed"])

    def test_review_follows_the_show_answers_setting(self):
        attempt = self.start().json()
        res = self.submit(attempt["id"], self.answer_correctly(attempt, wrong={1}))
        review = res.json()["review"]
        self.assertTrue(res.json()["reviewAvailable"])
        self.assertEqual((review[1]["correctIndex"], review[1]["selected"], review[1]["isCorrect"], review[1]["explanation"]),
                         (0, 1, False, EXPLANATION))
        Quiz.objects.filter(pk=self.quiz.pk).update(show_answers=False)
        hidden = self.api(self.student, "get", f"{LEARN}/attempts/{attempt['id']}/")
        self.assertIsNone(hidden.json()["review"])
        self.assertIsNone(hidden.json()["questions"])
        for secret in (EXPLANATION, "correctIndex", "Mogadishu"):
            self.assertNotIn(secret, hidden.content.decode())
        self.assertEqual(hidden.json()["result"]["correctCount"], 2)  # the score stays visible

    def test_resume_returns_the_open_attempt_with_saved_answers(self):
        first = self.start().json()
        res = self.api(self.student, "patch", f"{LEARN}/attempts/{first['id']}/",
                       {"answers": [{"position": 2, "selected": 1, "flagged": True}]})
        self.assertEqual(res.status_code, 200, res.content)
        again = self.start()
        self.assertEqual((again.status_code, again.json()["id"]), (200, first["id"]))
        self.assertEqual(again.json()["answers"][2], {"position": 2, "selected": 1, "flagged": True})
        self.assertEqual(QuizAttempt.objects.count(), 1)
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/quizzes/{self.quiz.pk}/").json()["openAttemptId"], first["id"])

    def test_attempt_limit(self):
        Quiz.objects.filter(pk=self.quiz.pk).update(max_attempts=2)
        for n in (1, 2):
            attempt = self.start().json()
            self.assertEqual(attempt["number"], n)
            result = self.submit(attempt["id"]).json()["result"]
            self.assertEqual((result["attemptsLeft"], result["canRetake"]), (2 - n, n < 2))
        res = self.start()
        self.assertEqual(res.status_code, 409)
        self.assertIn("all your attempts", res.json()["detail"])
        intro = self.api(self.student, "get", f"{LEARN}/quizzes/{self.quiz.pk}/").json()
        self.assertEqual((intro["attemptsUsed"], intro["attemptsLeft"], intro["canStart"], len(intro["attempts"])), (2, 0, False, 2))
        Quiz.objects.filter(pk=self.quiz.pk).update(max_attempts=None)  # unlimited
        self.assertEqual(self.start().status_code, 201)

    def test_duplicate_submissions_return_the_stored_result(self):
        attempt = self.start().json()
        first = self.submit(attempt["id"], self.answer_correctly(attempt))
        stored = QuizAttempt.objects.get(pk=attempt["id"])
        second = self.submit(attempt["id"], [{"position": i, "selected": None} for i in range(3)])  # tries to change answers
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["result"], first.json()["result"])
        again = QuizAttempt.objects.get(pk=attempt["id"])
        self.assertEqual((again.submitted_at, again.score_percent), (stored.submitted_at, Decimal("100.00")))
        self.assertEqual(self.api(self.student, "patch", f"{LEARN}/attempts/{attempt['id']}/",
                                  {"answers": [{"position": 0, "selected": 0}]}).status_code, 409)

    def test_invalid_answers_are_rejected(self):
        attempt = self.start().json()
        url = f"{LEARN}/attempts/{attempt['id']}/"
        for answers in ([{"position": 3, "selected": 0}], [{"position": 2, "selected": 2}],  # T/F has 2 choices
                        [{"position": 0, "selected": 4}], [{"position": -1}], [{"position": 0, "secret": 1}],
                        [{"position": 0, "selected": 1}, {"position": 0, "selected": 2}]):
            with self.subTest(answers=answers):
                self.assertEqual(self.api(self.student, "patch", url, {"answers": answers}).status_code, 400)
                self.assertEqual(self.submit(attempt["id"], answers).status_code, 400)
        self.assertEqual(QuizAttempt.objects.get(pk=attempt["id"]).status, "in_progress")


class DeadlineTests(QuizFixture):
    def overdue(self, attempt_id, seconds):
        now = timezone.now()  # one clock reading, so the attempt lasted exactly 10 minutes
        QuizAttempt.objects.filter(pk=attempt_id).update(deadline_at=now - timedelta(seconds=seconds),
                                                         started_at=now - timedelta(minutes=10, seconds=seconds))

    def test_deadline_is_set_by_the_server(self):
        before = timezone.now()
        attempt = self.start().json()
        row = QuizAttempt.objects.get(pk=attempt["id"])
        self.assertAlmostEqual((row.deadline_at - before).total_seconds(), 600, delta=5)
        self.assertIn("serverNow", attempt)
        Quiz.objects.filter(pk=self.quiz.pk).update(time_limit_minutes=None)
        self.submit(attempt["id"])
        self.assertIsNone(QuizAttempt.objects.get(pk=self.start().json()["id"]).deadline_at)  # untimed

    def test_late_answers_are_refused_and_the_attempt_is_scored_on_saved_answers(self):
        attempt = self.start().json()
        url = f"{LEARN}/attempts/{attempt['id']}/"
        self.api(self.student, "patch", url, {"answers": [{"position": 0, "selected": 1}]})  # 1 point saved in time
        self.overdue(attempt["id"], services.GRACE_SECONDS + 5)
        res = self.api(self.student, "patch", url, {"answers": [{"position": 1, "selected": 0}]})
        self.assertEqual(res.status_code, 409)
        row = QuizAttempt.objects.get(pk=attempt["id"])
        self.assertEqual((row.status, row.points_earned, row.time_taken_seconds), ("expired", 1, 600))
        res = self.submit(attempt["id"], self.answer_correctly(attempt))  # too late: ignored, same result
        self.assertEqual((res.json()["status"], res.json()["result"]["pointsEarned"], res.json()["result"]["expired"]),
                         ("expired", 1, True))

    def test_late_submit_ignores_the_answers_it_carries(self):
        attempt = self.start().json()
        self.overdue(attempt["id"], services.GRACE_SECONDS + 1)
        res = self.submit(attempt["id"], self.answer_correctly(attempt))
        self.assertEqual((res.json()["status"], res.json()["result"]["scorePercent"]), ("expired", 0.0))

    def test_submit_within_the_grace_period_counts(self):
        attempt = self.start().json()
        self.overdue(attempt["id"], services.GRACE_SECONDS - 10)
        res = self.submit(attempt["id"], self.answer_correctly(attempt))
        self.assertEqual((res.json()["status"], res.json()["result"]["scorePercent"]), ("submitted", 100.0))
        self.assertEqual(res.json()["result"]["timeTakenSeconds"], 600)  # capped at the deadline

    def test_interrupted_attempts_are_finished_lazily_and_by_the_command(self):
        attempt = self.start().json()
        self.overdue(attempt["id"], 3600)
        intro = self.api(self.student, "get", f"{LEARN}/quizzes/{self.quiz.pk}/").json()
        self.assertIsNone(intro["openAttemptId"])
        self.assertEqual(QuizAttempt.objects.get(pk=attempt["id"]).status, "expired")
        other = self.start().json()  # attempt 2 can start right away
        self.assertEqual(other["number"], 2)
        self.overdue(other["id"], 3600)
        out = StringIO()
        call_command("expire_quiz_attempts", stdout=out)
        self.assertIn("Finished 1", out.getvalue())
        self.assertEqual(QuizAttempt.objects.get(pk=other["id"]).status, "expired")

    def test_availability_window(self):
        now = timezone.now()
        Quiz.objects.filter(pk=self.quiz.pk).update(available_from=now + timedelta(days=1))
        self.assertEqual(self.start().status_code, 409)
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/quizzes/{self.quiz.pk}/").json()["availability"], "not_yet")
        Quiz.objects.filter(pk=self.quiz.pk).update(available_from=now - timedelta(days=2), available_until=now - timedelta(days=1))
        self.assertEqual(self.start().status_code, 409)
        closes = now + timedelta(minutes=3)  # closes before the 10-minute limit ends
        Quiz.objects.filter(pk=self.quiz.pk).update(available_until=closes)
        attempt = QuizAttempt.objects.get(pk=self.start().json()["id"])
        self.assertEqual(attempt.deadline_at, closes)


# --- History ---------------------------------------------------------------------------------------------------

class HistoryTests(QuizFixture):
    def edit_everything(self):
        """The instructor changes the answer key, deletes a question, changes points and the pass mark."""
        detail = self.api(self.amina, "get", f"{MANAGE}/quizzes/{self.quiz.pk}/").json()
        q1, q2, _ = detail["questions"]
        changed = [{"id": q1["id"], "text": "2 + 2 = ? (edited)", "points": 10,
                    "choices": [{"text": "3", "isCorrect": True}, {"text": "4"}, {"text": "5"}]},
                   {"id": q2["id"], "text": q2["text"], "choices": q2["choices"], "explanation": "Changed"}]
        res = self.api(self.amina, "patch", f"{MANAGE}/quizzes/{self.quiz.pk}/",
                       {"questions": changed, "passMark": 100, "timeLimitMinutes": 1, "showAnswers": True})
        self.assertEqual(res.status_code, 200, res.content)

    def test_finished_attempts_never_change_when_the_quiz_is_edited(self):
        attempt = self.start().json()
        before = self.submit(attempt["id"], self.answer_correctly(attempt, wrong={1})).json()  # 1 + 3 = 4/6, passed? 66.67 < 70
        self.edit_everything()
        after = self.api(self.student, "get", f"{LEARN}/attempts/{attempt['id']}/").json()
        self.assertEqual(after["result"], before["result"])
        self.assertEqual(after["review"], before["review"])
        self.assertEqual(after["review"][0]["text"], "2 + 2 = ?")
        self.assertEqual(after["review"][2]["text"], "HTML is a markup language.")  # deleted question still reviewable
        self.assertEqual((after["passMark"], after["timeLimitMinutes"]), (70, 10))
        self.assertIsNone(AttemptAnswer.objects.get(attempt_id=attempt["id"], position=2).question_id)  # SET_NULL
        self.assertEqual(QuizAttempt.objects.get(pk=attempt["id"]).quiz_version, 1)

    def test_an_attempt_in_progress_is_graded_by_the_questions_it_started_with(self):
        attempt = self.start().json()
        answers = self.answer_correctly(attempt)  # correct under the ORIGINAL answer key
        self.edit_everything()
        res = self.submit(attempt["id"], answers)
        self.assertEqual((res.json()["result"]["scorePercent"], res.json()["result"]["passed"]), (100.0, True))
        self.assertEqual(res.json()["timeLimitMinutes"], 10)  # the new 1-minute limit doesn't cut it short
        new = self.start().json()  # a new attempt uses the edited quiz
        self.assertEqual((len(new["questions"]), new["passMark"], new["pointsPossible"]), (2, 100, 12))

    def test_shuffled_order_is_frozen_per_attempt_and_graded_by_position(self):
        Quiz.objects.filter(pk=self.quiz.pk).update(shuffle_questions=True)
        with mock.patch("secrets.SystemRandom.shuffle", side_effect=lambda items: items.reverse()):
            attempt = self.start().json()
        self.assertEqual([q["text"] for q in attempt["questions"]],
                         ["HTML is a markup language.", "Capital of Somalia?", "2 + 2 = ?"])
        res = self.submit(attempt["id"], [{"position": 0, "selected": 0}])  # True -> 3 points
        self.assertEqual(res.json()["result"]["pointsEarned"], 3)


# --- Access, privacy and security -------------------------------------------------------------------------------

class AccessTests(QuizFixture):
    def test_role_and_enrollment_rules(self):
        url = f"{LEARN}/quizzes/{self.quiz.pk}/"
        self.assertEqual(self.api(None, "get", url).status_code, 401)
        self.assertEqual(self.api(self.amina, "get", url).status_code, 403)    # instructors don't take quizzes
        self.assertEqual(self.api(self.other, "get", url).status_code, 403)    # not enrolled (published course)
        self.assertEqual(self.api(self.other, "post", f"{url}attempts/").status_code, 403)
        draft = self.make_course("Hidden Draft Course Here", status="draft")
        hidden = self.make_quiz(course=draft, lesson=Lesson.objects.filter(module__course=draft, type="quiz").first())
        self.assertEqual(self.api(self.other, "get", f"{LEARN}/quizzes/{hidden.pk}/").status_code, 404)
        Quiz.objects.filter(pk=self.quiz.pk).update(is_active=False)
        self.assertEqual(self.api(self.student, "get", url).status_code, 404)
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/quizzes/").json(), [])
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/quizzes/999999/").status_code, 404)

    def test_students_only_see_their_own_attempts(self):
        attempt = self.start().json()
        learning.enroll(self.other, self.course.pk)
        for method, path, data in (("get", f"attempts/{attempt['id']}/", None),
                                   ("patch", f"attempts/{attempt['id']}/", {"answers": [{"position": 0, "selected": 0}]}),
                                   ("post", f"attempts/{attempt['id']}/submit/", {"answers": []})):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.api(self.other, method, f"{LEARN}/{path}", data).status_code, 404)
        self.assertEqual(QuizAttempt.objects.get(pk=attempt["id"]).status, "in_progress")
        listing = self.api(self.other, "get", f"{LEARN}/quizzes/{self.quiz.pk}/").json()
        self.assertEqual((listing["attempts"], listing["openAttemptId"], listing["attemptsUsed"]), ([], None, 0))

    def test_lists_cover_enrolled_courses_only(self):
        other_course = self.make_course("Not Enrolled Course Here")
        self.make_quiz(course=other_course, lesson=Lesson.objects.filter(module__course=other_course, type="quiz").first())
        empty = Quiz.objects.create(course=self.course, title="No questions yet")  # hidden until it has questions
        rows = self.api(self.student, "get", f"{LEARN}/quizzes/").json()
        self.assertEqual([r["id"] for r in rows], [self.quiz.pk])
        self.assertEqual((rows[0]["lessonId"], rows[0]["moduleId"], rows[0]["questionCount"]),
                         (self.quiz_lesson.pk, self.module2.pk, 3))
        self.assertEqual([r["id"] for r in self.api(self.student, "get", f"{LEARN}/courses/{self.course.pk}/quizzes/").json()],
                         [self.quiz.pk])
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/courses/{other_course.pk}/quizzes/").status_code, 403)
        self.assertNotIn(empty.pk, [r["id"] for r in rows])

    def test_suspended_students_lose_access(self):
        attempt = self.start().json()
        client = self.client_for(self.student)
        User.objects.filter(pk=self.student.pk).update(status="suspended", is_active=False)
        self.assertEqual(self.api(None, "post", f"{LEARN}/attempts/{attempt['id']}/submit/", {"answers": []},
                                  client=client).status_code, 401)

    def test_writes_need_csrf(self):
        client = BrowserClient()
        client.force_login(self.student)
        res = client.post(f"{LEARN}/quizzes/{self.quiz.pk}/attempts/", "{}", content_type="application/json")
        self.assertEqual(res.status_code, 403)
        self.assertEqual(QuizAttempt.objects.count(), 0)

    def test_quiz_text_is_returned_as_plain_data(self):
        Question.objects.filter(quiz=self.quiz, order=1).update(text='<img src=x onerror="alert(1)">')
        attempt = self.start().json()
        self.assertEqual(attempt["questions"][0]["text"], '<img src=x onerror="alert(1)">')  # escaped by the page
        self.assertEqual(self.start().headers["Content-Type"], "application/json")

    def test_archived_course_keeps_enrolled_students_and_blocks_new_ones(self):
        workflow.archive(self.course, self.amina)
        self.assertEqual(self.start().status_code, 201)  # enrolled student keeps access to quizzes
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/courses/{self.course.pk}/").status_code, 200)
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/lessons/{self.quiz_lesson.pk}/").status_code, 200)
        res = self.api(self.other, "post", f"{LEARN}/courses/{self.course.pk}/enroll/", {})
        self.assertEqual(res.status_code, 404)  # no new enrollments
        self.assertFalse(Enrollment.objects.filter(student=self.other, course=self.course).exists())
        self.assertEqual(self.api(self.other, "get", f"{LEARN}/quizzes/{self.quiz.pk}/").status_code, 404)


class ConcurrencyAndDatabaseTests(QuizFixture):
    def test_two_starts_at_once_open_one_attempt(self):
        real = services._snapshot

        def racing_snapshot(quiz):  # another request opens an attempt inside the race window
            QuizAttempt.objects.create(quiz=quiz, student=self.student, attempt_number=1, started_at=timezone.now(),
                                       quiz_version=1, questions_snapshot=real(quiz), pass_mark_snapshot=70,
                                       total_questions=3, points_possible=6)
            return real(quiz)

        with mock.patch.object(services, "_snapshot", side_effect=racing_snapshot):
            attempt, created = services.start_attempt(self.student, self.quiz.pk)
        self.assertFalse(created)
        self.assertEqual(QuizAttempt.objects.filter(status="in_progress").count(), 1)
        self.assertEqual(attempt.attempt_number, 1)

    def test_an_attempt_is_graded_exactly_once(self):
        attempt = self.start().json()
        first, done1 = services.finish_attempt(attempt["id"], answers=self.answer_correctly(attempt))
        second, done2 = services.finish_attempt(attempt["id"], answers=[])
        self.assertEqual((done1, done2), (True, False))
        self.assertEqual((first.score_percent, second.score_percent), (Decimal("100.00"), Decimal("100.00")))

    def test_database_constraints(self):
        attempt = QuizAttempt.objects.get(pk=self.start().json()["id"])
        q = self.quiz.questions.first()
        cases = {
            "second open attempt": lambda: QuizAttempt.objects.create(
                quiz=self.quiz, student=self.student, attempt_number=2, started_at=timezone.now(), quiz_version=1,
                questions_snapshot=[], pass_mark_snapshot=70, total_questions=1, points_possible=1),
            "duplicate attempt number": lambda: QuizAttempt.objects.filter(pk=attempt.pk).update(status="submitted") or
                QuizAttempt.objects.create(quiz=self.quiz, student=self.student, attempt_number=1, started_at=timezone.now(),
                                           quiz_version=1, questions_snapshot=[], pass_mark_snapshot=70,
                                           total_questions=1, points_possible=1),
            "finished without a result": lambda: QuizAttempt.objects.filter(pk=attempt.pk).update(
                status="submitted", submitted_at=timezone.now()),
            "score above 100": lambda: QuizAttempt.objects.filter(pk=attempt.pk).update(score_percent=101),
            "second correct choice": lambda: Choice.objects.filter(question=q).update(is_correct=True),
            "fifth choice": lambda: Choice.objects.create(question=q, text="extra", order=4),
            "pass mark 0": lambda: Quiz.objects.filter(pk=self.quiz.pk).update(pass_mark=0),
            "points 0": lambda: Question.objects.filter(pk=q.pk).update(points=0),
            "duplicate answer position": lambda: AttemptAnswer.objects.create(attempt=attempt, position=0),
            "reversed window": lambda: Quiz.objects.filter(pk=self.quiz.pk).update(
                available_from=timezone.now(), available_until=timezone.now() - timedelta(days=1)),
        }
        for name, action in cases.items():
            with self.subTest(name), self.assertRaises(IntegrityError), transaction.atomic():
                action()

    def test_a_quiz_with_attempts_is_protected(self):
        from django.db.models import ProtectedError

        self.start()
        with self.assertRaises(ProtectedError):
            self.quiz.delete()


# --- U56: quiz lessons complete by passing ------------------------------------------------------------------------

class LessonCompletionTests(QuizFixture):
    def test_quiz_lesson_completes_only_by_passing(self):
        url = f"{LEARN}/lessons/{self.quiz_lesson.pk}/complete/"
        res = self.api(self.student, "post", url)
        self.assertEqual(res.status_code, 409)
        self.assertIn("Pass the quiz", res.json()["detail"])
        attempt = self.start().json()
        self.submit(attempt["id"], self.answer_correctly(attempt, wrong={2}))  # 3/6 = 50 % -> not passed
        self.assertFalse(LessonProgress.objects.filter(lesson=self.quiz_lesson, completed=True).exists())
        attempt = self.start().json()
        self.submit(attempt["id"], self.answer_correctly(attempt))
        self.assertTrue(LessonProgress.objects.get(enrollment=self.enrollment, lesson=self.quiz_lesson).completed)
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.progress, 25)
        self.assertEqual(self.api(self.student, "post", url).status_code, 200)  # already complete: idempotent

    def test_other_lessons_still_complete_by_hand(self):
        free_quiz_lesson = Lesson.objects.get(module=self.module1, type="quiz")  # no quiz attached
        video = Lesson.objects.get(module=self.module1, type="video")
        for lesson in (free_quiz_lesson, video):
            self.assertEqual(self.api(self.student, "post", f"{LEARN}/lessons/{lesson.pk}/complete/").status_code, 200)
        Quiz.objects.filter(pk=self.quiz.pk).update(is_active=False)  # an inactive quiz no longer blocks
        self.assertEqual(self.api(self.student, "post", f"{LEARN}/lessons/{self.quiz_lesson.pk}/complete/").status_code, 200)


class DemoSeedTests(TestCase):
    def test_demo_quizzes_and_attempts_are_seeded_idempotently(self):
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "Demo-Str0ng-Passw0rd!"}):
            call_command("seed_demo", stdout=StringIO())
            counts = (Quiz.objects.count(), Question.objects.count(), QuizAttempt.objects.count())
            call_command("seed_demo", stdout=StringIO())
        self.assertEqual(counts, (2, 18, 3))
        self.assertEqual(counts, (Quiz.objects.count(), Question.objects.count(), QuizAttempt.objects.count()))
        attempt = QuizAttempt.objects.get(student__email="student@edunova.so")
        self.assertEqual((attempt.quiz.title, attempt.correct_count, attempt.total_questions, attempt.passed),
                         ("HTML Fundamentals Quiz", 9, 10, True))
        self.assertTrue(all(q.lesson_id for q in Quiz.objects.all()))
