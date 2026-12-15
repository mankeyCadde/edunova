"""Phase 6: instructor course management — permissions (incl. crafted requests), validation,
status workflow, curriculum editing, uploads, duplication, visibility and auditing."""
import io
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from PIL import Image

from apps.accounts.tests.test_auth_api import PASSWORD, BrowserClient
from apps.core.models import AuditLog, PlatformSettings
from apps.courses import workflow
from apps.courses.models import Category, Course, CourseReviewDecision, Lesson, LessonResource, Module

User = get_user_model()
M = "/api/v1/manage"


def image_bytes(fmt="JPEG", size=(800, 450), mode="RGB", exif_gps=False):
    img = Image.new(mode, size, (37, 99, 235) if mode == "RGB" else (37, 99, 235, 128))
    out = io.BytesIO()
    kwargs = {}
    if exif_gps:
        exif = Image.Exif()
        exif[0x8825] = {1: "N", 2: (2.0, 2.0, 2.0)}  # GPSInfo
        exif[0x010F] = "SecretCameraMaker"
        kwargs["exif"] = exif
    img.save(out, format=fmt, **kwargs)
    return out.getvalue()


def upload(name, data, content_type="application/octet-stream"):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(name, data, content_type=content_type)


def zip_bytes(member="index.html"):
    import zipfile

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr(member, "<h1>hi</h1>")
    return out.getvalue()


class ManageFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.amina = User.objects.create_user("amina@edunova.so", PASSWORD, first_name="Amina", last_name="Yusuf", role="instructor")
        cls.farah = User.objects.create_user("farah@edunova.so", PASSWORD, first_name="Mohamed", last_name="Farah", role="instructor")
        cls.pending_instr = User.objects.create_user("yusuf@mail.so", PASSWORD, role="instructor", status="pending")
        cls.student = User.objects.create_user("student@edunova.so", PASSWORD)
        cls.admin = User.objects.create_user("khadar@edunova.so", PASSWORD, role="admin")
        User.objects.update(email_verified=True)  # fixture users are existing, confirmed accounts (U127)
        for u in (cls.amina, cls.farah, cls.pending_instr, cls.student, cls.admin,):
            u.refresh_from_db()  # the in-memory objects too (a later .save() must not undo it)
        cls.web = Category.objects.create(slug="web", name="Web Development", icon="bi-code-slash", color="c-blue")
        cls.data = Category.objects.create(slug="data", name="Data Science", icon="bi-bar-chart-line", color="c-indigo")

    def setUp(self):
        cache.clear()
        self.course = self.make_course(self.amina, "Amina's Web Course")
        self.other = self.make_course(self.farah, "Farah's Data Course", category=self.data)
        self.module = self.course.modules.get(order=1)
        self.lesson = self.module.lessons.get(order=1)
        self.other_module = self.other.modules.get(order=1)
        self.other_lesson = self.other_module.lessons.get(order=1)
        self.other_resource = LessonResource.objects.create(lesson=self.other_lesson, title="Link", kind="link",
                                                            url="https://example.com/secret-material")

    def make_course(self, instructor, title, status="draft", category=None):
        course = Course.objects.create(instructor=instructor, category=category or self.web, title=title,
                                       subtitle="A complete short description for this test course.",
                                       objectives=["Learn things"], status=status,
                                       published_at=timezone.now() if status == "published" else None)
        for m in (1, 2):
            module = Module.objects.create(course=course, title=f"Module {m}", order=m)
            for n in (1, 2):
                Lesson.objects.create(module=module, title=f"Lesson {m}.{n}", type="video", duration_label="10:00", order=n)
        return course

    def client_for(self, user):
        client = BrowserClient()
        self.assertEqual(client.login_api(user.email).status_code, 200)
        client.csrf_headers = lambda c=client: {"X-CSRFToken": c.cookies["csrftoken"].value}
        return client

    def call(self, client, method, path, data=None, multipart=False):
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value} if "csrftoken" in client.cookies else {}
        if multipart:
            return getattr(client, method)(f"{M}{path}", data, headers=headers)
        body = json.dumps(data) if data is not None else None
        return getattr(client, method)(f"{M}{path}", body, content_type="application/json", headers=headers)

    def course_payload(self, **over):
        data = {"title": "Introduction to Testing", "subtitle": "Write reliable software with automated tests and good habits.",
                "category": "web", "level": "Beginner", "language": "English", "color": "c-teal",
                "icon": "bi-bug", "objectives": ["Write unit tests"], "requirements": ["A laptop"]}
        data.update(over)
        return data

    def snapshot(self):
        return (list(Course.objects.order_by("pk").values()), list(Module.objects.order_by("pk").values()),
                list(Lesson.objects.order_by("pk").values()), list(LessonResource.objects.order_by("pk").values()))


