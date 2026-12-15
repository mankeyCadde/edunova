"""Phase 12: certificates (issued exactly once, random codes, verification fields, revoke, snapshots,
anonymisation), course reviews (enrollment required, one per student, rating cache, public names),
achievements (each rule, idempotent), streak across midnight in the platform time zone, XP and the
progress page API."""
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.services_admin import anonymise
from apps.communication.models import Notification
from apps.core.models import AuditLog, PlatformSettings
from apps.courses.models import Course, CourseReview
from apps.courses.workflow import Conflict
from apps.learning import services, services_achievements as ach, services_certificates as certs
from apps.learning.models import Certificate, Enrollment, LessonProgress, StudyActivity, UserAchievement
from apps.quizzes.signals import perfect_score

from .test_learning import LearningFixture

A = AuditLog.Action
CODE = re.compile(r"^EDN-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$")
API = "/api/v1"


class Phase12Fixture(LearningFixture):
    def setUp(self):
        super().setUp()
        cache.clear()

    def api(self, client, method, path, data=None):
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value} if "csrftoken" in client.cookies else {}
        body = json.dumps(data) if data is not None else None
        return getattr(client, method)(f"{API}{path}", body, content_type="application/json", headers=headers)

    def enrolled(self, user=None, course=None):
        return services.enroll(user or self.student, (course or self.free).pk)

    def finish(self, enrollment):
        with self.captureOnCommitCallbacks(execute=True):
            for lesson in sorted(
                    (les for m in enrollment.course.modules.order_by("order") for les in m.lessons.order_by("order")),
                    key=lambda les: (les.module.order, les.order)):
                services.complete_lesson(enrollment, lesson)
        enrollment.refresh_from_db()
        return enrollment


# --- Certificates ------------------------------------------------------------------------------------------------

