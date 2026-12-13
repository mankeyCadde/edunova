"""Phase 13 gradebook (§4.10): hand-computed fixtures for every case, overrides (set, clear, never touching
attempts/submissions), the editable API (owners/admins only, validation, all-or-nothing, audit) and a
constant number of queries whatever the class size."""
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User
from apps.assignments.models import Assignment, Submission
from apps.core.models import AuditLog
from apps.gradebook import services as gb
from apps.gradebook.models import GradeOverride
from apps.learning import services as learning
from apps.learning.tests.test_learning import LearningFixture
from apps.quizzes.models import Quiz, QuizAttempt

API = "/api/v1/instructor/gradebook/"


class GradebookFixture(LearningFixture):
    def quiz(self, course, title, module=1, lesson=None, active=True):
        m = course.modules.get(order=module)
        return Quiz.objects.create(course=course, module=m, lesson=m.lessons.get(order=lesson) if lesson else None,
                                   title=title, is_active=active)

    def assignment(self, course, title, module=1, lesson=None):
        m = course.modules.get(order=module)
        return Assignment.objects.create(course=course, module=m, lesson=m.lessons.get(order=lesson) if lesson else None,
                                         title=title)

    def attempt(self, quiz, student, score, n=1, status="submitted", days_ago=0):
        when = timezone.now() - timedelta(days=days_ago)
        if status == "in_progress":
            return QuizAttempt.objects.create(quiz=quiz, student=student, attempt_number=n, started_at=when, quiz_version=1,
                                              questions_snapshot=[], pass_mark_snapshot=70, total_questions=1,
                                              points_possible=1)
        return QuizAttempt.objects.create(quiz=quiz, student=student, attempt_number=n, status=status, started_at=when,
                                          submitted_at=when, quiz_version=1, questions_snapshot=[], pass_mark_snapshot=70,
                                          total_questions=1, points_possible=1, score_percent=Decimal(str(score)),
                                          passed=score >= 70, points_earned=1, correct_count=1)

    def graded(self, assignment, student, final, n=1, days_ago=0, status="graded"):
        when = timezone.now() - timedelta(days=days_ago)
        return Submission.objects.create(assignment=assignment, student=student, attempt_number=n, status=status,
                                         submitted_at=when, score_percent=Decimal(str(final)), late_penalty_percent=0,
                                         final_percent=Decimal(str(final)), graded_at=when)

    def build(self):
        """Course `free`: Q1 (module 1), Q2 (module 2), A1 (module 1, lesson 2), A2 (module 2), inactive quiz."""
        c = self.free
        self.q2 = self.quiz(c, "Quiz two", module=2)
        self.q1 = self.quiz(c, "Quiz one", module=1, lesson=1)
        self.a2 = self.assignment(c, "Assignment two", module=2)
        self.a1 = self.assignment(c, "Assignment one", module=1, lesson=2)
        self.off = self.quiz(c, "Retired quiz", module=1, active=False)
        self.e1 = learning.enroll(self.student, c.pk)
        self.e2 = learning.enroll(self.other_student, c.pk)
        return c