# --- Who may use the management API --------------------------------------------------------------------------------

class AccessTests(ManageFixture):
    def test_anonymous_401_student_and_pending_instructor_403(self):
        anon = BrowserClient()
        anon.boot()
        self.assertEqual(self.call(anon, "get", "/courses/").status_code, 401)
        self.assertEqual(self.call(anon, "post", "/courses/", self.course_payload()).status_code, 401)
        for user in (self.student,):
            client = self.client_for(user)
            self.assertEqual(self.call(client, "get", "/courses/").status_code, 403)
            self.assertEqual(self.call(client, "post", "/courses/", self.course_payload()).status_code, 403)
            self.assertEqual(self.call(client, "get", f"/courses/{self.course.pk}/").status_code, 403)
        # a pending instructor cannot even sign in; if a session existed it would be refused too
        self.pending_instr.status = "active"
        self.pending_instr.save()
        client = self.client_for(self.pending_instr)
        User.objects.filter(pk=self.pending_instr.pk).update(status="pending", is_active=False)
        self.assertIn(self.call(client, "get", "/courses/").status_code, (401, 403))

    def test_instructor_lists_only_own_courses_admin_lists_all(self):
        amina = self.call(self.client_for(self.amina), "get", "/courses/").json()
        self.assertEqual([c["id"] for c in amina["results"]], [self.course.pk])
        admin = self.call(self.client_for(self.admin), "get", "/courses/").json()
        self.assertEqual({c["id"] for c in admin["results"]}, {self.course.pk, self.other.pk})
        self.assertEqual(self.call(self.client_for(self.admin), "get", f"/courses/?instructor={self.farah.pk}").json()["count"], 1)
        self.assertEqual(self.call(self.client_for(self.amina), "get", f"/courses/?instructor={self.farah.pk}").status_code, 403)

    def test_other_instructors_objects_are_404_for_every_endpoint(self):
        """Another instructor's course/module/lesson/material: 404 everywhere, nothing changes."""
        client = self.client_for(self.amina)
        before = self.snapshot()
        c, m, lesson, r = self.other.pk, self.other_module.pk, self.other_lesson.pk, self.other_resource.pk
        cases = [
            ("get", f"/courses/{c}/", None), ("patch", f"/courses/{c}/", {"title": "Hijacked course title"}),
            ("delete", f"/courses/{c}/", None), ("get", f"/courses/{c}/curriculum/", None),
            ("put", f"/courses/{c}/curriculum/", {"modules": []}), ("delete", f"/courses/{c}/thumbnail/", None),
            ("post", f"/courses/{c}/modules/", {"title": "Injected"}),
            ("post", f"/courses/{c}/modules/reorder/", {"ids": [m]}),
            ("patch", f"/modules/{m}/", {"title": "Hijacked"}), ("delete", f"/modules/{m}/", None),
            ("post", f"/modules/{m}/lessons/", {"title": "Injected", "type": "video", "duration": "1:00"}),
            ("post", f"/modules/{m}/lessons/reorder/", {"ids": [lesson]}),
            ("get", f"/lessons/{lesson}/", None), ("patch", f"/lessons/{lesson}/", {"title": "Hijacked"}),
            ("delete", f"/lessons/{lesson}/", None),
            ("post", f"/lessons/{lesson}/resources/", {"title": "x", "url": "https://evil.example"}),
            ("patch", f"/resources/{r}/", {"title": "Hijacked"}), ("delete", f"/resources/{r}/", None),
        ] + [("post", f"/courses/{c}/{action}/", None) for action in ("submit", "withdraw", "unpublish", "archive", "restore", "duplicate")]
        for method, path, data in cases:
            with self.subTest(method=method, path=path):
                self.assertEqual(self.call(client, method, path, data).status_code, 404)
        thumb = self.call(client, "post", f"/courses/{c}/thumbnail/", {"file": upload("t.jpg", image_bytes())}, multipart=True)
        self.assertEqual(thumb.status_code, 404)
        self.assertEqual(self.snapshot(), before)

    def test_admin_can_manage_any_course(self):
        client = self.client_for(self.admin)
        self.assertEqual(self.call(client, "patch", f"/courses/{self.other.pk}/", {"title": "Edited by the administrator"}).status_code, 200)
        self.assertEqual(self.call(client, "patch", f"/lessons/{self.other_lesson.pk}/", {"title": "Edited lesson"}).status_code, 200)
        self.other.refresh_from_db()
        self.assertEqual(self.other.title, "Edited by the administrator")