class CertificateTests(Phase12Fixture):
    def test_issued_exactly_once_on_completion_with_notification_and_audit(self):
        e = self.finish(self.enrolled())
        cert = Certificate.objects.get(enrollment=e)
        self.assertTrue(CODE.match(cert.code), cert.code)
        self.assertEqual((cert.student_name, cert.course_title, cert.instructor_name), ("Abdirahman Ali", self.free.title, "Amina Yusuf"))
        self.assertEqual(cert.hours, Decimal("0.7"))  # 4 lessons × 10:00
        self.assertEqual(certs.issue(e), cert)  # idempotent
        with self.captureOnCommitCallbacks(execute=True):
            services.recompute_course_progress(self.free.pk)
        self.assertEqual(Certificate.objects.filter(enrollment=e).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action=A.CERTIFICATE_ISSUED).count(), 1)
        self.assertTrue(Notification.objects.filter(recipient=self.student, type="certificate").exists())
        self.assertTrue(UserAchievement.objects.filter(user=self.student, code="certified").exists())
        with self.assertRaises(IntegrityError), transaction.atomic():
            Certificate.objects.create(enrollment=e, code="EDN-0000-0000", issued_at=timezone.now(), student_name="x",
                                       course_title="x")

    def test_setting_off_means_no_automatic_certificate_and_manual_issue_works(self):
        s = PlatformSettings.load(); s.auto_issue_certificates = False; s.save()
        e = self.finish(self.enrolled())
        self.assertFalse(Certificate.objects.exists())
        cert = certs.issue(e, by=self.admin)
        self.assertTrue(CODE.match(cert.code))

    def test_not_completed_is_refused(self):
        with self.assertRaises(Conflict):
            certs.issue(self.enrolled())

    def test_codes_are_random_unique_and_well_formed(self):
        codes = [certs.new_code() for _ in range(500)]
        self.assertEqual(len(set(codes)), 500)
        self.assertTrue(all(CODE.match(c) for c in codes))
        self.assertTrue(all(c.startswith("EDN-") and "I" not in c[4:] and "O" not in c[4:] for c in codes))
        with self.assertRaises(IntegrityError), transaction.atomic():  # DB format check
            Certificate.objects.create(enrollment=self.enrolled(), code="EN-2026-0001", issued_at=timezone.now(),
                                       student_name="x", course_title="x")

    def test_public_verification_exposes_only_the_allowed_fields(self):
        cert = Certificate.objects.get(enrollment=self.finish(self.enrolled()))
        anon = self.client_for()
        r = anon.get(f"{API}/certificates/verify/{cert.code}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.json()), {"code", "valid", "studentName", "courseTitle", "hours", "issuedAt", "revoked"})
        self.assertTrue(r.json()["valid"])
        self.assertNotIn(self.student.email, r.content.decode())
        self.assertEqual(r["Cache-Control"], "no-store")
        typed = cert.code.lower().replace("-", " ").replace("0", "o")
        self.assertEqual(anon.get(f"{API}/certificates/verify/{typed}/").status_code, 200)
        unknown = anon.get(f"{API}/certificates/verify/EDN-ZZZZ-ZZZZ/")
        malformed = anon.get(f"{API}/certificates/verify/1/")
        self.assertEqual((unknown.status_code, malformed.status_code), (404, 404))
        self.assertEqual(unknown.json(), malformed.json())
        certs.revoke(cert, self.admin, "Issued by mistake")
        self.assertEqual(anon.get(f"{API}/certificates/verify/{cert.code}/").json()["valid"], False)
        self.assertEqual(AuditLog.objects.filter(action=A.CERTIFICATE_REVOKED).count(), 1)

    def test_snapshots_survive_renames_and_anonymisation_hides_the_name(self):
        cert = Certificate.objects.get(enrollment=self.finish(self.enrolled()))
        Course.objects.filter(pk=self.free.pk).update(title="Renamed Course")
        self.student.first_name = "Changed"; self.student.save()
        cert.refresh_from_db()
        self.assertEqual((cert.course_title, cert.student_name), (self.free.title, "Abdirahman Ali"))
        with transaction.atomic():
            anonymise(self.student)
        r = self.client_for().get(f"{API}/certificates/verify/{cert.code}/")
        self.assertEqual(r.json()["studentName"], "Deleted user")

    def test_own_certificates_only_and_roles(self):
        self.finish(self.enrolled())
        self.finish(self.enrolled(self.other_student))
        r = self.call(self.client_for(self.student), "get", "/certificates/")
        self.assertEqual(r.status_code, 200)
        rows = r.json()
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["verifyUrl"].endswith(f"/verify-certificate.html?code={rows[0]['code']}"))
        self.assertEqual(self.call(self.client_for(self.amina), "get", "/certificates/").status_code, 403)
        self.assertIn(self.call(self.client_for(), "get", "/certificates/").status_code, (401, 403))


# --- Reviews -----------------------------------------------------------------------------------------------------