class CalculationTests(GradebookFixture):
    def test_final_grade_rules(self):
        f = gb.final_grade
        self.assertEqual(f([80, 90], [70]), 76)            # both: 0.4·85 + 0.6·70
        self.assertEqual(f([Decimal("72.5")], []), 73)      # quizzes only, half-up (Python round() would give 72)
        self.assertEqual(f([], [88]), 88)                   # assignments only
        self.assertIsNone(f([], []))                        # neither
        self.assertIsNone(f([None], [None]))                # no scores yet
        self.assertEqual(f([65, 66], [Decimal("70.5")]), 69)  # 0.4·65.5 + 0.6·70.5 = 68.5 → 69
        self.assertEqual(f([0], [0]), 0)
        self.assertEqual([gb.letter(g) for g in (90, 89, 80, 79, 70, 69, 60, 59, None)],
                         ["A", "B", "B", "C", "C", "D", "D", "F", ""])

    def test_hand_computed_course(self):
        c = self.build()
        # student: Q1 best of 60/80 = 80, Q2 = 90 (expired attempt counts) → Q = 85; A1 latest grade 70 (50 earlier),
        # A2 nothing → A = 70 → final 76. In-progress attempts and the inactive quiz never count.
        self.attempt(self.q1, self.student, 60, n=1)
        self.attempt(self.q1, self.student, 80, n=2)
        self.attempt(self.q1, self.student, 0, n=3, status="in_progress")
        self.attempt(self.q2, self.student, 90, status="expired")
        self.attempt(self.off, self.student, 0)
        self.graded(self.a1, self.student, 50, n=1, days_ago=3)
        self.graded(self.a1, self.student, 70, n=2, days_ago=1)
        # other student: quizzes only (72.5) → 73
        self.attempt(self.q1, self.other_student, 72.5)
        data = gb.course_gradebook(c)
        self.assertEqual([(i["type"], i["title"]) for i in data["items"]],
                         [("quiz", "Quiz one"), ("assignment", "Assignment one"), ("quiz", "Quiz two"),
                          ("assignment", "Assignment two")])  # module order, then lesson order
        rows = {r["enrollment_id"]: r for r in data["rows"]}
        me = rows[self.e1.pk]
        self.assertEqual([cell["effective"] for cell in me["cells"]], [80.0, 70.0, 90.0, None])
        self.assertEqual((me["final"], me["letter"]), (76, "C"))
        self.assertEqual((rows[self.e2.pk]["final"], rows[self.e2.pk]["letter"]), (73, "C"))

    def test_assignments_only_none_and_resubmission(self):
        c = self.build()
        self.graded(self.a2, self.student, 88, status="resubmission_requested")  # graded once, revision asked: still counts
        rows = gb.compute([self.e1, self.e2])
        self.assertEqual((rows[self.e1.pk].final, rows[self.e2.pk].final), (88, None))
        self.assertEqual(gb.finals([self.e1]), {self.e1.pk: 88})
        self.assertIsNotNone(c)

    def test_overrides_set_and_clear_without_touching_records(self):
        c = self.build()
        self.attempt(self.q1, self.student, 80)
        self.attempt(self.q2, self.student, 90)
        sub = self.graded(self.a1, self.student, 70)
        counts = gb.save_overrides(c, [{"enrollment_id": self.e1.pk, "type": "quiz", "id": self.q2.pk, "score": 50},
                                       {"enrollment_id": self.e1.pk, "type": "assignment", "id": self.a2.pk, "score": 100}],
                                   self.amina, reason="Regraded by hand")
        self.assertEqual(counts, {"set": 2, "cleared": 0})
        # Q = (80 + 50) / 2 = 65; A = (70 + 100) / 2 = 85 → 0.4·65 + 0.6·85 = 77
        self.assertEqual(gb.finals([self.e1])[self.e1.pk], 77)
        self.assertEqual(QuizAttempt.objects.get(quiz=self.q2).score_percent, Decimal("90.00"))  # never modified
        sub.refresh_from_db()
        self.assertEqual(sub.final_percent, Decimal("70.00"))
        cell = gb.compute([self.e1])[self.e1.pk].cells[("quiz", self.q2.pk)]
        self.assertEqual((cell.computed, cell.override, cell.effective, cell.reason), (Decimal("90.00"), Decimal("50.00"),
                                                                                       Decimal("50.00"), "Regraded by hand"))
        counts = gb.save_overrides(c, [{"enrollment_id": self.e1.pk, "type": "quiz", "id": self.q2.pk, "score": None}],
                                   self.amina)
        self.assertEqual(counts, {"set": 0, "cleared": 1})
        self.assertEqual(gb.finals([self.e1])[self.e1.pk], 0.4 * 85 + 0.6 * 85)  # Q back to 85; A still 85 → 85
        self.assertEqual(AuditLog.objects.filter(action=AuditLog.Action.GRADE_OVERRIDE_SET).count(), 2)
        self.assertEqual(AuditLog.objects.filter(action=AuditLog.Action.GRADE_OVERRIDE_CLEARED).count(), 1)
        # clearing a cell without an override and re-sending the same score are no-ops (no audit noise)
        same = gb.save_overrides(c, [{"enrollment_id": self.e1.pk, "type": "quiz", "id": self.q1.pk, "score": None},
                                     {"enrollment_id": self.e1.pk, "type": "assignment", "id": self.a2.pk, "score": 100}],
                                 self.amina)
        self.assertEqual(same, {"set": 0, "cleared": 0})

    def test_database_rules(self):
        self.build()
        for bad in ({"quiz": self.q1, "assignment": self.a1}, {}, {"quiz": self.q1, "score": 101}):
            with self.subTest(bad=list(bad)), self.assertRaises(IntegrityError), transaction.atomic():
                GradeOverride.objects.create(enrollment=self.e1, **{"score": 50, **bad})
        GradeOverride.objects.create(enrollment=self.e1, quiz=self.q1, score=50)
        with self.assertRaises(IntegrityError), transaction.atomic():
            GradeOverride.objects.create(enrollment=self.e1, quiz=self.q1, score=60)