class CraftedRequestTests(ManageFixture):
    def test_curriculum_put_cannot_reference_another_course(self):
        client = self.client_for(self.amina)
        before = self.snapshot()
        for payload in (
            {"modules": [{"id": self.other_module.pk, "title": "Stolen", "lessons": []}]},
            {"modules": [{"title": "Mine", "lessons": [{"id": self.other_lesson.pk, "title": "Stolen lesson", "type": "video", "duration": "1:00"}]}]},
            {"modules": [{"id": self.module.pk, "title": "Dup", "lessons": []}, {"id": self.module.pk, "title": "Dup", "lessons": []}]},
        ):
            with self.subTest(payload=str(payload)[:60]):
                self.assertEqual(self.call(client, "put", f"/courses/{self.course.pk}/curriculum/", payload).status_code, 404)
        self.assertEqual(self.snapshot(), before)  # atomic: nothing changed

    def test_lesson_cannot_be_moved_into_a_foreign_module(self):
        client = self.client_for(self.amina)
        mine_elsewhere = self.make_course(self.amina, "Amina's Second Course").modules.first()
        for target in (self.other_module.pk, mine_elsewhere.pk):
            with self.subTest(target=target):
                response = self.call(client, "patch", f"/lessons/{self.lesson.pk}/", {"module": target})
                self.assertEqual(response.status_code, 400)
                self.assertIn("module", response.json()["errors"])
        self.lesson.refresh_from_db()
        self.assertEqual(self.lesson.module_id, self.module.pk)

    def test_instructor_cannot_assign_or_change_ownership(self):
        client = self.client_for(self.amina)
        self.assertEqual(self.call(client, "post", "/courses/", self.course_payload(instructor=self.farah.pk)).status_code, 403)
        self.assertEqual(self.call(client, "patch", f"/courses/{self.course.pk}/", {"instructor": self.farah.pk}).status_code, 403)
        self.course.refresh_from_db()
        self.assertEqual(self.course.instructor, self.amina)

    def test_status_and_featured_cannot_be_patched_directly(self):
        client = self.client_for(self.amina)
        response = self.call(client, "patch", f"/courses/{self.course.pk}/", {"status": "published", "isFeatured": True,
                                                                              "studentsCount": 999, "title": "A brand new title"})
        self.assertEqual(response.status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual((self.course.status, self.course.is_featured, self.course.students_count, self.course.title),
                         ("draft", False, 0, "A brand new title"))

    def test_only_admins_approve_or_reject(self):
        workflow.submit(self.course, self.amina)
        client = self.client_for(self.amina)
        self.assertEqual(self.call(client, "post", f"/courses/{self.course.pk}/approve/").status_code, 403)
        self.assertEqual(self.call(client, "post", f"/courses/{self.course.pk}/reject/",
                                   {"reason": "Other", "message": "I reject my own course"}).status_code, 403)
        self.course.refresh_from_db()
        self.assertEqual(self.course.status, "pending")

    def test_reorder_with_foreign_or_missing_ids(self):
        client = self.client_for(self.amina)
        ids = list(self.course.modules.order_by("order").values_list("pk", flat=True))
        for bad in ([ids[0]], ids + [self.other_module.pk], [ids[0], ids[0]]):
            with self.subTest(ids=bad):
                self.assertEqual(self.call(client, "post", f"/courses/{self.course.pk}/modules/reorder/", {"ids": bad}).status_code, 400)

    def test_unknown_action_is_404(self):
        self.assertEqual(self.call(self.client_for(self.amina), "post", f"/courses/{self.course.pk}/publish-now/").status_code, 404)


# --- Validation -----------------------------------------------------------------------------------------------------------

class ValidationTests(ManageFixture):
    def test_create_course_validation(self):
        client = self.client_for(self.amina)
        cases = [({"title": "Too short"}, "title"), ({"subtitle": "Short"}, "subtitle"), ({"category": "nope"}, "category"), ({"level": "Expert"}, "level"),
                 ({"color": "c-pink"}, "color"), ({"icon": "fa-star"}, "icon"), ({"language": "French"}, "language"),
                 ({"objectives": ["x"] * 21}, "objectives"), ({"objectives": ["x" * 201]}, "objectives")]
        for over, field in cases:
            with self.subTest(field=field):
                response = self.call(client, "post", "/courses/", self.course_payload(**over))
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])
        self.assertEqual(Course.objects.count(), 2)

    def test_create_course_as_draft(self):
        response = self.call(self.client_for(self.amina), "post", "/courses/", self.course_payload(objectives=["  A  ", "", "B"]))
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual((body["status"], body["statusLabel"], body["instructorInfo"]["name"]), ("draft", "Draft", "Amina Yusuf"))
        course = Course.objects.get(pk=body["id"])
        self.assertEqual((course.objectives, course.slug), (["A", "B"], "introduction-to-testing"))
        self.assertFalse(Course.objects.published().filter(pk=course.pk).exists())

    def test_admin_must_name_an_active_instructor(self):
        client = self.client_for(self.admin)
        self.assertEqual(self.call(client, "post", "/courses/", self.course_payload()).status_code, 400)
        self.assertEqual(self.call(client, "post", "/courses/", self.course_payload(instructor=self.student.pk)).status_code, 400)
        self.assertEqual(self.call(client, "post", "/courses/", self.course_payload(instructor=self.pending_instr.pk)).status_code, 400)
        ok = self.call(client, "post", "/courses/", self.course_payload(instructor=self.farah.pk))
        self.assertEqual((ok.status_code, ok.json()["instructorInfo"]["id"]), (201, self.farah.pk))

    def test_lesson_validation(self):
        client = self.client_for(self.amina)
        cases = [({"duration": "ten minutes"}, "duration"), ({"type": "podcast"}, "type"), ({"title": "ab"}, "title"),
                 ({"videoUrl": "http://insecure.example/v.mp4"}, "videoUrl"), ({"videoUrl": "javascript:alert(1)"}, "videoUrl"),
                 ({"keyTakeaways": ["x"] * 11}, "keyTakeaways")]
        for over, field in cases:
            with self.subTest(field=field):
                data = {"title": "A good lesson", "type": "video", "duration": "12:30", **over}
                response = self.call(client, "post", f"/modules/{self.module.pk}/lessons/", data)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])

    def test_reject_needs_reason_and_message(self):
        workflow.submit(self.course, self.amina)
        client = self.client_for(self.admin)
        for data in ({}, {"reason": "Other"}, {"reason": "Bogus", "message": "A long enough message"},
                     {"reason": "Other", "message": "too short"}):
            with self.subTest(data=data):
                self.assertEqual(self.call(client, "post", f"/courses/{self.course.pk}/reject/", data).status_code, 400)


