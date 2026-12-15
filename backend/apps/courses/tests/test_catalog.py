"""Phase 4: course catalog — models & constraints, counters, visibility, public API, filters,
write protection for every role, ownership rule, and the demo-data safety guard."""
import json
import os
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from apps.accounts.tests.test_auth_api import PASSWORD, BrowserClient
from apps.core.models import Testimonial
from apps.courses.models import Category, Course, Lesson, LessonResource, Module
from apps.courses.permissions import IsCourseOwnerOrPlatformAdmin, can_manage_course
from apps.courses.services import parse_duration_label

User = get_user_model()
API = "/api/v1"


class CatalogFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.amina = User.objects.create_user("amina@edunova.so", PASSWORD, first_name="Dr. Amina", last_name="Yusuf",
                                             role="instructor")
        cls.amina.instructor_profile.headline = "Senior Software Engineer"
        cls.amina.instructor_profile.save()
        cls.farah = User.objects.create_user("farah@edunova.so", PASSWORD, first_name="Mohamed", last_name="Farah",
                                             role="instructor")
        cls.pending_instructor = User.objects.create_user("yusuf@mail.so", PASSWORD, role="instructor", status="pending")
        cls.student = User.objects.create_user("student@edunova.so", PASSWORD, first_name="Abdirahman", last_name="Ali")
        cls.admin = User.objects.create_user("khadar@edunova.so", PASSWORD, role="admin")
        User.objects.update(email_verified=True)  # fixture users are existing, confirmed accounts (U127)
        for u in (cls.amina, cls.farah, cls.pending_instructor, cls.student, cls.admin,):
            u.refresh_from_db()  # the in-memory objects too (a later .save() must not undo it)
        cls.web = Category.objects.create(slug="web", name="Web Development", icon="bi-code-slash", color="c-blue", order=0)
        cls.data = Category.objects.create(slug="data", name="Data Science", icon="bi-bar-chart-line", color="c-indigo", order=1)
        now = timezone.now()

        def course(title, **kw):
            defaults = dict(instructor=cls.amina, category=cls.web, subtitle=f"{title} short description", level="Beginner",
                            status="published", published_at=now)
            defaults.update(kw)
            return Course.objects.create(title=title, **defaults)

        cls.bootcamp = course("Web Bootcamp", is_featured=True, published_at=now - timedelta(days=30))
        cls.js = course("JavaScript Async", level="Advanced", published_at=now - timedelta(days=5))
        cls.python = course("Python Data Analysis", instructor=cls.farah, category=cls.data, level="Intermediate",
                            published_at=now - timedelta(days=1))
        cls.draft = course("Secret Draft Course", status="draft", published_at=None)
        Course.objects.filter(pk=cls.bootcamp.pk).update(students_count=500, rating_avg=4.9, rating_count=10)
        Course.objects.filter(pk=cls.js.pk).update(students_count=100, rating_avg=4.5, rating_count=3)
        module = Module.objects.create(course=cls.bootcamp, title="Getting Started", order=1)
        cls.preview = Lesson.objects.create(module=module, title="Welcome", type="video", duration_label="4:12",
                                            is_preview=True, order=1)
        cls.locked = Lesson.objects.create(module=module, title="Flexbox", type="video", duration_label="21:15", order=2,
                                           video_url="https://videos.example/locked-secret.mp4",
                                           body="LOCKED-LESSON-BODY", key_takeaways=["LOCKED-TAKEAWAY"])
        Lesson.objects.create(module=module, title="Quiz", type="quiz", duration_label="10 Qs", order=3)
        LessonResource.objects.create(lesson=cls.locked, title="MDN", kind="link", url="https://developer.mozilla.org/secret-res")
        Testimonial.objects.create(name="Fartun", role_text="Student", text="Great", rating=5)
        Testimonial.objects.create(name="Hidden", role_text="Student", text="Unpublished", rating=4, is_published=False)

    def setUp(self):
        cache.clear()

    def get(self, path, client=None, **params):
        return (client or self.client).get(f"{API}{path}", params)

    def client_for(self, user):
        client = BrowserClient()
        self.assertEqual(client.login_api(user.email).status_code, 200)
        return client


# --- Models, constraints, counters -------------------------------------------------------------------------

