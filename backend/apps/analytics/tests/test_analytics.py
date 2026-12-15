"""Phase 13 analytics: dashboard numbers match hand-built fixtures; instructors only ever see their own courses;
CSV is UTF-8 with a BOM and safe against formula injection; no money figures at all (every course is free, U137);
constant query counts (no N+1)."""
import csv
import io
from datetime import timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User, UserPreferences
from apps.analytics.services import common
from apps.assignments.models import Assignment, Submission
from apps.core.models import AuditLog
from apps.courses.models import CourseReview
from apps.gradebook.tests.test_gradebook import GradebookFixture
from apps.learning import services as learning
from apps.learning.models import Enrollment, LessonProgress, StudyActivity
from apps.quizzes.models import Quiz

API = "/api/v1"


class AnalyticsFixture(GradebookFixture):
    def get(self, user, path):
        return self.client_for(user).get(f"{API}{path}")

    def complete(self, enrollment):
        with self.captureOnCommitCallbacks(execute=True):
            for m in enrollment.course.modules.order_by("order"):
                for lesson in m.lessons.order_by("order"):
                    learning.complete_lesson(enrollment, lesson)
        enrollment.refresh_from_db()
        return enrollment

    def queries(self, user, path):
        client = self.client_for(user)
        with CaptureQueriesContext(connection) as ctx:
            response = client.get(f"{API}{path}")
        self.assertEqual(response.status_code, 200, response.content[:300])
        return len(ctx.captured_queries)

    def more_learners(self, course, n=5):
        for i in range(n):
            u = User.objects.create_user(f"extra{course.pk}-{i}@mail.so", "x", first_name=f"Extra{i}", last_name="Learner")
            e = learning.enroll(u, course.pk)
            LessonProgress.objects.create(enrollment=e, lesson=course.modules.first().lessons.first(), position_seconds=30)
            self.attempt(self.q1, u, 50 + i * 10) if course == self.free else None


class StudentDashboardTests(AnalyticsFixture):
    def test_numbers_match_the_fixture(self):
        self.build()
        UserPreferences.objects.update_or_create(user=self.student, defaults={"weekly_goal_hours": 5})
        learning.enroll(self.student, self.advanced.pk)
        self.complete(self.e1)  # free course completed → certificate
        day = common.today()
        monday = day - timedelta(days=day.weekday())
        StudyActivity.objects.update_or_create(student=self.student, date=monday, defaults={"seconds": 3600})
        StudyActivity.objects.update_or_create(student=self.student, date=monday - timedelta(days=7), defaults={"seconds": 7200})
        StudyActivity.objects.update_or_create(student=self.student, date=day, defaults={"seconds": 1800})
        self.attempt(self.q1, self.student, 80)
        due = timezone.now() + timedelta(days=3)
        homework = Assignment.objects.create(course=self.advanced, title="Homework due soon", due_at=due)
        Assignment.objects.create(course=self.advanced, title="No deadline")
        closing = Quiz.objects.create(course=self.advanced, title="Closing quiz", available_until=timezone.now() + timedelta(days=1))

        d = self.get(self.student, "/learn/dashboard/").json()
        self.assertEqual((d["enrolled"], d["completed"], d["completionRate"], d["certificates"]), (2, 1, 50, 1))
        self.assertEqual(d["enrolledThisMonth"], 2)
        this_week = [0.0] * 7
        this_week[0] += 1.0
        this_week[day.weekday()] += 0.5
        self.assertEqual(d["activity"]["thisWeek"], this_week)
        self.assertEqual(d["activity"]["lastWeek"], [2.0, 0, 0, 0, 0, 0, 0])
        self.assertEqual((d["weekHours"], d["weeklyGoalHours"]), (1.5, 5))
        self.assertEqual(d["goalPercent"], 30)
        self.assertEqual(d["totalHours"], 3.5)
        self.assertEqual((d["streak"] >= 1, d["studiedToday"]), (True, True))
        self.assertEqual(d["quizAverage"], 80)
        self.assertEqual([(x["type"], x["id"]) for x in d["deadlines"]], [("quiz", closing.pk), ("assignment", homework.pk)])
        self.assertEqual(d["resumeCourseId"], self.advanced.pk if Enrollment.objects.get(student=self.student, course=self.advanced).status == "in-progress" else None)
        self.assertGreater(d["xp"], 0)
        self.assertEqual(self.get(self.student, "/learn/streak/").json(), {"streak": d["streak"], "studiedToday": True})

    def test_recommended_and_access(self):
        self.build()
        extra = self.make_course("Another Published Course")
        ids = [c["id"] for c in self.get(self.student, "/learn/recommended/").json()]
        self.assertIn(extra.pk, ids)
        self.assertNotIn(self.free.pk, ids)  # enrolled
        self.assertNotIn(self.draft.pk, ids)  # not published
        for path in ("/learn/dashboard/", "/learn/streak/", "/learn/recommended/"):
            self.assertEqual(self.get(self.amina, path).status_code, 403)
            self.assertEqual(self.get(None, path).status_code, 401)

    def test_constant_queries(self):
        self.build()
        self.attempt(self.q1, self.student, 80)
        small = self.queries(self.student, "/learn/dashboard/")
        for i in range(4):
            c = self.make_course(f"Extra Course Number {i}")
            e = learning.enroll(self.student, c.pk)
            Assignment.objects.create(course=c, title=f"Work {i}", due_at=timezone.now() + timedelta(days=i + 1))
            LessonProgress.objects.create(enrollment=e, lesson=c.modules.first().lessons.first(), position_seconds=5)
        self.assertEqual(self.queries(self.student, "/learn/dashboard/"), small)