# --- Status workflow --------------------------------------------------------------------------------------------------------

class WorkflowTests(ManageFixture):
    def act(self, user, action, data=None, course=None):
        return self.call(self.client_for(user), "post", f"/courses/{(course or self.course).pk}/{action}/", data)

    def public_status(self, course=None):
        return self.client.get(f"/api/v1/courses/{(course or self.course).pk}/").status_code

    def test_full_lifecycle_and_public_visibility(self):
        self.assertEqual(self.public_status(), 404)  # draft
        with mock.patch.object(workflow.course_submitted, "send") as sent:
            with self.captureOnCommitCallbacks(execute=True):
                submit = self.act(self.amina, "submit")
            self.assertTrue(sent.called)
        self.assertEqual((submit.status_code, submit.json()["status"]), (200, "pending"))
        self.assertEqual(self.public_status(), 404)  # pending
        self.assertEqual(self.call(self.client_for(self.amina), "patch", f"/courses/{self.course.pk}/",
                                   {"title": "Edited while in review"}).status_code, 409)
        self.assertEqual(self.call(self.client_for(self.admin), "patch", f"/courses/{self.course.pk}/",
                                   {"title": "Typo fixed by the admin"}).status_code, 200)

        reject = self.act(self.admin, "reject", {"reason": "Incomplete curriculum", "message": "Please add a final project module."})
        self.assertEqual(reject.json()["status"], "rejected")
        self.assertEqual(reject.json()["lastDecision"]["reason"], "Incomplete curriculum")
        self.assertEqual(self.public_status(), 404)  # rejected

        self.assertEqual(self.act(self.amina, "submit").json()["status"], "pending")  # resubmit after fixes
        approve = self.act(self.admin, "approve")
        self.assertEqual(approve.json()["status"], "published")
        self.assertIsNotNone(approve.json()["publishedAt"])
        self.assertEqual(self.public_status(), 200)  # published
        self.assertEqual(CourseReviewDecision.objects.filter(course=self.course).count(), 2)

        Course.objects.filter(pk=self.course.pk).update(is_featured=True)
        unpublish = self.act(self.amina, "unpublish")
        self.assertEqual((unpublish.json()["status"], unpublish.json()["featured"]), ("draft", False))
        self.assertEqual(self.public_status(), 404)

        self.assertEqual(self.act(self.amina, "archive").json()["status"], "archived")
        self.assertEqual(self.call(self.client_for(self.admin), "patch", f"/courses/{self.course.pk}/",
                                   {"title": "Edit an archived course"}).status_code, 409)
        self.assertEqual(self.act(self.amina, "restore").json()["status"], "draft")

        actions = list(AuditLog.objects.filter(target_type="courses.course", target_id=str(self.course.pk))
                       .order_by("id").values_list("action", flat=True))
        for expected in ("course.submitted", "course.rejected", "course.approved", "course.unpublished", "course.archived", "course.restored"):
            self.assertIn(expected, actions)
        approved = AuditLog.objects.get(action="course.approved")
        self.assertEqual(approved.actor_email, self.admin.email)

    def test_withdraw(self):
        self.act(self.amina, "submit")
        self.assertEqual(self.act(self.amina, "withdraw").json()["status"], "draft")

    def test_invalid_transitions_are_409(self):
        for action in ("withdraw", "unpublish", "restore"):
            with self.subTest(action=action):
                self.assertEqual(self.act(self.amina, action).status_code, 409)
        self.assertEqual(self.act(self.admin, "approve").status_code, 409)  # not pending

    def test_incomplete_course_cannot_be_submitted(self):
        empty = Course.objects.create(instructor=self.amina, category=self.web, title="Empty course here",
                                      subtitle="A complete short description for this test course.")
        response = self.act(self.amina, "submit", course=empty)
        self.assertEqual(response.status_code, 400)
        body = response.json()
        self.assertEqual(body["detail"], "This course is not ready for review.")
        self.assertTrue(any("objective" in p for p in body["errors"]["checklist"]))
        self.assertTrue(any("module" in p for p in body["errors"]["checklist"]))

    def test_submit_publishes_directly_when_approval_is_off(self):
        ps = PlatformSettings.load()
        ps.course_approval_required = False
        ps.save()
        self.assertEqual(self.act(self.amina, "submit").json()["status"], "published")
        self.assertEqual(self.public_status(), 200)

    def test_delete_rules(self):
        published = self.make_course(self.amina, "Published Course", status="published")
        self.assertEqual(self.call(self.client_for(self.amina), "delete", f"/courses/{published.pk}/").status_code, 409)
        self.assertEqual(self.call(self.client_for(self.amina), "delete", f"/courses/{self.course.pk}/").status_code, 204)
        self.assertFalse(Course.objects.filter(pk=self.course.pk).exists())
        self.assertFalse(Lesson.objects.filter(module__course_id=self.course.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action="course.deleted", target_id=str(self.course.pk)).exists())


