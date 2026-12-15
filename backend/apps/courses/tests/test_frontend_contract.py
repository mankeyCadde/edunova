"""Phase 5: the connected public pages and the API they read.

* Contract: every field js/pages/{home,catalog,course-details}.js and the shared card helpers read
  exists in the API responses (a backend change that would break a page fails here).
* Regression guards on the frontend source: the connected pages never fall back to the prototype
  sample data, and the shared helpers escape API text.
(Behaviour in a real browser is covered by tools/browser/public_pages_e2e.mjs.)
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from apps.accounts.tests.test_auth_api import PASSWORD
from apps.core.models import Testimonial
from apps.courses.models import Category, Course, Lesson, Module

FRONTEND = Path(settings.FRONTEND_DIR)
CONNECTED_PAGES = ["js/pages/home.js", "js/pages/catalog.js", "js/pages/course-details.js"]

CARD_FIELDS = {"id", "title", "description", "category", "categoryName", "level", "instructor", "instructorInfo",
               "hours", "lessons", "rating", "reviews", "students", "color", "icon", "featured", "updated"}
DETAIL_FIELDS = CARD_FIELDS | {"longDescription", "language", "objectives", "requirements", "curriculum", "quizzes",
                               "previewLessons", "status"}
INSTRUCTOR_FIELDS = {"name", "title", "color", "bio", "expertise", "courses", "students", "rating"}


class FrontendApiContractTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model

        User = get_user_model()
        inst = User.objects.create_user("amina@edunova.so", PASSWORD, first_name="Amina", last_name="Yusuf",
                                        role="instructor", bio="Teaches the web.")
        web = Category.objects.create(slug="web", name="Web Development", icon="bi-code-slash", color="c-blue")
        cls.course = Course.objects.create(title="Web Bootcamp", subtitle="Short", description="Long\n\nMore", instructor=inst,
                                           category=web, status="published", published_at=timezone.now(),
                                           is_featured=True, objectives=["A"], requirements=["B"])
        Course.objects.create(title="Second Course", subtitle="Short", instructor=inst, category=web,
                              status="published", published_at=timezone.now())  # so "related" has a real card
        module = Module.objects.create(course=cls.course, title="Start", order=1)
        Lesson.objects.create(module=module, title="Welcome", type="video", duration_label="4:12", is_preview=True, order=1)
        Testimonial.objects.create(name="Fartun", role_text="Student", text="Great", rating=5)

    def test_course_card_fields(self):
        for url in ("/api/v1/courses/?sort=newest", "/api/v1/courses/?featured=true&pageSize=4"):
            card = self.client.get(url).json()["results"][0]
            self.assertLessEqual(CARD_FIELDS, set(card), url)
            self.assertLessEqual({"name", "title", "color"}, set(card["instructorInfo"]))
        related = self.client.get(f"/api/v1/courses/{self.course.pk}/related/").json()
        self.assertEqual(len(related), 1)
        self.assertLessEqual(CARD_FIELDS, set(related[0]))

    def test_course_detail_fields(self):
        body = self.client.get(f"/api/v1/courses/{self.course.pk}/").json()
        self.assertLessEqual(DETAIL_FIELDS, set(body))
        self.assertLessEqual(INSTRUCTOR_FIELDS, set(body["instructorInfo"]))
        self.assertLessEqual({"title", "lessons"}, set(body["curriculum"][0]))
        self.assertEqual(set(body["curriculum"][0]["lessons"][0]), {"id", "title", "type", "duration", "isPreview"})

    def test_home_page_fields(self):
        self.assertLessEqual({"id", "name", "icon", "courses"}, set(self.client.get("/api/v1/categories/").json()[0]))
        self.assertLessEqual({"name", "title", "color", "rating", "students", "courses"},
                             set(self.client.get("/api/v1/instructors/?top=4").json()[0]))
        self.assertEqual(set(self.client.get("/api/v1/testimonials/").json()[0]), {"id", "name", "role", "text", "rating"})
        self.assertEqual(set(self.client.get("/api/v1/stats/public/").json()),
                         {"students", "courses", "instructors", "categories", "newCoursesThisMonth", "freeCourses"})

    def test_honest_values_the_pages_display(self):
        card = self.client.get("/api/v1/courses/?featured=true").json()["results"][0]
        self.assertIsNone(card["rating"])          # rendered as "—"
        self.assertEqual((card["students"], card["reviews"]), (0, 0))
        self.assertEqual(card["hours"], round(252 / 3600, 1))  # from the real lesson
        self.assertNotIn("price", card)            # U137: every course is free; the card shows "Free"


class FrontendSourceGuards(SimpleTestCase):
    def read(self, rel):
        return (FRONTEND / rel).read_text(encoding="utf-8")

    def test_connected_pages_never_use_prototype_sample_data(self):
        forbidden = re.compile(r"LMS\.data\.|LMS\.getCourse\(|LMS\.getInstructor\(|LMS\.getCategory\(")
        for rel in CONNECTED_PAGES:
            with self.subTest(page=rel):
                self.assertIsNone(forbidden.search(self.read(rel)), forbidden.search(self.read(rel)))

    def test_connected_pages_call_the_api(self):
        expectations = {
            "js/pages/home.js": ["LMS.api.getCourses(", "LMS.api.getInstructors(", "LMS.api.getTestimonials(", "LMS.api.getPublicStats("],
            "js/pages/catalog.js": ["LMS.api.getCourses("],
            "js/pages/course-details.js": ["LMS.api.getCourse(", "LMS.api.getRelatedCourses("],
        }
        for rel, calls in expectations.items():
            for call in calls:
                with self.subTest(page=rel, call=call):
                    self.assertIn(call, self.read(rel))

    def test_shared_card_helpers_escape_api_text(self):
        main = self.read("js/main.js")
        for needle in ("LMS.esc(c.title)", "LMS.esc(inst.name)", "LMS.esc(catName)", "LMS.esc(LMS.initials(name))",
                       "LMS.ui.ratingText(c.rating)", "LMS.catalog.categories.slice(0, 5)"):
            with self.subTest(needle=needle):
                self.assertIn(needle, main)
        self.assertNotIn("getCourses: () => delay(LMS.data.courses)", main)

    def test_course_details_requirements_list_is_filled_from_the_api(self):
        self.assertIn('id="requirementsList"', self.read("course-details.html"))
        self.assertIn("$('requirementsList')", self.read("js/pages/course-details.js"))


class InstructorPagesSourceGuards(SimpleTestCase):
    """Phase 6: the course builder and the instructor course table use the management API only."""

    def read(self, rel):
        return (FRONTEND / rel).read_text(encoding="utf-8")

    def test_course_builder_uses_the_api_not_prototype_data_or_local_storage(self):
        builder = self.read("js/pages/course-builder.js")
        self.assertIsNone(re.search(r"LMS\.data\.|LMS\.getCourse\(|LMS\.getCategory\(|localStorage", builder))
        for call in ("/courses/", "/curriculum/", "/thumbnail/", "/submit/"):
            self.assertIn(call, builder)

    def test_instructor_course_table_uses_the_api(self):
        source = self.read("js/pages/instructor.js")
        courses_fn = source[source.index("function courses() {"):source.index("/* ---- Students")]
        self.assertIn("/manage/courses/", courses_fn)
        self.assertIsNone(re.search(r"LMS\.data\.|myCourses", courses_fn))

    def test_uploaded_thumbnail_urls_are_pattern_checked_before_use_in_css(self):
        self.assertIn("LMS.ui.thumbImage", self.read("js/main.js"))


class LearningPagesSourceGuards(SimpleTestCase):
    """Phase 7: the student learning pages use the learning API, never prototype data or localStorage."""

    def read(self, rel):
        return (FRONTEND / rel).read_text(encoding="utf-8")

    def section(self, source, start, end):
        return source[source.index(start):source.index(end)]

    def test_learning_page_uses_the_api(self):
        source = self.read("js/pages/learning.js")
        self.assertIsNone(re.search(r"LMS\.data\.|localStorage|el-done|el-notes|el-lesson-bookmarks|Fartun|Bashir", source))
        for call in ("getLearnCourse", "getLesson", "completeLesson", "saveProgress", "addNote", "setLessonBookmark"):
            self.assertIn(call, source)
        # iframes only through the vetted helper; provider messages only from the exact provider frame + origin
        self.assertNotIn("<iframe", source)
        self.assertIn("LMS.ui.videoEmbed", source)
        self.assertIn("e.source !== player.frame.contentWindow || e.origin !== LMS.ui.EMBED_ORIGINS", source)

    def test_student_pages_use_real_enrollments_and_bookmarks(self):
        student = self.read("js/pages/student.js")
        for start, end in (("function myCoursesPage()", "/* ---- Assignments"), ("function bookmarksPage()", "/* ---- Profile")):
            body = self.section(student, start, end)
            self.assertIsNone(re.search(r"LMS\.data\.|localStorage|prototypeEnrollments", body), start)
        main = self.read("js/main.js")
        bookmarks = self.section(main, "/* 7. Bookmarks", "/* 8. Init")
        self.assertNotIn("localStorage", bookmarks)
        self.assertIn("/learn/bookmarks/courses/", bookmarks)
        self.assertNotIn("getEnrollments: () => delay(", main)

    def test_video_embed_helper_accepts_only_approved_provider_urls(self):
        main = self.read("js/main.js")
        self.assertIn(r"youtube-nocookie\.com\/embed\/[A-Za-z0-9_-]{11}", main)
        self.assertIn(r"player\.vimeo\.com\/video\/\d{1,12}", main)
        self.assertIn('referrerpolicy="strict-origin-when-cross-origin" sandbox="allow-scripts allow-same-origin', main)

    def test_course_page_enrolls_through_the_api(self):
        source = self.read("js/pages/course-details.js")
        self.assertIn("LMS.api.enroll(c.id)", source)
        # U137: one click, no purchase confirmation, no price, no gift button
        for gone in ("Simulated purchase", "c.price", "LMS.config.currency", "giftBtn", "Gift course"):
            self.assertNotIn(gone, source)
        self.assertNotIn("Course enrollment is being connected", source)