class ReviewTests(Phase12Fixture):
    def post(self, user, course, data):
        return self.api(self.client_for(user), "post", f"/courses/{course.pk}/reviews/", data)

    def test_enrollment_required_and_one_per_student(self):
        self.assertEqual(self.post(self.student, self.free, {"rating": 5}).status_code, 409)  # not enrolled
        self.assertEqual(self.post(self.amina, self.free, {"rating": 5}).status_code, 403)
        self.assertIn(self.api(self.client_for(), "post", f"/courses/{self.free.pk}/reviews/", {"rating": 5}).status_code, (401, 403))
        self.enrolled()
        r = self.post(self.student, self.free, {"rating": 4, "comment": "  Clear and practical.  "})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["comment"], "Clear and practical.")
        self.assertEqual(self.post(self.student, self.free, {"rating": 5}).status_code, 409)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CourseReview.objects.create(course=self.free, student=self.student, rating=3)
        self.assertEqual(AuditLog.objects.filter(action=A.REVIEW_CREATED).count(), 1)

    def test_validation(self):
        self.enrolled()
        for bad in ({"rating": 0}, {"rating": 6}, {"rating": "x"}, {}, {"rating": 5, "comment": "x" * 2001},
                    {"rating": 5, "studentId": 1}):
            self.assertEqual(self.post(self.student, self.free, bad).status_code, 400, bad)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CourseReview.objects.create(course=self.free, student=self.student, rating=9)

    def test_rating_cache_follows_create_update_delete(self):
        self.enrolled(); self.enrolled(self.other_student)
        self.post(self.student, self.free, {"rating": 5})
        self.post(self.other_student, self.free, {"rating": 2})
        self.free.refresh_from_db()
        self.assertEqual((self.free.rating_avg, self.free.rating_count), (Decimal("3.50"), 2))
        mine = self.api(self.client_for(self.student), "patch", f"/courses/{self.free.pk}/reviews/mine/", {"rating": 3})
        self.assertEqual(mine.status_code, 200)
        self.free.refresh_from_db()
        self.assertEqual(self.free.rating_avg, Decimal("2.50"))
        self.assertEqual(self.api(self.client_for(self.other_student), "delete", f"/courses/{self.free.pk}/reviews/mine/").status_code, 204)
        self.free.refresh_from_db()
        self.assertEqual((self.free.rating_avg, self.free.rating_count), (Decimal("3.00"), 1))
        CourseReview.objects.all().delete()  # e.g. Django admin moderation
        self.free.refresh_from_db()
        self.assertEqual((self.free.rating_avg, self.free.rating_count), (None, 0))

    def test_public_list_summary_and_privacy(self):
        self.enrolled(); self.enrolled(self.other_student)
        self.post(self.student, self.free, {"rating": 5, "comment": "<script>x</script> Great"})
        self.post(self.other_student, self.free, {"rating": 4})
        r = self.client_for().get(f"{API}/courses/{self.free.pk}/reviews/")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual((data["count"], data["average"], data["canReview"], data["mine"]), (2, 4.5, False, None))
        self.assertEqual([d["percent"] for d in data["distribution"]], [50, 50, 0, 0, 0])
        self.assertEqual({row["name"] for row in data["results"]}, {"Abdirahman A.", "Fartun M."})
        self.assertNotIn("@", r.content.decode())
        me = self.client_for(self.student).get(f"{API}/courses/{self.free.pk}/reviews/").json()
        self.assertEqual((me["mine"]["rating"], me["canReview"]), (5, False))
        self.enrolled(course=self.advanced)
        self.assertTrue(self.client_for(self.student).get(f"{API}/courses/{self.advanced.pk}/reviews/").json()["canReview"])
        self.assertEqual(self.client_for().get(f"{API}/courses/{self.draft.pk}/reviews/").status_code, 404)
        self.assertEqual(self.client_for().get(f"{API}/courses/99999/reviews/").status_code, 404)

    def test_public_course_and_instructor_ratings(self):
        self.enrolled(); self.enrolled(course=self.advanced); self.enrolled(self.other_student)
        self.post(self.student, self.free, {"rating": 5})
        self.post(self.other_student, self.free, {"rating": 3})
        self.post(self.student, self.advanced, {"rating": 2})
        course = self.client_for().get(f"{API}/courses/{self.free.pk}/").json()
        self.assertEqual((course["rating"], course["reviews"]), (4.0, 2))
        self.assertEqual(course["instructorInfo"]["rating"], 3.3)  # (5 + 3 + 2) / 3 reviews

    def test_only_the_author_edits(self):
        self.enrolled(); self.enrolled(self.other_student)
        self.post(self.student, self.free, {"rating": 5})
        r = self.api(self.client_for(self.other_student), "patch", f"/courses/{self.free.pk}/reviews/mine/", {"rating": 1})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(CourseReview.objects.get().rating, 5)


# --- Achievements, streak, XP --------------------------------------------------------------------------------------

