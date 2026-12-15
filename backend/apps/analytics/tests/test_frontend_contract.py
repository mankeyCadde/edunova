"""Phase 13 source guards: the dashboard/analytics/report scripts no longer read prototype data or invented
numbers, and every id they use exists in the (otherwise unchanged) pages."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

FRONTEND = Path(settings.FRONTEND_DIR)


def read(rel):
    return (FRONTEND / rel).read_text(encoding="utf-8")


def section(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


class Phase13SourceGuards(SimpleTestCase):
    def test_bar_chart_labels_are_escaped(self):
        """U138: hbars labels are course titles / category names typed by people (stored XSS otherwise)."""
        hbars = section(read("js/dashboard.js"), "hbars(el, rows", "\n  }\n")
        self.assertEqual(hbars.count("${LMS.esc(r.label)}"), 2)
        self.assertNotIn("${r.label}", hbars)

    def test_no_prototype_data_left(self):
        student = read("js/pages/student.js")
        instructor = read("js/pages/instructor.js")
        admin = read("js/pages/admin.js")
        self.assertNotIn("LMS.data", student)
        self.assertNotIn("LMS.data", instructor)
        for fn in ("function dashboard()", "function reports()"):
            body = section(admin, fn, "\n}\n")
            self.assertNotIn("LMS.data", body, fn)
            self.assertIsNone(re.search(r"\[\s*\d{3,}(\s*,\s*\d{3,}){5,}", body), fn)  # no hard-coded series
        self.assertIsNone(re.search(r"ENROLL|usersM|revenueM|Math\.sin", instructor + admin))
        shell = read("js/dashboard.js")
        self.assertNotIn("99.98%", shell)
        self.assertNotIn("7-day streak!</strong>", shell)
        self.assertNotIn("32% higher", shell)

    def test_ids_used_by_the_scripts_exist(self):
        pages = {
            "student/dashboard.html": ["welcomeTitle", "heroGoal", "heroRing", "resumeLink", "profileAvatar", "profileName",
                                       "profileProgram", "profileVerified", "kpiStreak", "kpiCertificates", "kpiXp",
                                       "statEnrolled", "statEnrolledSub", "statCompleted", "statCompletedSub", "statHours",
                                       "statHoursSub", "statQuiz", "statQuizSub"],
            "instructor/dashboard.html": ["welcomeTitle", "statCourses", "statCoursesSub", "statStudents", "statStudentsSub",
                                          "statRating", "statRatingSub", "statCompletion", "statCompletionSub",
                                          "gradeAttention", "approvalAttention", "inactiveAttention", "qaAttention"],
            "instructor/students.html": ["statEnrolled", "statActive", "statGrade", "statRisk"],
            "instructor/analytics.html": ["kEnroll", "kCompletion", "kWatch", "kCertificates"],
            "instructor/assignments.html": ["gradebookTitle", "gradebook", "saveGrades"],
            "admin/dashboard.html": ["dauChart", "healthUpdated", "healthList"],
            "admin/reports.html": ["rpUsers", "rpEnroll", "rpCerts", "rpCompletions", "rpCompletionChart", "rpCsv", "rpRange"],
        }
        for page, ids in pages.items():
            html = read(page)
            for element_id in ids:
                self.assertEqual(html.count(f'id="{element_id}"'), 1, f"{page}#{element_id}")

    def test_server_text_is_escaped_in_new_code(self):
        instructor = read("js/pages/instructor.js")
        feed = section(instructor, "const feedText = {", "};")
        self.assertEqual(feed.count("${a.who}"), 0)
        self.assertEqual(feed.count("${LMS.esc(a.who)}"), 5)
        grade = section(instructor, "// Gradebook (editable)", "/* ---- Announcements")
        self.assertNotIn("${r.student.name}", grade)
        self.assertNotIn("${i.title}", grade)