# --- Curriculum ------------------------------------------------------------------------------------------------------------

class CurriculumTests(ManageFixture):
    def test_put_creates_updates_reorders_and_deletes(self):
        m1, m2 = self.course.modules.order_by("order")
        l11, l12 = m1.lessons.order_by("order")
        payload = {"modules": [
            {"id": m2.pk, "title": "Now first", "lessons": [
                {"id": l12.pk, "title": "Moved lesson", "type": "reading", "duration": "8 min", "isPreview": True}]},
            {"title": "Brand new module", "lessons": [
                {"title": "New quiz", "type": "quiz", "duration": "10 Qs"},
                {"id": l11.pk, "title": "Kept lesson", "type": "video", "duration": "1:30"}]},
        ]}
        response = self.call(self.client_for(self.amina), "put", f"/courses/{self.course.pk}/curriculum/", payload)
        self.assertEqual(response.status_code, 200, response.content)
        outline = [(m["title"], [(l["title"], l["type"], l["duration"], l["isPreview"]) for l in m["lessons"]])
                   for m in response.json()["curriculum"]]
        self.assertEqual(outline, [
            ("Now first", [("Moved lesson", "reading", "8 min", True)]),
            ("Brand new module", [("New quiz", "quiz", "10 Qs", False), ("Kept lesson", "video", "1:30", False)]),
        ])
        self.assertFalse(Module.objects.filter(pk=m1.pk).exists())  # m1 not listed -> deleted
        self.course.refresh_from_db()
        self.assertEqual((self.course.lessons_count, self.course.total_duration_seconds), (3, 480 + 600 + 90))
        self.assertEqual(self.course.content_updated_on, timezone.localdate())

    def test_invalid_put_changes_nothing(self):
        before = self.snapshot()
        bad = {"modules": [{"title": "Ok", "lessons": [{"title": "Bad", "type": "video", "duration": "forever"}]}]}
        self.assertEqual(self.call(self.client_for(self.amina), "put", f"/courses/{self.course.pk}/curriculum/", bad).status_code, 400)
        self.assertEqual(self.snapshot(), before)

    def test_module_and_lesson_endpoints(self):
        client = self.client_for(self.amina)
        module = self.call(client, "post", f"/courses/{self.course.pk}/modules/", {"title": "Third module"}).json()
        self.assertEqual(module["order"], 3)
        lesson = self.call(client, "post", f"/modules/{module['id']}/lessons/",
                           {"title": "First lesson", "type": "video", "duration": "5:00", "isPreview": True,
                            "videoUrl": "https://youtu.be/dQw4w9WgXcQ"}).json()
        self.assertEqual((lesson["order"], lesson["durationSeconds"], lesson["isPreview"]), (1, 300, True))
        moved = self.call(client, "patch", f"/lessons/{self.lesson.pk}/", {"module": module["id"], "duration": "2:00"}).json()
        self.assertEqual((moved["module"], moved["order"], moved["durationSeconds"]), (module["id"], 2, 120))
        ids = list(self.course.modules.order_by("order").values_list("pk", flat=True))
        reordered = self.call(client, "post", f"/courses/{self.course.pk}/modules/reorder/", {"ids": ids[::-1]}).json()
        self.assertEqual([m["id"] for m in reordered], ids[::-1])
        self.assertEqual(self.call(client, "delete", f"/modules/{ids[0]}/").status_code, 204)
        self.assertEqual(sorted(self.course.modules.values_list("order", flat=True)), [1, 2])  # renumbered
        self.course.refresh_from_db()
        self.assertEqual(self.course.lessons_count, Lesson.objects.filter(module__course=self.course).count())


