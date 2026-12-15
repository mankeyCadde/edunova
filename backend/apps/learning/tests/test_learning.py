"""Phase 7: enrollment, lesson access, progress, privacy between students, bookmarks, notes,
material downloads, approved video providers and the database rules behind them."""
import json
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.tests.test_auth_api import BrowserClient
from apps.core.models import AuditLog
from apps.courses import workflow
from apps.courses.models import Category, Course, Lesson, LessonResource, Module
from apps.courses.video import embed_url, parse_video_url
from apps.learning import services
from apps.learning.models import (CourseBookmark, Enrollment, LessonBookmark, LessonNote, LessonProgress,
                                  StudyActivity)

User = get_user_model()
L = "/api/v1/learn"
YT = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


class LearningFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.amina = User.objects.create_user("amina@edunova.so", "x", first_name="Amina", last_name="Yusuf", role="instructor")
        cls.farah = User.objects.create_user("farah@edunova.so", "x", first_name="Mohamed", last_name="Farah", role="instructor")
        cls.admin = User.objects.create_user("khadar@edunova.so", "x", role="admin")
        cls.student = User.objects.create_user("student@edunova.so", "x", first_name="Abdirahman", last_name="Ali")
        cls.other_student = User.objects.create_user("fartun@mail.so", "x", first_name="Fartun", last_name="Mohamud")
        cls.web = Category.objects.create(slug="web", name="Web Development", icon="bi-code-slash", color="c-blue")

    def setUp(self):
        cache.clear()
        self.free = self.make_course("Free Web Basics Course")
        self.advanced = self.make_course("Advanced Web Course")
        self.draft = self.make_course("Unreleased Draft Course", status="draft")
        self.lessons = list(Lesson.objects.filter(module__course=self.free).order_by("module__order", "order"))
        self.preview = self.lessons[0]          # is_preview=True
        self.locked = self.lessons[2]           # module 2, not a preview
        self.locked.video_url = YT
        self.locked.body = "SECRET-LESSON-BODY"
        self.locked.save()
        self.file_res = LessonResource.objects.create(lesson=self.locked, title="Cheat sheet", kind="pdf",
                                                      original_name="cheat-sheet.pdf", size_bytes=9,
                                                      file=ContentFile(b"%PDF-1.4\n", name="cheat.pdf"))
        self.link_res = LessonResource.objects.create(lesson=self.locked, title="MDN", kind="link",
                                                      url="https://developer.mozilla.org/")

    def tearDown(self):
        for res in LessonResource.objects.exclude(file=""):
            res.file.delete(save=False)

    def make_course(self, title, status="published", instructor=None):
        course = Course.objects.create(instructor=instructor or self.amina, category=self.web, title=title,
                                       subtitle="A complete short description for this test course.",
                                       objectives=["Learn"], status=status,
                                       published_at=timezone.now() if status == "published" else None)
        for m in (1, 2):
            module = Module.objects.create(course=course, title=f"Module {m}", order=m)
            for n in (1, 2):
                Lesson.objects.create(module=module, title=f"{title} {m}.{n}", type="video", duration_label="10:00",
                                      order=n, is_preview=(m == 1 and n == 1))
        return course

    def client_for(self, user=None):
        client = BrowserClient()
        if user is not None:
            client.force_login(user)
        client.get("/api/v1/auth/csrf/")
        return client

    def call(self, client, method, path, data=None):
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value} if "csrftoken" in client.cookies else {}
        body = json.dumps(data) if data is not None else None
        return getattr(client, method)(f"{L}{path}", body, content_type="application/json", headers=headers)

    def enroll(self, user, course, **data):
        return self.call(self.client_for(user), "post", f"/courses/{course.pk}/enroll/", data)


# --- Enrollment --------------------------------------------------------------------------------------------------