class ModelIntegrityTests(CatalogFixture):
    def assert_db_rejects(self, model, pk, **values):
        with self.assertRaises(IntegrityError), transaction.atomic():
            model.objects.filter(pk=pk).update(**values)

    def test_course_constraints(self):
        pk = self.bootcamp.pk
        self.assert_db_rejects(Course, pk, status="deleted")
        self.assert_db_rejects(Course, pk, level="Expert")
        self.assert_db_rejects(Course, pk, color="c-pink")
        self.assert_db_rejects(Course, pk, published_at=None)  # published needs a date
        self.assert_db_rejects(Course, self.draft.pk, is_featured=True)  # only published can be featured
        self.assert_db_rejects(Course, pk, rating_avg=5.5)

    def test_unique_ordering_and_resource_rules(self):
        module = self.bootcamp.modules.get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Module.objects.create(course=self.bootcamp, title="Dup", order=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Lesson.objects.create(module=module, title="Dup", order=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            LessonResource.objects.create(lesson=self.locked, title="Neither", kind="other")  # no file, no url
        self.assert_db_rejects(Category, self.web.pk, color="c-pink")

    def test_protected_deletes(self):
        with self.assertRaises(ProtectedError):
            self.web.delete()  # category still has courses
        with self.assertRaises(ProtectedError):
            self.amina.delete()  # instructor still owns courses

    def test_validation_rules(self):
        bad = Course(instructor=self.student, category=self.web, title="T", subtitle="S", objectives="not a list",
                     icon="fa-star", status="draft", is_featured=True)
        with self.assertRaises(ValidationError) as ctx:
            bad.full_clean()
        self.assertTrue({"instructor", "objectives", "icon"} <= set(ctx.exception.message_dict))

    def test_slug_is_generated_and_unique(self):
        twin = Course.objects.create(title="Web Bootcamp", instructor=self.amina, category=self.web, subtitle="x")
        self.assertEqual(self.bootcamp.slug, "web-bootcamp")
        self.assertEqual(twin.slug, "web-bootcamp-2")

    def test_counters_follow_the_real_lessons(self):
        self.bootcamp.refresh_from_db()
        self.assertEqual(self.bootcamp.lessons_count, 3)
        self.assertEqual(self.bootcamp.total_duration_seconds, 252 + 1275 + 600)
        self.locked.delete()
        self.bootcamp.refresh_from_db()
        self.assertEqual(self.bootcamp.lessons_count, 2)
        self.bootcamp.modules.get().delete()
        self.bootcamp.refresh_from_db()
        self.assertEqual((self.bootcamp.lessons_count, self.bootcamp.total_duration_seconds), (0, 0))

    def test_duration_labels(self):
        cases = {"12:30": 750, "4:12": 252, "8 min": 480, "10 Qs": 600, "Project": 0, "": 0, "soon": 0}
        for label, seconds in cases.items():
            with self.subTest(label=label):
                self.assertEqual(parse_duration_label(label), seconds)


class VisibilityTests(CatalogFixture):
    def test_visible_to(self):
        def ids(user):
            return set(Course.objects.visible_to(user).values_list("pk", flat=True))

        published = {self.bootcamp.pk, self.js.pk, self.python.pk}
        from django.contrib.auth.models import AnonymousUser

        self.assertEqual(ids(AnonymousUser()), published)
        self.assertEqual(ids(self.student), published)
        self.assertEqual(ids(self.farah), published)  # someone else's draft stays hidden
        self.assertEqual(ids(self.amina), published | {self.draft.pk})  # own draft visible
        self.assertEqual(ids(self.admin), published | {self.draft.pk})
        self.assertEqual(ids(self.pending_instructor), published)


# --- Public API ------------------------------------------------------------------------------------------------

class CatalogApiTests(CatalogFixture):
    def test_categories_count_published_courses_only(self):
        body = self.get("/categories/").json()
        self.assertEqual([(c["id"], c["courses"]) for c in body], [("web", 2), ("data", 1)])
        self.assertEqual(set(body[0]), {"id", "name", "nameSo", "icon", "color", "courses"})

    def test_course_list_matches_frontend_card_shape(self):
        body = self.get("/courses/").json()
        self.assertEqual(body["count"], 3)
        card = next(c for c in body["results"] if c["id"] == self.bootcamp.pk)
        for key in ("id", "title", "description", "category", "level", "instructor", "instructorInfo", "hours", "lessons",
                    "rating", "reviews", "students", "color", "icon", "featured", "updated"):
            self.assertIn(key, card)
        self.assertNotIn("price", card)  # U137: every course is free
        self.assertEqual((card["category"], card["rating"], card["lessons"]), ("web", 4.9, 3))
        self.assertEqual(card["instructorInfo"]["name"], "Dr. Amina Yusuf")
        self.assertEqual(card["instructorInfo"]["title"], "Senior Software Engineer")
        self.assertNotIn("Secret Draft Course", json.dumps(body))

    def test_unrated_course_reports_null_rating(self):
        card = next(c for c in self.get("/courses/").json()["results"] if c["id"] == self.python.pk)
        self.assertIsNone(card["rating"])

    def test_filters(self):
        def ids(**params):
            return {c["id"] for c in self.get("/courses/", **params).json()["results"]}

        b, j, p = self.bootcamp.pk, self.js.pk, self.python.pk
        self.assertEqual(ids(category="data"), {p})
        self.assertEqual(ids(category="web,data"), {b, j, p})
        self.assertEqual({c["id"] for c in self.client.get(f"{API}/courses/?category=web&category=data").json()["results"]}, {b, j, p})
        self.assertEqual(ids(level="Advanced"), {j})
        self.assertEqual({c["id"] for c in self.client.get(f"{API}/courses/?level=Advanced&level=Intermediate").json()["results"]}, {j, p})
        self.assertEqual(ids(price="paid"), {b, j, p})  # U137: no price filter; an old link just shows everything
        self.assertEqual(ids(minRating="4.8"), {b})
        self.assertEqual(ids(featured="true"), {b})
        self.assertEqual(ids(instructor=self.farah.pk), {p})

    def test_search_by_title_instructor_and_category(self):
        def ids(q):
            return {c["id"] for c in self.get("/courses/", search=q).json()["results"]}

        self.assertEqual(ids("javascript"), {self.js.pk})
        self.assertEqual(ids("farah"), {self.python.pk})
        self.assertEqual(ids("data science"), {self.python.pk})
        self.assertEqual(ids("secret draft"), set())

    def test_sorting(self):
        def order(sort):
            return [c["id"] for c in self.get("/courses/", sort=sort).json()["results"]]

        b, j, p = self.bootcamp.pk, self.js.pk, self.python.pk
        self.assertEqual(order("popular"), [b, j, p])
        self.assertEqual(order("rating"), [b, j, p])  # unrated last
        self.assertEqual(order("newest"), [p, j, b])
        for gone in ("price-asc", "price-desc"):  # U137: no prices, so no price sorting
            self.assertEqual(self.get("/courses/", sort=gone).status_code, 400)
        self.assertEqual([c["id"] for c in self.get("/courses/").json()["results"]], [b, j, p])  # default = popular

    def test_pagination(self):
        page1 = self.get("/courses/", pageSize=2).json()
        self.assertEqual((page1["count"], len(page1["results"])), (3, 2))
        self.assertIsNotNone(page1["next"])
        self.assertEqual(len(self.get("/courses/", pageSize=2, page=2).json()["results"]), 1)
        self.assertEqual(self.get("/courses/", page=99).status_code, 404)
        self.assertEqual(len(self.get("/courses/", pageSize=1000).json()["results"]), 3)  # capped at 50

    def test_invalid_filter_values_are_rejected(self):
        for params in ({"level": "Expert"}, {"sort": "random"}, {"minRating": "9"}, {"instructor": "x"}):
            with self.subTest(params=params):
                response = self.get("/courses/", **params)
                self.assertEqual(response.status_code, 400)
                self.assertIn("errors", response.json())

    def test_course_detail_has_outline_but_never_lesson_content(self):
        response = self.get(f"/courses/{self.bootcamp.pk}/")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        lessons = body["curriculum"][0]["lessons"]
        self.assertEqual([(lesson["title"], lesson["isPreview"]) for lesson in lessons],
                         [("Welcome", True), ("Flexbox", False), ("Quiz", False)])
        self.assertEqual(set(lessons[0]), {"id", "title", "type", "duration", "isPreview"})
        dump = json.dumps(body)
        for secret in ("locked-secret.mp4", "LOCKED-LESSON-BODY", "LOCKED-TAKEAWAY", "secret-res"):
            self.assertNotIn(secret, dump)
        self.assertEqual((body["quizzes"], body["previewLessons"]), (1, 1))
        self.assertEqual(body["instructorInfo"]["courses"], 2)
        self.assertIsNone(body["status"])  # workflow status is not public

    def test_drafts_are_404_except_for_owner_and_admin(self):
        url = f"/courses/{self.draft.pk}/"
        self.assertEqual(self.get(url).status_code, 404)
        self.assertEqual(self.get(url, client=self.client_for(self.student)).status_code, 404)
        self.assertEqual(self.get(url, client=self.client_for(self.farah)).status_code, 404)
        owner = self.get(url, client=self.client_for(self.amina))
        self.assertEqual((owner.status_code, owner.json()["status"]), (200, "draft"))
        self.assertEqual(self.get(url, client=self.client_for(self.admin)).json()["status"], "draft")
        self.assertEqual(self.get("/courses/999999/").status_code, 404)

    def test_related_courses(self):
        body = self.get(f"/courses/{self.bootcamp.pk}/related/").json()
        ids = [c["id"] for c in body]
        self.assertNotIn(self.bootcamp.pk, ids)
        self.assertNotIn(self.draft.pk, ids)
        self.assertLessEqual(len(ids), 3)
        self.assertEqual(set(ids), {self.js.pk, self.python.pk})
        self.assertEqual(self.get(f"/courses/{self.draft.pk}/related/").status_code, 404)

    def test_instructors(self):
        body = self.get("/instructors/").json()
        self.assertEqual([i["name"] for i in body], ["Dr. Amina Yusuf", "Mohamed Farah"])  # most students first
        self.assertEqual((body[0]["courses"], body[0]["students"], body[0]["title"]), (2, 600, "Senior Software Engineer"))
        self.assertEqual(len(self.get("/instructors/", top=1).json()), 1)
        self.assertNotIn("yusuf@mail.so", json.dumps(body))  # pending instructor not listed; emails never exposed
        self.assertNotIn("@", json.dumps(body))
        self.assertEqual(self.get("/instructors/", top=0).status_code, 400)
        self.assertEqual(self.get("/instructors/", top="x").status_code, 400)

    def test_testimonials_and_stats(self):
        self.assertEqual([t["name"] for t in self.get("/testimonials/").json()], ["Fartun"])
        self.assertEqual(self.get("/stats/public/").json(), {"students": 1, "courses": 3, "instructors": 2, "categories": 2,
                                                            # bootcamp was published 30 days ago: outside the window
                                                            "newCoursesThisMonth": 2, "freeCourses": 3})  # U137: all free

    def test_public_endpoints_need_no_login_and_expose_no_emails(self):
        for path in ("/categories/", "/courses/", f"/courses/{self.bootcamp.pk}/", f"/courses/{self.bootcamp.pk}/related/",
                     "/instructors/", "/testimonials/", "/stats/public/"):
            with self.subTest(path=path):
                response = self.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn(b"@edunova.so", response.content)


# --- Write protection ------------------------------------------------------------------------------------------

class WriteProtectionTests(CatalogFixture):
    """Nobody can modify catalog data through the Phase 4 API; Django admin is closed to students/instructors."""

    def snapshot(self):
        return (list(Course.objects.order_by("pk").values()), list(Category.objects.order_by("pk").values()),
                list(Lesson.objects.order_by("pk").values()))

    def test_no_write_methods_for_any_role(self):
        before = self.snapshot()
        paths = ["/categories/", "/courses/", f"/courses/{self.bootcamp.pk}/", f"/courses/{self.draft.pk}/",
                 f"/courses/{self.bootcamp.pk}/related/", "/instructors/", "/testimonials/", "/stats/public/"]
        clients = {"anonymous": BrowserClient(), "student": self.client_for(self.student),
                   "owner instructor": self.client_for(self.amina), "other instructor": self.client_for(self.farah),
                   "LMS admin": self.client_for(self.admin)}
        clients["anonymous"].boot()
        payload = json.dumps({"title": "Hacked", "status": "published"})
        for who, client in clients.items():
            headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
            for path in paths:
                for method in ("post", "put", "patch", "delete"):
                    with self.subTest(who=who, method=method, path=path):
                        response = getattr(client, method)(f"{API}{path}", payload, content_type="application/json",
                                                           headers=headers)
                        self.assertIn(response.status_code, (404, 405))
        self.assertEqual(self.snapshot(), before)

    def test_students_and_instructors_cannot_use_django_admin(self):
        for user in (self.student, self.amina):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get("/django-admin/courses/course/")
                self.assertEqual(response.status_code, 302)
                self.assertIn("/django-admin/login/", response["Location"])


class OwnershipPermissionTests(CatalogFixture):
    """The rule every course write endpoint will use from Phase 6 on."""

    def test_can_manage_course(self):
        suspended = User.objects.create_user("gone@edunova.so", PASSWORD, role="instructor", status="suspended")
        Course.objects.filter(pk=self.draft.pk).update(instructor=suspended)
        self.draft.refresh_from_db()
        cases = [(self.amina, self.bootcamp, True), (self.farah, self.bootcamp, False), (self.student, self.bootcamp, False),
                 (self.admin, self.bootcamp, True), (self.pending_instructor, self.bootcamp, False),
                 (suspended, self.draft, False)]
        for user, course, expected in cases:
            with self.subTest(user=user.email):
                self.assertEqual(can_manage_course(user, course), expected)

    def test_permission_class_for_course_and_child_objects(self):
        permission, factory = IsCourseOwnerOrPlatformAdmin(), APIRequestFactory()
        module, lesson = self.bootcamp.modules.get(), self.locked
        for obj in (self.bootcamp, module, lesson):
            for user, expected in ((self.amina, True), (self.farah, False), (self.student, False), (self.admin, True)):
                with self.subTest(obj=type(obj).__name__, user=user.email):
                    request = factory.patch("/")
                    request.user = user
                    self.assertEqual(permission.has_object_permission(request, None, obj), expected)
            request = factory.get("/")
            request.user = self.student
            self.assertTrue(permission.has_object_permission(request, None, obj))  # reads decided by visibility


# --- Demo data -----------------------------------------------------------------------------------------------------

class DemoSeedTests(TestCase):
    def test_refuses_outside_the_demo_database(self):
        with override_settings(IS_DEMO_DATABASE=False), self.assertRaises(CommandError) as ctx:
            call_command("seed_demo", stdout=StringIO())
        self.assertIn("not the demo database", str(ctx.exception))
        self.assertEqual(User.objects.count(), 0)

    def test_refuses_when_the_open_database_is_the_real_one(self):
        from django.conf import settings

        with mock.patch.dict(connection.settings_dict, {"NAME": str(settings.REAL_DATABASE_PATH)}), \
                self.assertRaises(CommandError) as ctx:
            call_command("seed_demo", stdout=StringIO())
        self.assertIn("real database", str(ctx.exception))
        self.assertEqual(Course.objects.count(), 0)

    def test_rejects_weak_demo_password(self):
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "password"}), self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())

    def test_seeds_prototype_data_idempotently(self):
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "Demo-Str0ng-Passw0rd!"}):
            call_command("seed_demo", stdout=StringIO())
            counts = (User.objects.count(), Category.objects.count(), Course.objects.count(), Module.objects.count(),
                      Lesson.objects.count(), LessonResource.objects.count(), Testimonial.objects.count())
            call_command("seed_demo", stdout=StringIO())
        # Phase 4: 14 published courses (56 modules, 237 lessons); Phase 6 adds 4 workflow-state courses
        # (1 draft + 3 pending; 8 modules, 36 lessons).
        self.assertEqual(counts, (17, 8, 18, 64, 273, 4, 3))
        self.assertEqual(counts, (User.objects.count(), Category.objects.count(), Course.objects.count(),
                                  Module.objects.count(), Lesson.objects.count(), LessonResource.objects.count(),
                                  Testimonial.objects.count()))
        bootcamp = Course.objects.get(pk=1)  # prototype ids kept
        self.assertEqual((bootcamp.title[:28], bootcamp.lessons_count, bootcamp.instructor.email),
                         ("Complete Web Development Boo", 16, "amina.yusuf@edunova.so"))
        self.assertFalse(hasattr(Course.objects.get(pk=3), "price"))  # U137: no prices in the demo data either
        self.assertEqual(set(Course.objects.filter(is_featured=True).values_list("pk", flat=True)), {1, 2, 3, 4, 6})
        self.assertTrue(User.objects.get(email="student@edunova.so").check_password("Demo-Str0ng-Passw0rd!"))
        self.assertEqual(User.objects.get(email="yusuf.w@mail.so").status, "pending")
        self.assertEqual(User.objects.get(email="ahmed.abdi@mail.so").status, "suspended")
        admin = User.objects.get(email="admin@edunova.so")
        self.assertEqual((admin.role, admin.is_staff, admin.is_superuser), ("admin", True, True))

    def test_seeded_files_are_private(self):
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "Demo-Str0ng-Passw0rd!"}):
            call_command("seed_demo", stdout=StringIO())
        files = LessonResource.objects.exclude(file="")
        self.assertEqual(files.count(), 3)
        for resource in files:
            with self.subTest(resource=resource.title):
                with self.assertRaises(ValueError):
                    resource.file.url  # noqa: B018  (private: no public URL exists)
                self.assertGreater(len(resource.file.read()), 0)
                self.assertTrue(resource.file.name.startswith("lesson-resources/"))
                self.assertNotIn(resource.title.split(".")[0].lower(), resource.file.name)  # random file names