class GradebookApiTests(GradebookFixture):
    def put(self, client, course, body):
        return self.api(client, "put", f"{API}?course={course.pk}", body)

    def api(self, client, method, path, data=None):
        import json
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value} if "csrftoken" in client.cookies else {}
        return getattr(client, method)(path, json.dumps(data) if data is not None else None,
                                       content_type="application/json", headers=headers)

    def test_access(self):
        c = self.build()
        self.assertEqual(self.client_for(self.amina).get(f"{API}?course={c.pk}").status_code, 200)
        self.assertEqual(self.client_for(self.admin).get(f"{API}?course={c.pk}").status_code, 200)
        self.assertEqual(self.client_for(self.farah).get(f"{API}?course={c.pk}").status_code, 404)  # not hers
        self.assertEqual(self.client_for(self.student).get(f"{API}?course={c.pk}").status_code, 403)
        self.assertEqual(self.client_for().get(f"{API}?course={c.pk}").status_code, 401)
        for bad in ("", "abc", "99999", "1 OR 1=1"):
            self.assertEqual(self.client_for(self.amina).get(f"{API}?course={bad}").status_code, 404, bad)
        self.assertEqual(self.put(self.client_for(self.farah), c, {"cells": [
            {"enrollmentId": self.e1.pk, "type": "quiz", "id": self.q1.pk, "score": 1}]}).status_code, 404)
        self.assertFalse(GradeOverride.objects.exists())

    def test_save_and_validation(self):
        c = self.build()
        self.attempt(self.q1, self.student, 80)
        client = self.client_for(self.amina)
        r = self.put(client, c, {"cells": [{"enrollmentId": self.e1.pk, "type": "quiz", "id": self.q1.pk, "score": 95.5}],
                                 "reason": "Bonus question"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["set"], 1)
        row = next(x for x in r.json()["rows"] if x["enrollmentId"] == self.e1.pk)
        self.assertEqual((row["cells"][0]["computed"], row["cells"][0]["override"], row["final"]), (80.0, 95.5, 96))
        bad_bodies = [
            {"cells": [{"enrollmentId": self.e1.pk, "type": "quiz", "id": self.q1.pk, "score": 101}]},
            {"cells": [{"enrollmentId": self.e1.pk, "type": "quiz", "id": self.q1.pk, "score": -1}]},
            {"cells": [{"enrollmentId": self.e1.pk, "type": "quiz", "id": self.q1.pk, "score": 1.234}]},
            {"cells": [{"enrollmentId": self.e1.pk, "type": "lesson", "id": self.q1.pk, "score": 1}]},
            {"cells": [{"enrollmentId": self.e1.pk, "type": "quiz", "id": self.q1.pk, "score": 1, "extra": 1}]},
            {"cells": []}, {}, {"cells": "x"},
        ]
        for body in bad_bodies:
            self.assertEqual(self.put(client, c, body).status_code, 400, body)
        other = self.make_course("Another Course Of Amina", price=0)
        foreign_quiz = self.quiz(other, "Foreign quiz")
        foreign_enrollment = learning.enroll(self.student, other.pk)
        for cell in ({"enrollmentId": foreign_enrollment.pk, "type": "quiz", "id": self.q1.pk, "score": 1},
                     {"enrollmentId": self.e1.pk, "type": "quiz", "id": foreign_quiz.pk, "score": 1},
                     {"enrollmentId": self.e1.pk, "type": "quiz", "id": self.off.pk, "score": 1}):  # inactive: not an item
            # all-or-nothing: the valid first cell is not saved either
            body = {"cells": [{"enrollmentId": self.e2.pk, "type": "quiz", "id": self.q1.pk, "score": 50}, cell]}
            self.assertEqual(self.put(client, c, body).status_code, 409, cell)
        self.assertFalse(GradeOverride.objects.filter(enrollment=self.e2).exists())
        r = self.put(client, c, {"cells": [{"enrollmentId": self.e1.pk, "type": "quiz", "id": self.q1.pk, "score": None}]})
        self.assertEqual((r.status_code, r.json()["cleared"]), (200, 1))
        self.assertFalse(GradeOverride.objects.exists())

    def test_constant_queries(self):
        c = self.build()
        client = self.client_for(self.amina)

        def count():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(client.get(f"{API}?course={c.pk}").status_code, 200)
            return len(ctx.captured_queries)

        small = count()
        for i in range(6):
            u = User.objects.create_user(f"learner{i}@mail.so", "x", first_name=f"Learner{i}", last_name="Test")
            learning.enroll(u, c.pk)
            self.attempt(self.q1, u, 60 + i)
            self.graded(self.a1, u, 70 + i)
        self.assertEqual(count(), small)


class DemoSeedTests(LearningFixture.__mro__[1]):  # plain TestCase: the seeder builds its own data
    def test_demo_override_is_seeded_once(self):
        import os
        from io import StringIO
        from unittest import mock

        from django.core.management import call_command

        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "Demo-Str0ng-Passw0rd!"}):
            call_command("seed_demo", stdout=StringIO())
            call_command("seed_demo", stdout=StringIO())
        override = GradeOverride.objects.get()
        self.assertEqual((override.score, override.enrollment.student.email, override.assignment.title),
                         (Decimal("85.00"), "fartun.m@mail.so", "CSS Grid Photo Gallery"))
        self.assertEqual(AuditLog.objects.filter(action=AuditLog.Action.GRADE_OVERRIDE_SET).count(), 1)