class EnrollmentTests(LearningFixture):
    def test_enrolling_is_free_one_step_and_opens_the_course_at_once(self):
        """U137: no price, no purchase and no confirmation step: one POST without a body enrols."""
        lesson_url = f"/lessons/{self.locked.pk}/"
        self.assertEqual(self.call(self.client_for(self.student), "get", lesson_url).status_code, 403)  # not enrolled
        res = self.enroll(self.student, self.free)
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual((body["status"], body["progress"], body["accessType"]), ("not-started", 0, "free"))
        self.assertEqual((body["completedLessons"], body["totalLessons"]), (0, 4))
        lesson = self.call(self.client_for(self.student), "get", lesson_url)  # every lesson, straight away
        self.assertEqual(lesson.status_code, 200, lesson.content)
        self.assertEqual(lesson.json()["body"], "SECRET-LESSON-BODY")
        self.free.refresh_from_db()
        self.assertEqual(self.free.students_count, 1)
        log = AuditLog.objects.get(action=AuditLog.Action.ENROLLMENT_CREATED)
        self.assertEqual((log.actor_id, log.target_id), (self.student.pk, str(self.free.pk)))

    def test_no_course_has_a_price_and_old_price_fields_cannot_block_enrolling(self):
        """U137: a stale page that still sends a price is ignored; nothing anywhere reports money."""
        self.assertFalse(hasattr(self.advanced, "price"))
        res = self.enroll(self.student, self.advanced, expectedPrice="29.00")
        self.assertEqual((res.status_code, res.json()["accessType"]), (201, "free"))
        card = self.client_for().get(f"/api/v1/courses/{self.advanced.pk}/").json()
        self.assertFalse({k for k in card if "price" in k.lower() or "currency" in k.lower()})
        stats = self.client_for().get("/api/v1/stats/public/").json()
        self.assertFalse({k for k in stats if "revenue" in k.lower() or "sales" in k.lower()})
        self.assertEqual(stats["freeCourses"], stats["courses"])  # every published course is free
        log = AuditLog.objects.get(action=AuditLog.Action.ENROLLMENT_CREATED, target_id=str(self.advanced.pk))
        self.assertEqual(log.metadata, {"access_type": "free"})

    def test_duplicate_enrollment_refused_api_and_database(self):
        self.assertEqual(self.enroll(self.student, self.advanced).status_code, 201)
        self.assertEqual(self.enroll(self.student, self.advanced).status_code, 409)
        self.assertEqual(Enrollment.objects.count(), 1)
        self.advanced.refresh_from_db()
        self.assertEqual(self.advanced.students_count, 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Enrollment.objects.create(student=self.student, course=self.advanced, access_type="free")

    def test_only_published_courses(self):
        self.assertEqual(self.enroll(self.student, self.draft).status_code, 404)
        for state in ("pending", "rejected", "archived"):
            Course.objects.filter(pk=self.draft.pk).update(status=state)
            self.assertEqual(self.enroll(self.student, self.draft).status_code, 404, state)
        self.assertEqual(self.call(self.client_for(self.student), "post", "/courses/999999/enroll/").status_code, 404)
        self.assertFalse(Enrollment.objects.exists())

    def test_only_active_students_can_enroll(self):
        self.assertEqual(self.enroll(None, self.free).status_code, 401)
        for user in (self.amina, self.admin):
            self.assertEqual(self.enroll(user, self.free).status_code, 403)
        client = self.client_for(self.student)
        User.objects.filter(pk=self.student.pk).update(status="suspended", is_active=False)
        self.assertEqual(self.call(client, "post", f"/courses/{self.free.pk}/enroll/").status_code, 401)
        self.assertFalse(Enrollment.objects.exists())
        with self.assertRaises(Exception):
            services.enroll(User.objects.get(pk=self.student.pk), self.free.pk)

    def test_enrollments_list_is_private_and_filterable(self):
        self.enroll(self.student, self.free)
        self.enroll(self.other_student, self.advanced)
        mine = self.call(self.client_for(self.student), "get", "/enrollments/").json()
        self.assertEqual([e["course"]["id"] for e in mine], [self.free.pk])
        self.assertEqual(self.call(self.client_for(self.student), "get", f"/enrollments/?course={self.advanced.pk}").json(), [])
        self.assertEqual(len(self.call(self.client_for(self.student), "get", f"/enrollments/?course={self.free.pk}").json()), 1)
        self.assertEqual(self.call(self.client_for(self.amina), "get", "/enrollments/").status_code, 403)
        self.assertEqual(self.call(self.client_for(), "get", "/enrollments/").status_code, 401)

    def test_enrollments_are_listed_most_recently_used_first(self):
        for course in (self.free, self.advanced):
            self.enroll(self.student, course)
        client = self.client_for(self.student)
        other_lesson = Lesson.objects.filter(module__course=self.advanced, is_preview=False).first()
        self.call(client, "get", f"/lessons/{other_lesson.pk}/")  # the student studies the paid course last
        rows = self.call(client, "get", "/enrollments/").json()
        self.assertEqual([r["course"]["id"] for r in rows], [self.advanced.pk, self.free.pk])
        self.call(client, "get", f"/lessons/{self.locked.pk}/")
        rows = self.call(client, "get", "/enrollments/").json()
        self.assertEqual([r["course"]["id"] for r in rows], [self.free.pk, self.advanced.pk])

    def test_course_with_enrollments_cannot_be_deleted(self):
        self.enroll(self.student, self.free)
        workflow.unpublish(self.free, self.amina)
        self.free.refresh_from_db()
        with self.assertRaises(workflow.Conflict):
            workflow.delete(self.free, self.amina)
        self.assertTrue(Course.objects.filter(pk=self.free.pk).exists())


# --- Lesson access -----------------------------------------------------------------------------------------------

class LessonAccessTests(LearningFixture):
    def lesson(self, client, lesson):
        return self.call(client, "get", f"/lessons/{lesson.pk}/")

    def test_visitors_get_explicit_previews_only(self):
        anon = self.client_for()
        res = self.lesson(anon, self.preview)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["access"], "preview")
        self.assertEqual((body["resources"], body["notes"], body["nextLessonId"]), ([], [], None))
        self.assertEqual(self.lesson(anon, self.locked).status_code, 401)
        self.assertNotIn(b"SECRET-LESSON-BODY", self.lesson(anon, self.locked).content)
        # previews of unpublished courses are not public
        draft_preview = Lesson.objects.get(module__course=self.draft, is_preview=True)
        self.assertEqual(self.lesson(anon, draft_preview).status_code, 404)
        self.assertEqual(self.lesson(anon, Lesson(pk=999999)).status_code, 404)
        self.assertFalse(LessonProgress.objects.exists())

    def test_not_enrolled_student_gets_403_for_locked_lessons(self):
        client = self.client_for(self.student)
        res = self.lesson(client, self.locked)
        self.assertEqual(res.status_code, 403)
        self.assertNotIn(b"SECRET-LESSON-BODY", res.content)
        self.assertNotIn(b"dQw4w9WgXcQ", res.content)
        self.assertEqual(self.lesson(client, self.preview).json()["access"], "preview")
        self.assertEqual(self.call(client, "get", f"/courses/{self.free.pk}/").status_code, 403)
        self.assertEqual(self.call(client, "get", f"/courses/{self.draft.pk}/").status_code, 404)

    def test_enrolled_student_gets_content_and_resume_point(self):
        self.enroll(self.student, self.free)
        client = self.client_for(self.student)
        body = self.lesson(client, self.locked).json()
        self.assertEqual(body["access"], "enrolled")
        self.assertEqual(body["body"], "SECRET-LESSON-BODY")
        self.assertEqual(body["video"]["provider"], "youtube")
        self.assertTrue(body["video"]["embedUrl"].startswith("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?"))
        self.assertNotIn(YT, json.dumps(body))  # the stored link itself is never echoed
        self.assertEqual((body["previousLessonId"], body["nextLessonId"]), (self.lessons[1].pk, self.lessons[3].pk))
        files = {r["title"]: r for r in body["resources"]}
        self.assertEqual(files["Cheat sheet"]["downloadUrl"], f"/api/v1/learn/resources/{self.file_res.pk}/download/")
        self.assertIsNone(files["Cheat sheet"]["url"])
        self.assertEqual(files["MDN"]["url"], "https://developer.mozilla.org/")
        self.assertNotIn("private", json.dumps(body))  # no storage paths
        enrollment = Enrollment.objects.get()
        self.assertEqual((enrollment.status, enrollment.last_lesson_id), ("in-progress", self.locked.pk))
        learn = self.call(client, "get", f"/courses/{self.free.pk}/").json()
        self.assertEqual(learn["enrollment"]["resumeLessonId"], self.locked.pk)
        self.assertEqual([len(m["lessons"]) for m in learn["curriculum"]], [2, 2])

    def test_course_taken_offline_blocks_students_archived_keeps_access(self):
        self.enroll(self.student, self.free)
        client = self.client_for(self.student)
        workflow.unpublish(self.free, self.amina)
        self.assertEqual(self.lesson(client, self.locked).status_code, 404)
        self.assertEqual(self.call(client, "get", f"/courses/{self.free.pk}/").status_code, 404)
        row = self.call(client, "get", "/enrollments/").json()[0]
        self.assertFalse(row["available"])
        Course.objects.filter(pk=self.free.pk).update(status="archived")
        self.assertEqual(self.lesson(client, self.locked).status_code, 200)

    def test_managers_read_without_progress_other_instructors_do_not(self):
        body = self.lesson(self.client_for(self.amina), self.locked).json()
        self.assertEqual(body["access"], "manager")
        self.assertEqual(self.lesson(self.client_for(self.admin), self.locked).json()["access"], "manager")
        self.assertEqual(self.lesson(self.client_for(self.farah), self.locked).status_code, 403)
        draft_lesson = Lesson.objects.filter(module__course=self.draft).exclude(is_preview=True).first()
        self.assertEqual(self.lesson(self.client_for(self.farah), draft_lesson).status_code, 404)
        self.assertEqual(self.lesson(self.client_for(self.amina), draft_lesson).status_code, 200)
        self.assertFalse(LessonProgress.objects.exists())
        # managers cannot write student progress
        self.assertEqual(self.call(self.client_for(self.amina), "post", f"/lessons/{self.locked.pk}/complete/").status_code, 403)

    def test_suspended_student_loses_access_immediately(self):
        self.enroll(self.student, self.free)
        client = self.client_for(self.student)
        self.assertEqual(self.lesson(client, self.locked).status_code, 200)
        User.objects.filter(pk=self.student.pk).update(status="suspended", is_active=False)
        for method, path in (("get", f"/lessons/{self.locked.pk}/"), ("get", f"/courses/{self.free.pk}/"),
                             ("post", f"/lessons/{self.locked.pk}/complete/"), ("get", "/enrollments/"),
                             ("get", f"/resources/{self.file_res.pk}/download/")):
            res = self.call(client, method, path)
            self.assertEqual(res.status_code, 401, path)
            self.assertNotIn(b"SECRET-LESSON-BODY", res.content)

    def test_legacy_unapproved_video_link_is_never_embedded(self):
        Lesson.objects.filter(pk=self.locked.pk).update(video_url="https://evil.example/video.mp4")
        self.enroll(self.student, self.free)
        body = self.lesson(self.client_for(self.student), self.locked).json()
        self.assertIsNone(body["video"])
        self.assertNotIn("evil.example", json.dumps(body))


