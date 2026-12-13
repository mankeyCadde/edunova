"""Phase 8: the quiz page, the learning page and the course builder against the quiz API.

* Contract: every field js/quiz.js, js/pages/learning.js and the builder's step 3 read exists in the
  API responses (a backend rename that would break a page fails here).
* Source guards: the quiz page no longer contains the prototype's questions, reads nothing from
  localStorage, escapes server text, and only the review code reads the answer key.
(Behaviour in a real browser is covered by tools/browser/quiz_e2e.mjs.)
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from .test_quizzes import LEARN, MANAGE, QuizFixture

FRONTEND = Path(settings.FRONTEND_DIR)

LIST_FIELDS = {"id", "title", "course", "moduleNumber", "moduleId", "lessonId", "questionCount", "bestScore", "passed",
               "openAttemptId", "attemptsUsed", "attemptsLeft", "availability"}
DETAIL_FIELDS = {"id", "title", "description", "course", "lessonId", "moduleNumber", "questionCount", "timeLimitMinutes",
                 "passMark", "attemptsLeft", "attemptsUsed", "attempts", "openAttemptId", "canStart", "availability",
                 "availableFrom", "bestScore", "passed"}
RUNNING_FIELDS = {"id", "status", "answers", "serverNow", "deadlineAt", "quizTitle", "questions"}
FINISHED_FIELDS = {"id", "status", "result", "totalQuestions", "passMark", "reviewAvailable", "review", "courseId", "lessonId"}
RESULT_FIELDS = {"scorePercent", "passed", "correctCount", "incorrectCount", "pointsEarned", "pointsPossible", "expired",
                 "timeTakenSeconds", "canRetake", "attemptsLeft"}
REVIEW_FIELDS = {"position", "text", "choices", "correctIndex", "selected", "isCorrect", "explanation"}
MANAGE_FIELDS = {"id", "lessonId", "moduleId", "title", "timeLimitMinutes", "passMark", "shuffleQuestions", "showAnswers",
                 "questions"}


class QuizApiContractTests(QuizFixture):
    def test_student_screens(self):
        row = self.api(self.student, "get", f"{LEARN}/quizzes/").json()[0]
        self.assertLessEqual(LIST_FIELDS, set(row))
        self.assertIn("title", row["course"])
        detail = self.api(self.student, "get", f"{LEARN}/quizzes/{self.quiz.pk}/").json()
        self.assertLessEqual(DETAIL_FIELDS, set(detail))
        running = self.start().json()
        self.assertLessEqual(RUNNING_FIELDS, set(running))
        self.assertLessEqual({"text", "choices"}, set(running["questions"][0]))
        self.assertLessEqual({"selected", "flagged"}, set(running["answers"][0]))
        finished = self.submit(running["id"], self.answer_correctly(running)).json()
        self.assertLessEqual(FINISHED_FIELDS, set(finished))
        self.assertLessEqual(RESULT_FIELDS, set(finished["result"]))
        self.assertLessEqual(REVIEW_FIELDS, set(finished["review"][0]))
        attempts = self.api(self.student, "get", f"{LEARN}/quizzes/{self.quiz.pk}/").json()["attempts"]
        self.assertLessEqual({"id", "status"}, set(attempts[0]))

    def test_builder_and_learning_page(self):
        rows = self.api(self.amina, "get", f"{MANAGE}/courses/{self.course.pk}/quizzes/").json()
        self.assertLessEqual({"id", "moduleId", "lessonId", "questionCount"}, set(rows[0]))
        detail = self.api(self.amina, "get", f"{MANAGE}/quizzes/{self.quiz.pk}/").json()
        self.assertLessEqual(MANAGE_FIELDS, set(detail))
        self.assertLessEqual({"id", "text", "type", "explanation", "points", "choices"}, set(detail["questions"][0]))
        self.assertLessEqual({"text", "isCorrect"}, set(detail["questions"][0]["choices"][0]))
        course_rows = self.api(self.student, "get", f"{LEARN}/courses/{self.course.pk}/quizzes/").json()
        self.assertLessEqual({"id", "lessonId", "moduleId", "passed"}, set(course_rows[0]))


class QuizPagesSourceGuards(SimpleTestCase):
    def read(self, rel):
        return (FRONTEND / rel).read_text(encoding="utf-8")

    def test_quiz_page_has_no_prototype_questions_and_uses_the_api(self):
        source = self.read("js/quiz.js")
        # the prototype's hard-coded questions and answer key are gone
        self.assertIsNone(re.search(r"const QUIZ\b|turns an element into a flex container|repeat\(3, 1fr\)|answer: \d|"
                                    r"LMS\.data\.|localStorage", source))
        for call in ("getMyQuizzes", "getQuiz", "startQuizAttempt", "saveQuizAnswers", "submitQuizAttempt", "getQuizAttempt"):
            self.assertIn(call, source)

    def test_quiz_page_escapes_server_text_and_reads_the_key_only_in_the_review(self):
        source = self.read("js/quiz.js")
        self.assertIn("const rich = (s) => LMS.esc(s)", source)
        for field in ("item.text", "o)", "item.explanation", "q.title", "q.course.title", "quiz.description"):
            self.assertNotRegex(source, r"\$\{" + re.escape(field) + r"\}")  # never interpolated raw
        review = source[source.index("if (a.reviewAvailable) {"):source.index("if (justSubmitted)")]
        self.assertEqual(source.count("correctIndex"), review.count("correctIndex"))
        self.assertEqual(source.count(".explanation"), review.count(".explanation"))

    def test_quiz_page_keeps_its_markup(self):
        html = self.read("student/quiz.html")
        for element_id in ("quizIntro", "quizRun", "quizResult", "bcCourse", "bcQuiz", "quizSubtitle", "infoPass",
                           "infoAttempts", "timerRule", "runTitle", "continueCourse", "reviewTitle"):
            self.assertIn(f'id="{element_id}"', html)
        self.assertNotIn("<style", html)

    def test_learning_page_and_builder_use_the_quiz_api(self):
        self.assertIn("getCourseQuizzes", self.read("js/pages/learning.js"))
        builder = self.read("js/pages/course-builder.js")
        self.assertIn("/quizzes/", builder)
        self.assertIn("delete copy.id", builder)  # a duplicated question is a new question