# --- Uploads ------------------------------------------------------------------------------------------------------------------

class ThumbnailUploadTests(ManageFixture):
    def post_thumb(self, name, data, content_type="image/jpeg"):
        return self.call(self.client_for(self.amina), "post", f"/courses/{self.course.pk}/thumbnail/",
                         {"file": upload(name, data, content_type)}, multipart=True)

    def test_valid_jpeg_is_reencoded_without_metadata_and_served_publicly(self):
        original = image_bytes("JPEG", (2400, 1350), exif_gps=True)
        self.assertIn(b"SecretCameraMaker", original)
        response = self.post_thumb("../../evil name.jpg", original)
        self.assertEqual(response.status_code, 200, response.content)
        url = response.json()["thumbnailUrl"]
        self.assertTrue(url.startswith("/media/course-thumbnails/") and url.endswith(".jpg"))
        self.assertNotIn("evil", url)
        served = self.client.get(url)
        self.assertEqual((served.status_code, served["Content-Type"]), (200, "image/jpeg"))
        stored = b"".join(served.streaming_content)
        self.assertNotIn(b"SecretCameraMaker", stored)  # EXIF stripped
        with Image.open(io.BytesIO(stored)) as img:
            self.assertEqual(img.size, (1600, 900))  # resized
            self.assertFalse(img.getexif())

    def test_transparent_png_stays_png(self):
        response = self.post_thumb("t.png", image_bytes("PNG", (640, 360), mode="RGBA"), "image/png")
        self.assertTrue(response.json()["thumbnailUrl"].endswith(".png"))

    def test_rejected_uploads(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        gif = io.BytesIO()
        Image.new("RGB", (640, 360)).save(gif, format="GIF")
        cases = {
            "text renamed to .jpg": ("photo.jpg", b"not an image at all", "image/jpeg"),
            "svg": ("logo.svg", svg, "image/svg+xml"),
            "gif": ("anim.gif", gif.getvalue(), "image/gif"),
            "too small": ("tiny.jpg", image_bytes("JPEG", (100, 60)), "image/jpeg"),
            "too large (6001 px)": ("huge.png", image_bytes("PNG", (6001, 200)), "image/png"),
            "html with image content type": ("x.jpg", b"<html><script>alert(1)</script></html>", "image/jpeg"),
            "empty": ("empty.jpg", b"", "image/jpeg"),
        }
        for label, (name, data, ctype) in cases.items():
            with self.subTest(case=label):
                response = self.post_thumb(name, data, ctype)
                self.assertEqual(response.status_code, 400)
                self.assertIn("file", response.json()["errors"])
        self.course.refresh_from_db()
        self.assertFalse(self.course.thumbnail)

    def test_decompression_bomb_is_rejected_before_decoding(self):
        # A tiny PNG whose header claims 20000 x 20000 pixels.
        import struct
        import zlib

        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        bomb = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 20000, 20000, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(b"\x00" * 100)) + chunk(b"IEND", b""))
        self.assertEqual(self.post_thumb("bomb.png", bomb, "image/png").status_code, 400)

    def test_oversized_file(self):
        self.assertEqual(self.post_thumb("big.jpg", b"\xff\xd8" + b"0" * (5 * 1024 * 1024 + 10)).status_code, 400)

    def test_replace_and_remove_delete_old_files(self):
        first = self.post_thumb("a.jpg", image_bytes()).json()["thumbnailUrl"]
        storage = Course._meta.get_field("thumbnail").storage
        old_name = first.removeprefix("/media/")
        with self.captureOnCommitCallbacks(execute=True):
            self.post_thumb("b.jpg", image_bytes())
        self.assertFalse(storage.exists(old_name))
        self.course.refresh_from_db()
        current = self.course.thumbnail.name
        removed = self.call(self.client_for(self.amina), "delete", f"/courses/{self.course.pk}/thumbnail/")
        self.assertIsNone(removed.json()["thumbnailUrl"])
        self.assertFalse(storage.exists(current))


