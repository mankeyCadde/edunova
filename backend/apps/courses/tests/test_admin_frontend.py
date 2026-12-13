"""Phase 11: the admin pages (js/pages/admin.js, admin/*.html) and the API they read.

* Contract: every field admin.js reads exists in the real responses (users, summary, applications,
  queue, review, categories, settings, audit log), in camelCase as the browser receives it.
* Regression guards on the frontend source: admin pages no longer use the prototype sample data
  (reports stay prototype until Phase 13), the API helpers point at existing routes, the select options
  match the server's choices, and the new audit-log page is in the admin sidebar.
(Behaviour in a real browser is covered by tools/browser/admin_e2e.mjs.)
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import Resolver404, resolve

from apps.core.models import PlatformSettings
from apps.courses.models import CourseReviewDecision

from .test_revisions import RevisionFixture

FRONTEND = Path(settings.FRONTEND_DIR)
ADMIN_JS = (FRONTEND / "js/pages/admin.js").read_text()

USER_ROW = {"id", "name", "email", "role", "roleLabel", "status", "color", "courses", "joined", "isMe"}
SUMMARY = {"all", "student", "instructor", "admin", "pendingInstructors"}
APPLICATION = {"id", "name", "email", "color", "appliedAt", "headline", "expertise", "yearsExperience"}
QUEUE_ITEM = {"kind", "courseId", "revisionId", "title", "instructor", "category", "lessons", "submittedAt", "changes",
              "thumbnailUrl", "color", "icon"}
REVIEW_COURSE = {"kind", "title", "subtitle", "description", "objectives", "requirements", "level", "price",
                 "instructor", "category", "curriculum"}
REVIEW_REVISION = REVIEW_COURSE | {"revisionId", "fields", "conflicts"}
CATEGORY = {"id", "name", "nameSo", "icon", "courses"}
AUDIT_ROW = {"createdAt", "actorEmail", "actorRole", "action", "targetRepr", "targetType", "targetId", "outcome",
             "ipAddress", "userAgent", "metadata"}
SETTINGS = {"siteName", "supportEmail", "defaultLanguage", "timezone", "currency", "seoDescription",
            "allowStudentSignups", "instructorApprovalRequired", "courseApprovalRequired", "autoIssueCertificates",
            "qaEnabled", "loginLockoutEnabled", "defaultPassMark", "latePenaltyPercent", "minPasswordLength",
            "allowedEmailDomains", "sessionTimeoutMinutes", "smtpHost", "smtpPort", "smtpUsername", "smtpFromName",
            "maintenanceMode"}
MANAGE_ROW = {"id", "title", "status", "category", "categoryName", "level", "color", "icon", "thumbnailUrl", "students",
              "rating", "featured", "instructorInfo", "revision"}


class AdminPagesContractTests(RevisionFixture):
    def get(self, path):
        response = self.adm.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.json()

    def test_fields_admin_js_reads_exist(self):
        from django.contrib.auth import get_user_model

        get_user_model().objects.create_user("applicant@example.com", "x" * 12, first_name="Ali", last_name="Omar",
                                             role="instructor", status="pending")
        self.course.title = "Amina's Published Course"
        self.call(self.inst, "patch", f"/courses/{self.course.pk}/", {"title": "A Completely New Title For Review"})
        self.assertEqual(self.submit().status_code, 200)
        pending_course = self.make_course(self.amina, "New Course In Review", status="pending")

        users = self.get("/api/v1/admin/users/?pageSize=5&ordering=-joined")
        self.assertLessEqual(USER_ROW, set(users["results"][0]))
        self.assertLessEqual({"count", "next", "results"}, set(users))
        self.assertEqual(set(self.get("/api/v1/admin/users/summary/")), SUMMARY)
        self.assertLessEqual(APPLICATION, set(self.get("/api/v1/admin/instructor-applications/")[0]))

        queue = self.get("/api/v1/admin/courses/queue/")
        self.assertEqual({i["kind"] for i in queue}, {"course", "revision"})
        for item in queue:
            self.assertLessEqual(QUEUE_ITEM, set(item))
        self.assertEqual(set(self.get("/api/v1/admin/courses/queue/summary/")), {"count"})
        self.assertLessEqual(REVIEW_COURSE, set(self.get(f"/api/v1/admin/courses/{pending_course.pk}/review/")))
        review = self.get(f"/api/v1/admin/courses/{self.course.pk}/review/")
        self.assertLessEqual(REVIEW_REVISION, set(review))
        self.assertLessEqual({"field", "label", "before", "after"}, set(review["fields"][0]))

        self.assertLessEqual(CATEGORY, set(self.get("/api/v1/admin/categories/")[0]))
        self.assertLessEqual(SETTINGS, set(self.get("/api/v1/admin/settings/")))
        self.assertLessEqual(AUDIT_ROW, set(self.get("/api/v1/admin/audit-log/?pageSize=5")["results"][0]))
        rows = self.get("/api/v1/manage/courses/?pageSize=100")["results"]
        self.assertLessEqual(MANAGE_ROW, set(rows[0]))
        live = next(r for r in rows if r["id"] == self.course.pk)
        self.assertEqual(live["revision"]["status"], "pending")

    def test_settings_keys_are_the_ones_admin_js_sends(self):
        for key in SETTINGS:
            self.assertIn(key, ADMIN_JS, key)


class AdminFrontendGuardTests(SimpleTestCase):
    def test_admin_pages_no_longer_use_prototype_people_or_queue(self):
        main = (FRONTEND / "js/main.js").read_text()
        self.assertNotIn("LMS.data.users", main)
        self.assertNotIn("LMS.data.pendingCourses", ADMIN_JS)
        self.assertNotIn("LMS.data.users", ADMIN_JS)
        # Only the reports page (Phase 13) still reads the sample data.
        reports = ADMIN_JS[ADMIN_JS.index("function reports()"):ADMIN_JS.index("function settings()")]
        self.assertEqual(ADMIN_JS.count("LMS.data."), reports.count("LMS.data."))

    def test_api_helpers_point_at_existing_routes(self):
        main = (FRONTEND / "js/main.js").read_text()
        block = main[main.index("// Administration (Phase 11)"):main.index("login: (")]
        paths = re.findall(r"`(/(?:admin|manage)/[^`?]*)", block) + re.findall(r"'(/admin/[^']*)'", block)
        self.assertGreaterEqual(len(paths), 18)
        for path in paths:
            concrete = re.sub(r"\$\{[^}]*decision\}", "approve", path)
            concrete = re.sub(r"\$\{[^}]*\}", "1", concrete)
            with self.subTest(path=path):
                try:
                    resolve(f"/api/v1{concrete}")
                except Resolver404:
                    self.fail(f"{path} has no route")

    def test_select_options_match_the_server_choices(self):
        page = (FRONTEND / "admin/settings.html").read_text()
        tz = re.search(r'id="sTz">(.*?)</select>', page).group(1)
        self.assertEqual(re.findall(r"<option[^>]*>([^<]+)</option>", tz), [label for _, label in PlatformSettings.TimeZone.choices])
        cur = re.search(r'id="sCurrency">(.*?)</select>', page).group(1)
        self.assertEqual(re.findall(r"<option[^>]*>([^<]+)</option>", cur), [label for _, label in PlatformSettings.Currency.choices])
        timeout = re.search(r'aria-label="Session timeout">(.*?)</select>', page).group(1)
        self.assertEqual(re.findall(r"<option[^>]*>([^<]+)</option>", timeout),
                         [label for _, label in PlatformSettings.SessionTimeout.choices])
        courses = (FRONTEND / "admin/courses.html").read_text()
        reasons = re.search(r'id="rjReason"[^>]*>(.*?)</select>', courses).group(1)
        self.assertEqual(re.findall(r"<option>([^<]+)</option>", reasons), list(CourseReviewDecision.Reason.values))

    def test_audit_log_page_is_in_the_admin_sidebar(self):
        dashboard = (FRONTEND / "js/dashboard.js").read_text()
        self.assertIn("href: 'audit-log.html'", dashboard)
        self.assertIn("'audit-log': auditLog", ADMIN_JS)
        page = (FRONTEND / "admin/audit-log.html").read_text()
        for marker in ('data-page="audit-log"', 'id="auditTable"', 'id="auditSearch"', 'id="auditOutcome"', "js/pages/admin.js"):
            self.assertIn(marker, page)
        # The courses badge is live (no hard-coded count in the nav).
        self.assertIn("label: 'Courses & Categories', badge: 'live'", dashboard)

    def test_admin_js_escapes_server_text(self):
        # Every interpolated name/email/title/message goes through LMS.esc (spot-check the risky fields).
        for field in ("u.name", "u.email", "c.title", "r.title", "r.actorEmail", "c.name"):
            for m in re.finditer(r"\$\{" + re.escape(field) + r"\}", ADMIN_JS):
                self.fail(f"unescaped ${{{field}}} at offset {m.start()}")

    def test_forgot_password_page_prefills_the_invited_email(self):
        auth = (FRONTEND / "js/pages/auth.js").read_text()
        self.assertIn("new URLSearchParams(location.search).get('email')", auth)