class AchievementTests(Phase12Fixture):
    def test_rules_and_idempotence(self):
        e = self.finish(self.enrolled())
        codes = set(UserAchievement.objects.filter(user=self.student).values_list("code", flat=True))
        self.assertEqual(codes, {"first_lesson", "fast_learner", "certified"})
        self.assertFalse(ach.award(self.student, "first_lesson"))
        self.assertFalse(ach.award(self.amina, "first_lesson"))  # students only
        with self.assertRaises(IntegrityError), transaction.atomic():
            UserAchievement.objects.create(user=self.student, code="first_lesson", earned_at=timezone.now())
        # slow learner: no fast-learner badge
        e2 = self.enrolled(self.other_student)
        Enrollment.objects.filter(pk=e2.pk).update(enrolled_at=timezone.now() - timedelta(days=30))
        self.finish(Enrollment.objects.get(pk=e2.pk))
        self.assertFalse(UserAchievement.objects.filter(user=self.other_student, code="fast_learner").exists())
        self.assertEqual(e.status, "completed")

    def test_night_owl_uses_platform_time(self):
        e = self.enrolled()
        lessons = list(e.course.modules.order_by("order").first().lessons.all())
        services.complete_lesson(e, lessons[0])
        row = LessonProgress.objects.get(enrollment=e, lesson=lessons[0])
        # 19:30 UTC = 22:30 in Mogadishu (UTC+3): night there, evening in UTC.
        night = datetime(2026, 12, 1, 19, 30, tzinfo=ZoneInfo("UTC"))
        for i in range(10):
            LessonProgress.objects.create(enrollment=self.enrolled(course=self.make_course(f"Night Course {i}")),
                                          lesson=Course.objects.get(title=f"Night Course {i}").modules.first().lessons.first(),
                                          completed=True, completed_at=night)
        ach.on_lesson_completed(e, row.lesson)
        self.assertTrue(UserAchievement.objects.filter(user=self.student, code="night_owl").exists())

    def test_perfect_score_from_the_quizzes_app(self):
        attempt = SimpleNamespace(score_percent=Decimal("100.00"), student=self.student,
                                  quiz=SimpleNamespace(title="HTML Quiz"), submitted_at=timezone.now())
        perfect_score(sender=None, attempt=SimpleNamespace(**{**attempt.__dict__, "score_percent": Decimal("90")}))
        self.assertFalse(UserAchievement.objects.filter(code="perfect_score").exists())
        perfect_score(sender=None, attempt=attempt)
        self.assertEqual(UserAchievement.objects.get(code="perfect_score").detail, "100% on HTML Quiz")

    def test_streak_across_midnight_in_the_platform_time_zone(self):
        tz = ZoneInfo("Africa/Mogadishu")  # the default platform zone, UTC+3
        day = datetime(2026, 12, 10, tzinfo=tz).date()
        for d in (day - timedelta(days=1), day):
            StudyActivity.objects.create(student=self.student, date=d, seconds=600)
        at = lambda y, m, dd, h, mi: datetime(y, m, dd, h, mi, tzinfo=tz)  # noqa: E731
        self.assertEqual(ach.streak(self.student, now=at(2026, 12, 10, 23, 59)), 2)
        # 00:01 local on the 11th is still the 10th in UTC: the streak survives the night (nothing yet today)
        self.assertEqual(ach.streak(self.student, now=at(2026, 12, 11, 0, 1)), 2)
        self.assertEqual(ach.streak(self.student, now=at(2026, 12, 12, 0, 1)), 0)
        # A lesson finished at 22:30 UTC on the 10th is 01:30 on the 11th locally → a third day
        e = self.enrolled()
        lesson = e.course.modules.first().lessons.first()
        LessonProgress.objects.create(enrollment=e, lesson=lesson, completed=True,
                                      completed_at=datetime(2026, 12, 10, 22, 30, tzinfo=ZoneInfo("UTC")))
        self.assertEqual(ach.streak(self.student, now=at(2026, 12, 11, 12, 0)), 3)

    def test_seven_day_streak_award(self):
        today = services.platform_today()
        for i in range(7):
            StudyActivity.objects.create(student=self.student, date=today - timedelta(days=i), seconds=60)
        ach.check_streak(self.student)
        self.assertTrue(UserAchievement.objects.filter(user=self.student, code="streak_7").exists())

    def test_xp_is_derived_from_records(self):
        e = self.enrolled()
        lesson = e.course.modules.order_by("order").first().lessons.order_by("order").first()
        with self.captureOnCommitCallbacks(execute=True):
            services.complete_lesson(e, lesson)
        self.assertEqual(ach.xp(self.student), 10 + 20)  # one lesson + "First steps"