class ResourceUploadTests(ManageFixture):
    def post_file(self, name, data, title=None, lesson=None):
        payload = {"file": upload(name, data)}
        if title:
            payload["title"] = title
        return self.call(self.client_for(self.amina), "post", f"/lessons/{(lesson or self.lesson).pk}/resources/",
                         payload, multipart=True)

    def test_valid_files_are_stored_privately_with_random_names(self):
        for name, data, kind in [("../../etc/passwd notes.pdf", b"%PDF-1.4 test", "pdf"), ("starter.zip", zip_bytes(), "zip"),
                                 ("solution.html", b"<!DOCTYPE html><p>ok</p>", "html"), ("notes.md", "# Notes ✓".encode(), "other"),
                                 ("diagram.png", image_bytes("PNG", (50, 50)), "other"), ("slides.pptx", zip_bytes("ppt/presentation.xml"), "other")]:
            with self.subTest(name=name):
                response = self.post_file(name, data)
                self.assertEqual(response.status_code, 201, response.content)
                body = response.json()
                self.assertEqual((body["kind"], body["hasFile"], body["url"]), (kind, True, ""))
                resource = LessonResource.objects.get(pk=body["id"])
                self.assertTrue(resource.file.name.startswith("lesson-resources/"))
                self.assertNotIn("passwd", resource.file.name)
                with self.assertRaises(ValueError):
                    resource.file.url  # noqa: B018 (private: no public URL)
                self.assertNotIn("/", body["originalName"])
        self.assertEqual(LessonResource.objects.get(title="passwd_notes.pdf").original_name, "passwd_notes.pdf")

    def test_mismatched_or_dangerous_files_are_rejected(self):
        cases = {"exe": ("setup.exe", b"MZ\x90\x00binary"), "svg": ("x.svg", b"<svg/>"), "fake pdf": ("doc.pdf", b"not a pdf"),
                 "fake zip": ("a.zip", b"PK not really"), "fake docx": ("cv.docx", b"plain text"),
                 "fake png": ("p.png", b"text"), "binary as html": ("x.html", b"<p>\x00\x01binary</p>"),
                 "no extension": ("README", b"text"), "empty": ("e.pdf", b"")}
        for label, (name, data) in cases.items():
            with self.subTest(case=label):
                response = self.post_file(name, data)
                self.assertEqual(response.status_code, 400)
        self.assertFalse(LessonResource.objects.filter(lesson=self.lesson).exists())

    def test_size_and_count_limits(self):
        self.assertEqual(self.post_file("big.pdf", b"%PDF-" + b"0" * (25 * 1024 * 1024)).status_code, 400)
        for i in range(20):
            LessonResource.objects.create(lesson=self.lesson, title=f"L{i}", kind="link", url="https://example.com")
        self.assertEqual(self.post_file("one-more.pdf", b"%PDF-1.4").status_code, 400)

    def test_links_must_be_https(self):
        client = self.client_for(self.amina)
        for url, expected in (("https://developer.mozilla.org/x", 201), ("http://insecure.example", 400),
                              ("javascript:alert(1)", 400), ("ftp://files.example/x", 400)):
            with self.subTest(url=url):
                response = self.call(client, "post", f"/lessons/{self.lesson.pk}/resources/", {"title": url[:20], "url": url})
                self.assertEqual(response.status_code, expected)

    def test_deleting_a_resource_or_its_lesson_removes_the_file(self):
        first = LessonResource.objects.get(pk=self.post_file("a.pdf", b"%PDF-1.4").json()["id"])
        second = LessonResource.objects.get(pk=self.post_file("b.pdf", b"%PDF-1.4", title="Second").json()["id"])
        storage = first.file.storage
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.call(self.client_for(self.amina), "delete", f"/resources/{first.pk}/").status_code, 204)
        self.assertFalse(storage.exists(first.file.name))
        with self.captureOnCommitCallbacks(execute=True):
            self.call(self.client_for(self.amina), "delete", f"/lessons/{self.lesson.pk}/")
        self.assertFalse(storage.exists(second.file.name))

    def test_materials_never_reach_public_responses(self):
        self.post_file("secret-notes.pdf", b"%PDF-1.4 secret", title="Secret Material Title")
        self.course.status, self.course.published_at = "published", timezone.now()
        self.course.save()
        public = self.client.get(f"/api/v1/courses/{self.course.pk}/").content
        self.assertNotIn(b"Secret Material Title", public)
        self.assertNotIn(b"lesson-resources", public)