class MaterialDownloadTests(LearningFixture):
    def download(self, user, res=None):
        return self.call(self.client_for(user), "get", f"/resources/{(res or self.file_res).pk}/download/")

    def test_enrolled_student_downloads_as_attachment(self):
        self.enroll(self.student, self.free)
        res = self.download(self.student)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(b"".join(res.streaming_content), b"%PDF-1.4\n")
        self.assertIn('attachment; filename="cheat-sheet.pdf"', res["Content-Disposition"])
        self.assertEqual(res["Content-Type"], "application/octet-stream")
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", res["Cache-Control"])
        self.assertIn("sandbox", res["Content-Security-Policy"])

    def test_everyone_else_is_refused(self):
        self.assertEqual(self.download(None).status_code, 401)
        self.assertEqual(self.download(self.student).status_code, 403)        # not enrolled
        self.assertEqual(self.download(self.amina).status_code, 403)          # students only
        self.enroll(self.student, self.free)
        self.assertEqual(self.download(self.student, self.link_res).status_code, 404)  # links aren't files
        self.assertEqual(self.call(self.client_for(self.student), "get", "/resources/999999/download/").status_code, 404)
        # preview lessons never expose materials
        LessonResource.objects.filter(pk=self.file_res.pk).update(lesson=self.preview)
        self.assertEqual(self.download(self.other_student).status_code, 403)
        # and the private file has no public URL at all
        self.assertEqual(self.client_for().get(f"/media/{self.file_res.file.name}").status_code, 404)


