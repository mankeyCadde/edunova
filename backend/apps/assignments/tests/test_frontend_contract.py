"""Phase 9: the assignment pages, the builder's step 4, the learning page and the sidebar badges against
the assignment API.

* Contract: every field the pages read exists in the API responses (a backend rename that would
  break a page fails here).
* Source guards: the assignment pages no longer read the prototype's sample assignments/submissions,
  escape server text, only build download links that match the permission-checked views, and the
  HTML/CSS are untouched by this phase (ids only where needed).
(Behaviour in a real browser is covered by tools/browser/assignment_e2e.mjs.)
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from .test_assignments import LEARN, MANAGE, AssignmentFixture

FRONTEND = Path(settings.FRONTEND_DIR)

ROW_FIELDS = {"id", "title", "course", "deadlineAt", "status", "lessonId", "completionRule", "grade", "canSubmit"}
DETAIL_FIELDS = {"id", "title", "instructions", "course", "deadlineAt", "pastDue", "points", "status", "statusNote",
                 "attemptsUsed", "attemptsLeft", "maxAttempts", "canSubmit", "blockedReason", "willBeLate",
                 "submissionType", "allowedFileTypes", "allowedExtensions", "maxFileSizeMb", "maxFiles", "acceptsLate",
                 "latePenaltyPercent", "attachments", "draft", "submissions", "grade"}
SUBMISSION_FIELDS = {"id", "attemptNumber", "status", "text", "submittedAt", "isLate", "files", "grade",
                     "resubmissionNote"}
GRADE_FIELDS = {"scorePercent", "latePenaltyPercent", "finalPercent", "pointsAwarded", "pointsPossible", "feedback",
                "gradedAt", "gradedBy", "rubric"}
MANAGE_ROW_FIELDS = {"id", "student", "assignment", "course", "attemptNumber", "status", "reviewStatus", "submittedAt",
                     "finalPercent"}
MANAGE_DETAIL_FIELDS = MANAGE_ROW_FIELDS | {"isLate", "files", "text", "grade", "history", "latePenaltyIfLate",
                                            "resubmitUntil"}
BUILDER_FIELDS = {"id", "title", "instructions", "dueAt", "points", "maxFileSizeMb", "allowedFileTypes", "rubric",
                  "lessonId", "moduleId"}


class AssignmentApiContractTests(AssignmentFixture):
    def test_student_screens(self):
        self.submit_work()
        self.grade(self.latest(), 80)
        row = self.api(self.student, "get", f"{LEARN}/assignments/").json()[0]
        self.assertLessEqual(ROW_FIELDS, set(row))
        detail = self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").json()
        self.assertLessEqual(DETAIL_FIELDS, set(detail))
        sub = detail["submissions"][0]
        self.assertLessEqual(SUBMISSION_FIELDS, set(sub))
        self.assertLessEqual(GRADE_FIELDS, set(sub["grade"]))
        self.assertLessEqual({"id", "name", "sizeBytes", "downloadUrl"}, set(sub["files"][0]))
        self.assertEqual(set(self.api(self.student, "get", f"{LEARN}/assignments/summary/").json()), {"todo"})
        course_rows = self.api(self.student, "get", f"{LEARN}/courses/{self.course.pk}/assignments/").json()
        self.assertLessEqual({"id", "lessonId", "status", "completionRule"}, set(course_rows[0]))

    def test_instructor_screens_and_builder(self):
        self.submit_work()
        row = self.api(self.amina, "get", f"{MANAGE}/submissions/").json()[0]
        self.assertLessEqual(MANAGE_ROW_FIELDS, set(row))
        self.assertLessEqual({"name", "avatarColor"}, set(row["student"]))
        detail = self.api(self.amina, "get", f"{MANAGE}/submissions/{row['id']}/").json()
        self.assertLessEqual(MANAGE_DETAIL_FIELDS, set(detail))
        self.assertEqual(set(self.api(self.amina, "get", f"{MANAGE}/submissions/summary/").json()), {"needsReview"})
        summary = self.api(self.amina, "get", f"{MANAGE}/courses/{self.course.pk}/assignments/").json()[0]
        self.assertLessEqual({"id", "moduleId", "lessonId"}, set(summary))
        full = self.api(self.amina, "get", f"{MANAGE}/assignments/{summary['id']}/").json()
        self.assertLessEqual(BUILDER_FIELDS, set(full))
        self.assertLessEqual({"name", "maxPoints"}, set(full["rubric"][0]))


class AssignmentPagesSourceGuards(SimpleTestCase):
    def read(self, rel):
        return (FRONTEND / rel).read_text(encoding="utf-8")

    def section(self, source, start, end):
        return source[source.index(start):source.index(end)]

    def test_student_page_uses_the_api_and_escapes(self):
        page = self.section(self.read("js/pages/student.js"), "function assignmentsPage()", "/* ---- Progress & certificates")
        self.assertNotIn("LMS.data.assignments", page)
        self.assertIsNone(re.search(r"setTimeout\(\(\) => \{ a\.status|Sarah Johnson|wireframes-final|closures-exercises", page))
        for call in ("getMyAssignments", "getAssignment", "saveAssignmentDraft", "uploadSubmissionFile",
                     "submitAssignment", "withdrawSubmission", "removeSubmissionFile"):
            self.assertIn(call, page)
        for field in ("a.title", "r.title", "a.course.title", "f.name", "g.feedback", "a.instructions", "sub.text"):
            self.assertNotRegex(page, r"\$\{" + re.escape(field) + r"\}")  # never interpolated raw
        self.assertIn(r"/^\/api\/v1\/learn\/(submission-files|assignment-attachments)\/\d+\/download\/$/", page)

    def test_instructor_review_uses_the_api_and_escapes(self):
        page = self.section(self.read("js/pages/instructor.js"), "function assignments()", "// Gradebook (editable)")
        self.assertNotIn("LMS.data.submissions", page)
        self.assertIn("gradeSubmission", page)
        self.assertIn("requestResubmission", page)
        for field in ("s.student.name", "s.assignment.title", "s.course.title", "f.name", "s.text"):
            self.assertNotRegex(page, r"\$\{" + re.escape(field) + r"\}")

    def test_builder_learning_page_and_badges(self):
        builder = self.read("js/pages/course-builder.js")
        self.assertIn("/assignments/", builder)
        self.assertNotIn("saving assignments is not available yet", builder)
        self.assertIn("getCourseAssignments", self.read("js/pages/learning.js"))
        shell = self.read("js/dashboard.js")
        self.assertIn("getAssignmentSummary", shell)
        self.assertNotRegex(shell, r"label: 'Assignments(?: & Grades)?', badge: \d")  # no invented counts

    def test_assignment_pages_keep_their_markup(self):
        for rel, ids in (("student/assignments.html", ("assignList", "assignDetail", "assignFilter")),
                         ("instructor/assignments.html", ("subTable", "reviewModal", "rvGrade", "rvLate", "rvFeedback",
                                                          "rvNotify", "requestResubmit", "pendingCount")),
                         ("instructor/create-course.html", ("assignForm", "asTitle", "asModule", "asInstr", "asDue",
                                                            "asPoints", "asSize", "rubricList"))):
            html = self.read(rel)
            for element_id in ids:
                self.assertIn(f'id="{element_id}"', html, rel)
            self.assertNotIn("<style", html)