# --- Duplicate --------------------------------------------------------------------------------------------------------------

class DuplicateTests(ManageFixture):
    def test_deep_copy_with_independent_files(self):
        client = self.client_for(self.amina)
        res = LessonResource.objects.get(pk=self.call(client, "post", f"/lessons/{self.lesson.pk}/resources/",
                                                      {"file": upload("a.pdf", b"%PDF-1.4 x")}, multipart=True).json()["id"])
        self.call(client, "post", f"/courses/{self.course.pk}/thumbnail/", {"file": upload("t.jpg", image_bytes())}, multipart=True)
        Course.objects.filter(pk=self.course.pk).update(status="published", published_at=timezone.now(), is_featured=True)
        response = self.call(client, "post", f"/courses/{self.course.pk}/duplicate/")
        self.assertEqual(response.status_code, 201)
        clone = Course.objects.get(pk=response.json()["id"])
        self.assertEqual((clone.title, clone.status, clone.is_featured, clone.instructor),
                         ("Amina's Web Course (Copy)", "draft", False, self.amina))
        self.assertEqual(clone.lessons_count, 4)
        clone_res = LessonResource.objects.get(lesson__module__course=clone)
        self.assertNotEqual(clone_res.file.name, res.file.name)
        self.assertNotEqual(clone.thumbnail.name, Course.objects.get(pk=self.course.pk).thumbnail.name)
        with self.captureOnCommitCallbacks(execute=True):
            res.delete()
        self.assertTrue(clone_res.file.storage.exists(clone_res.file.name))  # the copy keeps its own file


class AuditTriggerGuardTests(TestCase):
    def test_append_only_triggers_exist_after_all_migrations(self):
        """A future migration that rebuilds core_auditlog on SQLite would silently drop the triggers."""
        from django.db import connection

        if connection.vendor != "sqlite":
            self.skipTest("SQLite-specific check")
        with connection.cursor() as cursor:
            cursor.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='core_auditlog'")
            names = {row[0] for row in cursor.fetchall()}
        self.assertEqual(names, {"core_auditlog_no_update", "core_auditlog_no_delete"})