class InstructorTests(AnalyticsFixture):
    def setUp(self):
        super().setUp()
        self.build()
        self.attempt(self.q1, self.student, 80)
        self.graded(self.a1, self.student, 70)          # student final: 0.4·80 + 0.6·70 = 74
        self.attempt(self.q1, self.other_student, 40)   # other: 40 → at risk (grade < 60)
        self.advanced_enrollment = learning.enroll(self.student, self.advanced.pk)  # free, like every course (U137)
        self.complete(self.advanced_enrollment)
        CourseReview.objects.create(course=self.free, student=self.student, rating=5)
        CourseReview.objects.create(course=self.free, student=self.other_student, rating=4)
        self.farah_course = self.make_course("Farah Private Course", instructor=self.farah)
        self.farah_enrollment = learning.enroll(self.other_student, self.farah_course.pk)
        Enrollment.objects.filter(pk=self.e2.pk).update(last_accessed_at=timezone.now() - timedelta(days=10))
        Submission.objects.create(assignment=self.a2, student=self.other_student, attempt_number=1, status="submitted",
                                  submitted_at=timezone.now() - timedelta(days=2))

    def test_dashboard_numbers(self):
        d = self.get(self.amina, "/instructor/dashboard/").json()
        self.assertEqual(d["courses"]["total"], 3)  # free, paid, draft (Farah's course is not hers)
        self.assertEqual(d["courses"]["byStatus"], {"published": 2, "draft": 1})
        self.assertEqual((d["students"], d["enrollments"]), (2, 3))
        self.assertEqual(d["completionRate"], 33)  # 1 of 3 enrollments
        self.assertEqual((d["rating"], d["reviews"]), (4.5, 2))
        self.assertEqual(d["attention"]["toGrade"], 1)
        self.assertEqual(d["attention"]["inactiveStudents"], 1)  # e2: 10 days without activity
        self.assertEqual(d["enrollmentsPerMonth"][-1]["count"], 3)
        dist = {b["label"]: b["count"] for b in d["progressDistribution"]}
        self.assertEqual((dist["Completed"], dist["Not started"]), (1, 2))
        types = {a["type"] for a in d["activity"]}
        self.assertTrue({"enrolled", "completed", "submitted", "reviewed"} <= types, types)
        self.assertNotIn("Farah Private Course", str(d))

    def test_students_list_grades_and_isolation(self):
        r = self.get(self.amina, "/instructor/students/").json()
        rows = {row["enrollmentId"]: row for row in r["results"]}
        self.assertEqual(set(rows), {self.e1.pk, self.e2.pk, self.advanced_enrollment.pk})
        self.assertEqual((rows[self.e1.pk]["grade"], rows[self.e1.pk]["letter"]), (74, "C"))
        self.assertEqual((rows[self.e2.pk]["grade"], rows[self.e2.pk]["atRisk"]), (40, True))
        self.assertIsNone(rows[self.advanced_enrollment.pk]["grade"])
        self.assertEqual(r["summary"], {"enrolled": 3, "students": 2, "activeThisWeek": 1, "averageGrade": 57, "atRisk": 1})
        one = self.get(self.amina, f"/instructor/students/?course={self.advanced.pk}").json()
        self.assertEqual([x["enrollmentId"] for x in one["results"]], [self.advanced_enrollment.pk])
        # Farah's students and courses are invisible to Amina (404, never a leak)
        self.assertEqual(self.get(self.amina, f"/instructor/students/?course={self.farah_course.pk}").status_code, 404)
        self.assertEqual(self.get(self.amina, f"/instructor/students/{self.farah_enrollment.pk}/").status_code, 404)
        self.assertEqual(self.get(self.amina, f"/instructor/analytics/?course={self.farah_course.pk}").status_code, 404)
        self.assertEqual(self.get(self.amina, f"/instructor/students/export.csv?course={self.farah_course.pk}").status_code, 404)
        farah = self.get(self.farah, "/instructor/students/").json()
        self.assertEqual([x["enrollmentId"] for x in farah["results"]], [self.farah_enrollment.pk])
        detail = self.get(self.amina, f"/instructor/students/{self.e1.pk}/").json()
        self.assertEqual((detail["grade"], [i["score"] for i in detail["items"]]), (74, [80.0, 70.0, None, None]))
        for user, status in ((self.student, 403), (None, 401), (self.admin, 403)):
            for path in ("/instructor/dashboard/", "/instructor/students/", "/instructor/analytics/",
                         "/instructor/students/export.csv"):
                self.assertEqual(self.get(user, path).status_code, status, (path, user))

    def test_analytics_numbers_and_scope(self):
        a = self.get(self.amina, "/instructor/analytics/?months=6").json()
        self.assertFalse({k for k in a if "revenue" in k.lower() or "sales" in k.lower()})  # U137: no money
        self.assertEqual(a["certificatesIssued"], 1)  # the completed course's certificate
        self.assertEqual((a["newEnrollments"], len(a["enrollmentsPerMonth"])), (3, 6))
        self.assertEqual(a["completionRate"], 33)
        self.assertEqual({b["label"]: b["count"] for b in a["scoreDistribution"]}["80–89"], 1)
        self.assertEqual(sum(b["count"] for b in a["scoreDistribution"]), 2)
        scoped = self.get(self.amina, f"/instructor/analytics/?course={self.advanced.pk}").json()
        self.assertEqual((scoped["newEnrollments"], scoped["completionRate"], scoped["certificatesIssued"]), (1, 100, 1))
        self.assertEqual(scoped["avgWatchMinutes"], 40)  # 4 completed lessons × 10:00 for the one learner
        top = scoped["topLessons"]
        self.assertEqual((len(top), top[0]["completion"]), (4, 100))
        for bad in ("months=5", "months=x", "months=-3"):
            self.assertEqual(self.get(self.amina, f"/instructor/analytics/?{bad}").status_code, 400, bad)

    def test_students_csv(self):
        tricky = User.objects.create_user("tricky@mail.so", "x", first_name="=HYPERLINK(\"http://x\")", last_name="Cabdi Ñ")
        learning.enroll(tricky, self.free.pk)
        r = self.get(self.amina, "/instructor/students/export.csv")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn('filename="students.csv"', r["Content-Disposition"])
        body = r.content
        self.assertTrue(body.startswith(b"\xef\xbb\xbf"))
        text = body.decode("utf-8")
        rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
        self.assertEqual(rows[0][:3], ["Name", "Email", "Course"])
        self.assertEqual(len(rows), 1 + 4)
        names = [row[0] for row in rows[1:]]
        self.assertIn("'=HYPERLINK(\"http://x\") Cabdi Ñ", names)
        self.assertNotIn("Farah Private Course", text)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.REPORT_EXPORTED, actor_id=self.amina.pk).exists())

    def test_constant_queries(self):
        paths = ["/instructor/students/", "/instructor/dashboard/", "/instructor/analytics/", "/instructor/students/export.csv"]
        before = {p: self.queries(self.amina, p) for p in paths}
        self.more_learners(self.free)
        self.more_learners(self.advanced)
        CourseReview.objects.create(course=self.advanced, student=self.student, rating=3)
        self.assertEqual({p: self.queries(self.amina, p) for p in paths}, before)