class ProgressApiTests(Phase12Fixture):
    def test_progress_page_payload(self):
        done = self.finish(self.enrolled())
        half = self.enrolled(course=self.advanced)
        lessons = list(self.advanced.modules.order_by("order").first().lessons.order_by("order"))
        with self.captureOnCommitCallbacks(execute=True):
            services.complete_lesson(half, lessons[0])
        StudyActivity.objects.create(student=self.student, date=services.platform_today(), seconds=5400)
        self.finish(self.enrolled(self.other_student))  # someone else's data never leaks in
        r = self.call(self.client_for(self.student), "get", "/progress/")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual((d["coursesCount"], d["overallProgress"], d["lessonsCompleted"], d["certificates"]), (2, 62, 5, 1))
        self.assertEqual(d["nextCertificate"], {"courseId": self.advanced.pk, "title": self.advanced.title, "progress": 25})
        self.assertEqual(len(d["weeklyHours"]), 12)
        self.assertEqual(d["weeklyHours"][-1]["hours"], 1.5)
        self.assertEqual(d["streak"], 1)
        self.assertEqual(len(d["achievements"]), 6)
        self.assertTrue(d["achievements"][0]["earned"])
        codes = {c["courseId"]: c["certificateCode"] for c in d["courses"]}
        self.assertEqual(codes[self.free.pk], Certificate.objects.get(enrollment=done).code)
        self.assertIsNone(codes[self.advanced.pk])
        for key in ("quizzesPassed", "quizzesTaken", "quizAverage", "xp", "lessonsThisWeek"):
            self.assertIn(key, d)
        self.assertEqual(self.call(self.client_for(self.amina), "get", "/progress/").status_code, 403)


# --- Demo data -----------------------------------------------------------------------------------------------------

class DemoSeedTests(TestCase):
    def test_demo_certificates_reviews_and_achievements_are_seeded_idempotently(self):
        import os
        from io import StringIO
        from unittest import mock

        from django.core.management import call_command
        from django.db.models import Avg

        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "Demo-Str0ng-Passw0rd!"}):
            call_command("seed_demo", stdout=StringIO())
            counts = (Certificate.objects.count(), CourseReview.objects.count(), UserAchievement.objects.count())
            call_command("seed_demo", stdout=StringIO())
        self.assertEqual(counts, (Certificate.objects.count(), CourseReview.objects.count(), UserAchievement.objects.count()))
        completed = Enrollment.objects.filter(status=Enrollment.Status.COMPLETED)
        self.assertEqual(Certificate.objects.count(), completed.count())
        self.assertGreaterEqual(completed.count(), 4)
        self.assertTrue(all(CODE.match(c) for c in Certificate.objects.values_list("code", flat=True)))
        self.assertEqual(CourseReview.objects.count(), 15)
        for course in Course.objects.filter(reviews__isnull=False).distinct():
            avg = course.reviews.aggregate(a=Avg("rating"))["a"]
            self.assertEqual((course.rating_count, course.rating_avg), (course.reviews.count(), Decimal(str(round(avg, 2)))))
        self.assertFalse(CourseReview.objects.filter(student__email="student@edunova.so", course_id=8).exists())
        earned = set(UserAchievement.objects.filter(user__email="student@edunova.so").values_list("code", flat=True))
        self.assertTrue({"first_lesson", "certified", "streak_7"} <= earned, earned)
        self.assertFalse(UserAchievement.objects.exclude(user__role="student").exists())