# --- Progress ------------------------------------------------------------------------------------------------------

class ProgressTests(LearningFixture):
    def setUp(self):
        super().setUp()
        self.enroll(self.student, self.free)
        self.client = self.client_for(self.student)
        self.enrollment = Enrollment.objects.get()

    def complete(self, lesson):
        return self.call(self.client, "post", f"/lessons/{lesson.pk}/complete/")

    def test_percentages_completion_and_idempotency(self):
        res = self.complete(self.lessons[0]).json()
        self.assertEqual((res["enrollment"]["progress"], res["enrollment"]["status"]), (25, "in-progress"))
        self.complete(self.lessons[0])  # idempotent
        self.assertEqual(LessonProgress.objects.filter(completed=True).count(), 1)
        self.complete(self.lessons[1])
        self.complete(self.lessons[2])
        res = self.complete(self.lessons[3]).json()
        self.assertTrue(res["courseCompleted"])
        self.assertEqual((res["enrollment"]["progress"], res["enrollment"]["status"]), (100, "completed"))
        self.enrollment.refresh_from_db()
        self.assertIsNotNone(self.enrollment.completed_at)
        self.assertFalse(self.complete(self.lessons[3]).json()["courseCompleted"])
        self.assertEqual(AuditLog.objects.filter(action=AuditLog.Action.COURSE_COMPLETED).count(), 1)

    def test_progress_follows_curriculum_and_completed_stays_completed(self):
        for lesson in self.lessons[:2]:
            self.complete(lesson)
        Lesson.objects.get(pk=self.lessons[3].pk).delete()
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.progress, 66)
        self.complete(self.lessons[2])
        self.enrollment.refresh_from_db()
        self.assertEqual((self.enrollment.status, self.enrollment.progress), ("completed", 100))
        module = self.free.modules.get(order=2)
        Lesson.objects.create(module=module, title="New bonus lesson", type="reading", duration_label="5 min", order=9)
        self.enrollment.refresh_from_db()
        self.assertEqual((self.enrollment.status, self.enrollment.progress), ("completed", 75))
        self.assertIsNotNone(self.enrollment.completed_at)

    def test_cannot_record_progress_on_another_courses_lesson(self):
        other_lesson = Lesson.objects.filter(module__course=self.advanced, is_preview=False).first()
        self.assertEqual(self.complete(other_lesson).status_code, 403)
        self.assertEqual(self.call(self.client, "post", f"/lessons/{other_lesson.pk}/progress/", {"positionSeconds": 5}).status_code, 403)
        self.assertFalse(LessonProgress.objects.filter(lesson=other_lesson).exists())
        row = LessonProgress(enrollment=self.enrollment, lesson=other_lesson)
        with self.assertRaises(ValidationError):
            row.clean()

    def test_heartbeat_position_clamped_and_study_time_capped(self):
        res = self.call(self.client, "post", f"/lessons/{self.locked.pk}/progress/",
                        {"positionSeconds": 5000, "watchedSeconds": 30})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["positionSeconds"], 600)  # the lesson is 10:00 long
        self.assertEqual(StudyActivity.objects.get().seconds, 30)
        # an immediate second ping cannot add more time than really elapsed
        res = self.call(self.client, "post", f"/lessons/{self.locked.pk}/progress/", {"watchedSeconds": 120})
        self.assertLessEqual(res.json()["studySecondsAdded"], 1)
        later = timezone.now() + timedelta(minutes=10)
        with mock.patch("django.utils.timezone.now", return_value=later):
            res = self.call(self.client, "post", f"/lessons/{self.locked.pk}/progress/", {"watchedSeconds": 3600})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["studySecondsAdded"], services.MAX_HEARTBEAT_SECONDS)
        self.assertEqual(self.call(self.client, "post", f"/lessons/{self.locked.pk}/progress/", {"positionSeconds": -1}).status_code, 400)
        # resume: the video restarts where the student left it
        body = self.call(self.client, "get", f"/lessons/{self.locked.pk}/").json()
        self.assertEqual(body["positionSeconds"], 600)
        self.assertIn("start=600", body["video"]["embedUrl"])

    def test_resume_lesson(self):
        lesson_ids = services.course_lesson_ids(self.free.pk)
        self.assertEqual(services.resume_lesson_id(self.enrollment), lesson_ids[0])
        self.complete(self.lessons[0])
        self.enrollment.refresh_from_db()
        self.assertEqual(services.resume_lesson_id(self.enrollment), self.lessons[0].pk)  # last opened
        Enrollment.objects.filter(pk=self.enrollment.pk).update(last_lesson=None)
        self.enrollment.refresh_from_db()
        self.assertEqual(services.resume_lesson_id(self.enrollment), self.lessons[1].pk)  # first unfinished

    def test_database_rejects_impossible_progress(self):
        for bad in ({"progress": 101}, {"status": "completed", "completed_at": None}, {"status": "in-progress", "completed_at": timezone.now()}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Enrollment.objects.filter(pk=self.enrollment.pk).update(**bad)
        with self.assertRaises(IntegrityError), transaction.atomic():
            LessonProgress.objects.create(enrollment=self.enrollment, lesson=self.lessons[0], completed=True)
        with self.assertRaises(IntegrityError), transaction.atomic():  # U137: "simulated" access no longer exists
            Enrollment.objects.filter(pk=self.enrollment.pk).update(access_type="simulated")


# --- Privacy between students, notes, bookmarks ----------------------------------------------------------------------

class PrivacyTests(LearningFixture):
    def setUp(self):
        super().setUp()
        self.enroll(self.student, self.free)
        self.enroll(self.other_student, self.free)
        self.mine = self.client_for(self.student)
        self.theirs = self.client_for(self.other_student)

    def test_notes_are_private(self):
        res = self.call(self.mine, "post", f"/lessons/{self.locked.pk}/notes/", {"timestampSeconds": 192, "text": "  My private note  "})
        self.assertEqual(res.status_code, 201, res.content)
        note = res.json()
        self.assertEqual((note["text"], note["timestampSeconds"]), ("My private note", 192))
        self.assertEqual(self.call(self.theirs, "get", f"/lessons/{self.locked.pk}/notes/").json(), [])
        self.assertEqual(self.call(self.theirs, "get", f"/lessons/{self.locked.pk}/").json()["notes"], [])
        self.assertEqual(self.call(self.theirs, "patch", f"/notes/{note['id']}/", {"text": "hacked"}).status_code, 404)
        self.assertEqual(self.call(self.theirs, "delete", f"/notes/{note['id']}/").status_code, 404)
        self.assertEqual(LessonNote.objects.get().text, "My private note")
        self.assertEqual(self.call(self.mine, "patch", f"/notes/{note['id']}/", {"text": "Edited"}).json()["text"], "Edited")
        for bad in ({"text": ""}, {"text": "x" * 1001}, {"text": "ok", "timestampSeconds": -5}):
            self.assertEqual(self.call(self.mine, "post", f"/lessons/{self.locked.pk}/notes/", bad).status_code, 400, bad)
        self.assertEqual(self.call(self.mine, "delete", f"/notes/{note['id']}/").status_code, 204)
        # notes need an enrollment in the lesson's course
        other_lesson = Lesson.objects.filter(module__course=self.advanced).first()
        self.assertEqual(self.call(self.mine, "post", f"/lessons/{other_lesson.pk}/notes/", {"text": "x"}).status_code, 403)

    def test_progress_and_enrollments_are_private(self):
        self.call(self.mine, "post", f"/lessons/{self.locked.pk}/complete/")
        theirs = self.call(self.theirs, "get", f"/courses/{self.free.pk}/").json()
        self.assertEqual(theirs["enrollment"]["completedLessons"], 0)
        self.assertEqual(Enrollment.objects.get(student=self.other_student).progress, 0)
        rows = self.call(self.theirs, "get", "/enrollments/").json()
        self.assertEqual([r["id"] for r in rows], [Enrollment.objects.get(student=self.other_student).pk])
        self.assertNotIn(self.student.email, json.dumps(rows))

    def test_bookmarks(self):
        self.assertEqual(self.call(self.mine, "put", f"/bookmarks/courses/{self.advanced.pk}/").status_code, 204)
        self.assertEqual(self.call(self.mine, "put", f"/bookmarks/courses/{self.advanced.pk}/").status_code, 204)  # idempotent
        self.assertEqual(self.call(self.mine, "put", f"/bookmarks/courses/{self.draft.pk}/").status_code, 404)
        self.assertEqual([c["id"] for c in self.call(self.mine, "get", "/bookmarks/courses/").json()], [self.advanced.pk])
        self.assertEqual(self.call(self.theirs, "get", "/bookmarks/courses/").json(), [])
        self.assertEqual(self.call(self.mine, "put", f"/bookmarks/lessons/{self.locked.pk}/").status_code, 204)
        other_lesson = Lesson.objects.filter(module__course=self.advanced).first()
        self.assertEqual(self.call(self.mine, "put", f"/bookmarks/lessons/{other_lesson.pk}/").status_code, 403)
        saved = self.call(self.mine, "get", "/bookmarks/lessons/").json()
        self.assertEqual([(b["lessonId"], b["courseId"]) for b in saved], [(self.locked.pk, self.free.pk)])
        self.assertTrue(self.call(self.mine, "get", f"/lessons/{self.locked.pk}/").json()["bookmarked"])
        self.assertEqual(self.call(self.theirs, "get", "/bookmarks/lessons/").json(), [])
        # unpublished courses disappear from saved courses (the row is kept)
        workflow.unpublish(self.advanced, self.amina)
        self.assertEqual(self.call(self.mine, "get", "/bookmarks/courses/").json(), [])
        self.assertTrue(CourseBookmark.objects.filter(course=self.advanced).exists())
        self.assertEqual(self.call(self.mine, "delete", f"/bookmarks/lessons/{self.locked.pk}/").status_code, 204)
        self.assertFalse(LessonBookmark.objects.exists())
        self.assertEqual(self.call(self.client_for(self.amina), "get", "/bookmarks/courses/").status_code, 403)


# --- Approved video providers (U33) --------------------------------------------------------------------------------

class VideoProviderTests(LearningFixture):
    GOOD = [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtube", "dQw4w9WgXcQ"),
        ("https://youtube.com/watch?v=dQw4w9WgXcQ&t=10", "youtube", "dQw4w9WgXcQ"),
        ("https://m.youtube.com/watch?v=dQw4w9WgXcQ", "youtube", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "youtube", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "youtube", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "youtube", "dQw4w9WgXcQ"),
        ("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", "youtube", "dQw4w9WgXcQ"),
        ("https://vimeo.com/76979871", "vimeo", "76979871"),
        ("https://vimeo.com/76979871/abc123def0", "vimeo", "76979871"),
        ("https://player.vimeo.com/video/76979871?h=abc123def0", "vimeo", "76979871"),
    ]
    BAD = [
        "http://www.youtube.com/watch?v=dQw4w9WgXcQ",              # not https
        "https://www.youtube.com.evil.com/watch?v=dQw4w9WgXcQ",    # look-alike host
        "https://evil.com/?u=https://youtu.be/dQw4w9WgXcQ",
        "https://youtube.com@evil.com/watch?v=dQw4w9WgXcQ",        # userinfo trick
        "https://www.youtube.com:8443/watch?v=dQw4w9WgXcQ",        # port
        "https://www.youtube.com/watch?v=short",                   # bad id
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ\"onload=x",
        "https://www.youtube-nocookie.com/watch?v=dQw4w9WgXcQ",
        "https://vimeo.com/channels/staffpicks/76979871",
        "https://vimeo.com/76979871/NOT-HEX!",
        "https://example.com/videos/lesson.mp4",                   # direct files: no uploads/self-hosting (U33)
        "javascript:alert(1)",
        "",
    ]

    def test_parser(self):
        for url, provider, video_id in self.GOOD:
            ref = parse_video_url(url)
            self.assertIsNotNone(ref, url)
            self.assertEqual((ref.provider, ref.video_id), (provider, video_id), url)
        for url in self.BAD:
            self.assertIsNone(parse_video_url(url), url)

    def test_embed_urls_are_built_from_the_id_only(self):
        self.assertEqual(embed_url("https://youtu.be/dQw4w9WgXcQ", start=42),
                         "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0&playsinline=1&enablejsapi=1&controls=0&modestbranding=1&start=42")
        self.assertEqual(embed_url("https://vimeo.com/76979871/abc123def0"),
                         "https://player.vimeo.com/video/76979871?h=abc123def0&dnt=1&playsinline=1&controls=0")
        self.assertIsNone(embed_url("https://example.com/x.mp4"))

    def test_course_builder_accepts_only_approved_links(self):
        draft_lesson = Lesson.objects.filter(module__course=self.draft).first()
        client = self.client_for(self.amina)
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
        for url in ("http://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://example.com/videos/lesson.mp4",
                    "https://www.youtube.com.evil.com/watch?v=dQw4w9WgXcQ"):
            res = client.patch(f"/api/v1/manage/lessons/{draft_lesson.pk}/", json.dumps({"videoUrl": url}),
                               content_type="application/json", headers=headers)
            self.assertEqual(res.status_code, 400, url)
            self.assertIn("YouTube or Vimeo", json.dumps(res.json()))
        for url, *_ in self.GOOD[:1] + self.GOOD[7:8]:
            res = client.patch(f"/api/v1/manage/lessons/{draft_lesson.pk}/", json.dumps({"videoUrl": url}),
                               content_type="application/json", headers=headers)
            self.assertEqual(res.status_code, 200, url)
        with self.assertRaises(ValidationError):
            Lesson(module=draft_lesson.module, title="x", order=50, video_url="https://example.com/a.mp4").full_clean()