class AdminTests(AnalyticsFixture):
    def test_dau_health_reports_and_csv(self):
        self.build()
        self.complete(learning.enroll(self.student, self.advanced.pk))  # one completion (+ its certificate)
        StudyActivity.objects.create(student=self.student, date=common.today(), seconds=600)
        AuditLog.objects.create(action=AuditLog.Action.LOGIN_SUCCEEDED, actor_id=self.other_student.pk)
        AuditLog.objects.create(action=AuditLog.Action.LOGIN_SUCCEEDED, actor_id=self.student.pk)  # same user, once
        AuditLog.objects.create(action=AuditLog.Action.LOGIN_FAILED, actor_id=self.amina.pk, outcome="failure")
        dau = self.get(self.admin, "/admin/dashboard/").json()["dailyActiveUsers"]
        self.assertEqual((len(dau), dau[-1]["users"]), (30, 2))

        h = self.get(self.admin, "/admin/health/")
        self.assertEqual(h["Cache-Control"], "no-store")
        checks = {c["key"]: c for c in h.json()["checks"]}
        self.assertEqual(set(checks), {"api", "database", "video", "email"})
        self.assertEqual(checks["database"]["status"], "operational")
        self.assertEqual(checks["email"]["status"], "not_configured")  # test settings: locmem backend
        self.assertNotIn("PASSWORD", str(h.json()).upper())

        rep = self.get(self.admin, "/admin/reports/?months=3").json()
        self.assertEqual(len(rep["perMonth"]), 3)
        self.assertEqual(rep["totals"]["enrollments"], 3)
        self.assertEqual(rep["totals"]["completions"], 1)  # U137: completions replace revenue
        self.assertFalse({k for k in rep["totals"] if "revenue" in k.lower() or "sales" in k.lower()})
        self.assertEqual(rep["categories"][0], {"id": "web", "name": "Web Development", "enrollments": 3, "percent": 100})
        self.assertEqual({c["title"]: c["completed"] for c in rep["topCourses"]}[self.advanced.title], 1)
        self.assertFalse({k for c in rep["topCourses"] for k in c if k in ("price", "revenue", "simulatedSales")})

        r = self.get(self.admin, "/admin/reports/export.csv?months=3")
        self.assertTrue(r.content.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(io.StringIO(r.content.decode("utf-8").lstrip("﻿"))))
        self.assertEqual(rows[0], ["Month", "New users", "Enrollments", "Certificates issued", "Course completions"])
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[-1][2:5], ["3", "1", "1"])
        self.assertEqual(self.get(self.admin, "/admin/reports/?months=24").status_code, 400)
        for user, status in ((self.amina, 403), (self.student, 403), (None, 401)):
            for path in ("/admin/dashboard/", "/admin/health/", "/admin/reports/", "/admin/reports/export.csv"):
                self.assertEqual(self.get(user, path).status_code, status, (path, user))

    def test_constant_queries(self):
        self.build()
        before = [self.queries(self.admin, p) for p in ("/admin/dashboard/", "/admin/reports/")]
        self.more_learners(self.free)
        self.more_learners(self.advanced)
        for i in range(3):
            StudyActivity.objects.create(student=self.student, date=common.today() - timedelta(days=i), seconds=60)
        self.assertEqual([self.queries(self.admin, p) for p in ("/admin/dashboard/", "/admin/reports/")], before)
