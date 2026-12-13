"""Phase 9: assignment authoring, submissions (text and files), uploads, deadlines, the one-time late
penalty (U25), grading, resubmissions, attempt history, privacy and the database rules behind them.
BACKEND_PROGRESS.md §4.7."""
import io
import json
import os
import zipfile
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.tests.test_auth_api import BrowserClient
from apps.assignments import services
from apps.assignments.models import (Assignment, AssignmentAttachment, GradeRecord, RubricCriterion, Submission,
                                     SubmissionFile)
from apps.core.models import AuditLog, PlatformSettings
from apps.courses import workflow
from apps.courses.models import Category, Course, Lesson, Module
from apps.learning import services as learning
from apps.learning.models import Enrollment, LessonProgress

User = get_user_model()
LEARN, MANAGE = "/api/v1/learn", "/api/v1/manage"
PDF = b"%PDF-1.4\n%test\n%%EOF\n"
FEEDBACK = "FEEDBACK-ONLY-FOR-ONE-STUDENT"


def pdf(name="work.pdf", data=PDF):
    return SimpleUploadedFile(name, data, content_type="application/pdf")


def docx_bytes():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr("word/document.xml", "<w:document/>")
    return out.getvalue()


class AssignmentFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.amina = User.objects.create_user("amina@edunova.so", "x", first_name="Amina", last_name="Yusuf", role="instructor")
        cls.farah = User.objects.create_user("farah@edunova.so", "x", first_name="Mohamed", last_name="Farah", role="instructor")
        cls.admin = User.objects.create_user("khadar@edunova.so", "x", role="admin")
        cls.student = User.objects.create_user("student@edunova.so", "x", first_name="Abdirahman", last_name="Ali")
        cls.other = User.objects.create_user("fartun@mail.so", "x", first_name="Fartun", last_name="Mohamud")
        cls.web = Category.objects.create(slug="web", name="Web Development", icon="bi-code-slash", color="c-blue")

    def setUp(self):
        cache.clear()
        self.course = self.make_course("Complete Web Basics Course")
        self.module1, self.module2 = self.course.modules.order_by("order")
        self.lesson = Lesson.objects.get(module=self.module2, type="assignment")
        self.assignment = self.make_assignment()
        learning.enroll(self.student, self.course.pk)
        learning.enroll(self.other, self.course.pk)
        self.enrollment = Enrollment.objects.get(student=self.student, course=self.course)

    def make_course(self, title, status="published", instructor=None):
        course = Course.objects.create(instructor=instructor or self.amina, category=self.web, title=title,
                                       subtitle="A complete short description for this test course.",
                                       objectives=["Learn"], price=0, status=status,
                                       published_at=timezone.now() if status == "published" else None)
        for m in (1, 2):
            module = Module.objects.create(course=course, title=f"Module {m}", order=m)
            Lesson.objects.create(module=module, title=f"{title} {m}.1", type="video", duration_label="10:00", order=1)
            Lesson.objects.create(module=module, title=f"{title} {m} project", type="assignment", order=2)
        return course

    def make_assignment(self, course=None, lesson="default", rubric=(("Functionality", 60), ("Quality", 40)), **fields):
        course = course or self.course
        lesson = self.lesson if lesson == "default" else lesson
        a = Assignment.objects.create(course=course, lesson=lesson, module=lesson.module if lesson else None,
                                      title=fields.pop("title", "Portfolio Page"),
                                      instructions="Build a responsive portfolio page and upload it.",
                                      **{"allowed_file_types": ["pdf", "zip"], "points": 100, "late_penalty_percent": 10,
                                         "max_attempts": 2, "due_at": timezone.now() + timedelta(days=3), **fields})
        for i, (name, pts) in enumerate(rubric):
            RubricCriterion.objects.create(assignment=a, name=name, max_points=pts, order=i)
        return a

    def client_for(self, user=None):
        client = BrowserClient()
        if user is not None:
            client.force_login(user)
        client.get("/api/v1/auth/csrf/")
        return client

    def api(self, user, method, url, data=None, client=None):
        client = client or self.client_for(user)
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value} if "csrftoken" in client.cookies else {}
        body = json.dumps(data) if data is not None else None
        return getattr(client, method)(url, body, content_type="application/json", headers=headers)

    def upload(self, user, url, file):
        client = self.client_for(user)
        return client.post(url, {"file": file}, headers={"X-CSRFToken": client.cookies["csrftoken"].value})

    # student helpers (through the API)
    def draft(self, user=None, assignment=None, text=None):
        body = {} if text is None else {"text": text}
        return self.api(user or self.student, "put", f"{LEARN}/assignments/{(assignment or self.assignment).pk}/draft/", body)

    def submit_work(self, user=None, assignment=None, name="work.pdf", data=PDF, text=None):
        """Draft + one file + submit. Returns the submit response."""
        user = user or self.student
        r = self.draft(user, assignment, text)
        self.assertEqual(r.status_code, 200, r.content)
        draft_id = r.json()["draft"]["id"]
        if data is not None:
            up = self.upload(user, f"{LEARN}/submissions/{draft_id}/files/", pdf(name, data))
            self.assertEqual(up.status_code, 201, up.content)
        return self.api(user, "post", f"{LEARN}/submissions/{draft_id}/submit/", {})

    def latest(self, user=None, assignment=None):
        return (Submission.objects.filter(student=user or self.student, assignment=assignment or self.assignment)
                .order_by("-attempt_number").first())

    def grade(self, sub, score=80, user=None, **extra):
        return self.api(user or self.amina, "post", f"{MANAGE}/submissions/{sub.pk}/grade/",
                        {"scorePercent": score, "feedback": FEEDBACK, **extra})


# --- Authoring -------------------------------------------------------------------------------------------------------

class AuthoringTests(AssignmentFixture):
    def payload(self, **extra):
        return {"title": "Grid Gallery", "instructions": "Build a photo gallery with CSS Grid and upload it.",
                "module": self.module1.pk, "dueDate": "2027-01-15", "points": 60,
                "allowedFileTypes": ["zip", "images"], "maxFileSizeMb": 10,
                "rubric": [{"name": "Layout", "maxPoints": 40}, {"name": "Polish", "maxPoints": 20}], **extra}

    def test_owner_creates_with_platform_defaults_and_end_of_day_deadline(self):
        PlatformSettings.objects.update(late_penalty_percent=15, default_pass_mark=60)
        r = self.api(self.amina, "post", f"{MANAGE}/courses/{self.course.pk}/assignments/", self.payload())
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual((body["latePenaltyPercent"], body["passMark"], body["maxAttempts"], body["acceptsLate"]), (15, 60, 2, True))
        self.assertEqual([c["name"] for c in body["rubric"]], ["Layout", "Polish"])
        due = datetime.fromisoformat(body["dueAt"].replace("Z", "+00:00"))
        self.assertEqual(due, services.end_of_day(date(2027, 1, 15)))  # 23:59:59 platform time (Africa/Mogadishu)
        self.assertEqual(due.astimezone(ZoneInfo("Africa/Mogadishu")).strftime("%H:%M:%S"), "23:59:59")
        self.assertEqual(body["moduleId"], self.module1.pk)
        self.assertTrue(AuditLog.objects.filter(action="assignment.created", target_id=str(body["id"])).exists())

    def test_admin_manages_any_course_other_instructors_get_404_students_403(self):
        url = f"{MANAGE}/courses/{self.course.pk}/assignments/"
        self.assertEqual(self.api(self.admin, "post", url, self.payload()).status_code, 201)
        self.assertEqual(self.api(self.farah, "post", url, self.payload()).status_code, 404)
        self.assertEqual(self.api(self.farah, "get", f"{MANAGE}/assignments/{self.assignment.pk}/").status_code, 404)
        self.assertEqual(self.api(self.farah, "patch", f"{MANAGE}/assignments/{self.assignment.pk}/", {"title": "Mine"}).status_code, 404)
        self.assertEqual(self.api(self.student, "post", url, self.payload()).status_code, 403)
        self.assertEqual(self.api(None, "get", url).status_code, 401)

    def test_validation(self):
        url = f"{MANAGE}/courses/{self.course.pk}/assignments/"
        cases = [
            ({"rubric": [{"name": "Only", "maxPoints": 10}]}, "rubric"),           # rubric must equal the points
            ({"rubric": [{"name": "A", "maxPoints": 30}, {"name": "a", "maxPoints": 30}]}, "rubric"),
            ({"allowedFileTypes": []}, "allowedFileTypes"),                      # files without a type
            ({"allowedFileTypes": ["exe"]}, "allowedFileTypes"),
            ({"maxFileSizeMb": 500}, "maxFileSizeMb"),
            ({"latePenaltyPercent": 101}, "latePenaltyPercent"),
            ({"maxAttempts": 0}, "maxAttempts"),
            ({"instructions": "too short"}, "instructions"),
            ({"lesson": Lesson.objects.get(module=self.module1, type="video").pk}, "lesson"),   # wrong lesson type
            ({"lesson": self.lesson.pk}, "lesson"),                               # already holds an assignment
            ({"module": self.make_course("Other Course Name").modules.first().pk}, "module"),
            ({"dueAt": "2027-01-01T10:00:00Z"}, "dueDate"),                       # both forms of the date
            ({"surprise": 1}, "surprise"),                                        # unknown field
        ]
        for extra, field in cases:
            with self.subTest(field=field, extra=extra):
                r = self.api(self.amina, "post", url, self.payload(**extra))
                self.assertEqual(r.status_code, 400, r.content)
                self.assertIn(field, r.json()["errors"])

    def test_update_bumps_version_keeps_rubric_consistent_and_audits(self):
        url = f"{MANAGE}/assignments/{self.assignment.pk}/"
        r = self.api(self.amina, "patch", url, {"title": "Portfolio v2", "latePenaltyPercent": 20})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["title"], r.json()["version"], r.json()["latePenaltyPercent"]), ("Portfolio v2", 2, 20))
        r = self.api(self.amina, "patch", url, {"points": 50})   # existing rubric adds up to 100
        self.assertEqual(r.status_code, 400)
        self.assertIn("rubric", r.json()["errors"])
        r = self.api(self.amina, "patch", url, {"points": 50, "rubric": []})
        self.assertEqual((r.status_code, r.json()["rubric"]), (200, []))
        self.assertEqual(AuditLog.objects.filter(action="assignment.updated").count(), 2)

    def test_archived_and_pending_courses_are_locked(self):
        Course.objects.filter(pk=self.course.pk).update(status="archived")
        r = self.api(self.amina, "patch", f"{MANAGE}/assignments/{self.assignment.pk}/", {"title": "Nope"})
        self.assertEqual(r.status_code, 409)
        Course.objects.filter(pk=self.course.pk).update(status="pending")
        self.assertEqual(self.api(self.amina, "patch", f"{MANAGE}/assignments/{self.assignment.pk}/", {"title": "Nope"}).status_code, 409)

    def test_delete_only_without_submissions(self):
        spare = self.make_assignment(lesson=None, title="Spare")
        self.assertEqual(self.api(self.amina, "delete", f"{MANAGE}/assignments/{spare.pk}/").status_code, 204)
        self.draft()  # even a draft is the student's work
        self.assertEqual(self.api(self.amina, "delete", f"{MANAGE}/assignments/{self.assignment.pk}/").status_code, 409)
        self.assertTrue(Assignment.objects.filter(pk=self.assignment.pk).exists())

    def test_attachments_are_validated_private_and_downloadable_by_enrolled_students(self):
        url = f"{MANAGE}/assignments/{self.assignment.pk}/attachments/"
        bad = self.upload(self.amina, url, SimpleUploadedFile("brief.pdf", b"MZ\x90\x00 not a pdf"))
        self.assertEqual(bad.status_code, 400)
        r = self.upload(self.amina, url, SimpleUploadedFile("brief.docx", docx_bytes()))
        self.assertEqual(r.status_code, 201, r.content)
        att = AssignmentAttachment.objects.get()
        self.assertTrue(att.file.name.startswith("assignment-attachments/") and "brief" not in att.file.name)
        with self.assertRaises(ValueError):
            att.file.url  # private storage has no public URL
        detail = self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").json()
        dl = detail["attachments"][0]["downloadUrl"]
        self.assertEqual(dl, f"/api/v1/learn/assignment-attachments/{att.pk}/download/")
        res = self.client_for(self.student).get(dl)
        self.assertEqual(res.status_code, 200)
        self.assertIn("attachment", res["Content-Disposition"])
        outsider = User.objects.create_user("x@mail.so", "x")
        self.assertEqual(self.client_for(outsider).get(dl).status_code, 403)
        self.assertEqual(self.client_for(self.farah).get(f"{MANAGE}/assignment-attachments/{att.pk}/download/").status_code, 404)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.api(self.amina, "delete", f"{MANAGE}/assignment-attachments/{att.pk}/").status_code, 204)
        self.assertFalse(att.file.storage.exists(att.file.name))

    def test_duplicating_a_course_copies_assignments_rubric_and_attachments_not_submissions(self):
        services.add_attachment(self.assignment, SimpleUploadedFile("brief.pdf", PDF), self.amina)
        self.submit_work()
        clone = workflow.duplicate(self.course, self.amina)
        copy = Assignment.objects.get(course=clone)
        self.assertEqual(copy.lesson.title, self.lesson.title)
        self.assertEqual(list(copy.criteria.values_list("name", "max_points")), [("Functionality", 60), ("Quality", 40)])
        att = copy.attachments.get()
        self.assertNotEqual(att.file.name, self.assignment.attachments.get().file.name)
        self.assertFalse(copy.submissions.exists())


# --- Submitting ---------------------------------------------------------------------------------------------------------

class SubmissionTests(AssignmentFixture):
    def test_draft_upload_submit(self):
        r = self.draft(text="Here is my portfolio.")
        self.assertEqual(r.status_code, 200)
        draft = r.json()["draft"]
        self.assertEqual(draft["text"], "Here is my portfolio.")
        up = self.upload(self.student, f"{LEARN}/submissions/{draft['id']}/files/", pdf("../../etc/my portfolio.pdf"))
        self.assertEqual(up.status_code, 201, up.content)
        row = SubmissionFile.objects.get()
        self.assertEqual(row.original_name, "my_portfolio.pdf")              # path removed, name sanitised
        self.assertTrue(row.file.name.startswith("submissions/") and "portfolio" not in row.file.name)
        self.assertEqual(up.json()["downloadUrl"], f"/api/v1/learn/submission-files/{row.pk}/download/")
        r = self.api(self.student, "post", f"{LEARN}/submissions/{draft['id']}/submit/", {})
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual((body["status"], body["attemptsUsed"], body["attemptsLeft"], body["draft"]), ("submitted", 1, 1, None))
        self.assertEqual(body["submissions"][0]["status"], "submitted")
        self.assertFalse(body["submissions"][0]["isLate"])

    def test_upload_checks_type_content_size_and_count(self):
        draft_id = self.draft().json()["draft"]["id"]
        url = f"{LEARN}/submissions/{draft_id}/files/"
        cases = [
            (SimpleUploadedFile("script.exe", b"MZ\x90\x00"), "not allowed"),        # extension not allowed
            (SimpleUploadedFile("notes.docx", docx_bytes()), "not allowed"),       # allowed types are pdf + zip only
            (SimpleUploadedFile("fake.pdf", b"MZ\x90\x00 windows program"), "does not match"),
            (SimpleUploadedFile("fake.zip", PDF), "does not match"),
            (SimpleUploadedFile("empty.pdf", b""), "empty"),
        ]
        for f, message in cases:
            with self.subTest(name=f.name):
                r = self.upload(self.student, url, f)
                self.assertEqual(r.status_code, 400, r.content)
                self.assertIn(message, json.dumps(r.json()))
        Assignment.objects.filter(pk=self.assignment.pk).update(max_file_size_mb=10)
        big = SimpleUploadedFile("big.pdf", PDF + b"0" * (10 * 1024 * 1024))
        r = self.upload(self.student, url, big)
        self.assertEqual(r.status_code, 400)
        self.assertIn("larger than 10 MB", json.dumps(r.json()))
        with mock.patch("apps.assignments.services.MAX_FILES_PER_SUBMISSION", 2):
            for i in range(2):
                self.assertEqual(self.upload(self.student, url, pdf(f"p{i}.pdf")).status_code, 201)
            self.assertEqual(self.upload(self.student, url, pdf("p3.pdf")).status_code, 400)
        self.assertEqual(SubmissionFile.objects.count(), 2)

    def test_submission_type_rules(self):
        self.assertEqual(self.submit_work(data=None).status_code, 400)      # file assignment without a file
        text_only = self.make_assignment(lesson=None, title="Essay", submission_type="text", allowed_file_types=[])
        draft_id = self.draft(assignment=text_only).json()["draft"]["id"]
        self.assertEqual(self.upload(self.student, f"{LEARN}/submissions/{draft_id}/files/", pdf()).status_code, 400)
        r = self.api(self.student, "post", f"{LEARN}/submissions/{draft_id}/submit/", {"text": "   "})
        self.assertEqual(r.status_code, 400)
        r = self.api(self.student, "post", f"{LEARN}/submissions/{draft_id}/submit/", {"text": "My essay <b>answer</b>."})
        self.assertEqual((r.status_code, r.json()["submissions"][0]["text"]), (200, "My essay <b>answer</b>."))
        both = self.make_assignment(lesson=None, title="Either", submission_type="text_and_file")
        self.assertEqual(self.submit_work(assignment=both, data=None, text="").status_code, 400)
        self.assertEqual(self.submit_work(assignment=both, data=None, text="Just text").status_code, 200)

    def test_duplicate_submit_returns_the_stored_submission(self):
        self.submit_work()
        sub = self.latest()
        first = sub.submitted_at
        r = self.api(self.student, "post", f"{LEARN}/submissions/{sub.pk}/submit/", {"text": "changed"})
        self.assertEqual(r.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual((sub.submitted_at, sub.text, Submission.objects.count()), (first, "", 1))

    def test_submitted_files_are_frozen_and_withdraw_removes_them(self):
        self.submit_work()
        sub = self.latest()
        row = sub.files.get()
        self.assertEqual(self.api(self.student, "delete", f"{LEARN}/submission-files/{row.pk}/").status_code, 409)
        self.assertEqual(self.upload(self.student, f"{LEARN}/submissions/{sub.pk}/files/", pdf()).status_code, 409)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.api(self.student, "post", f"{LEARN}/submissions/{sub.pk}/withdraw/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()["status"], r.json()["attemptsUsed"], r.json()["canSubmit"]), ("pending", 0, True))
        sub.refresh_from_db()
        self.assertEqual((sub.status, sub.files.count()), ("withdrawn", 0))
        self.assertFalse(row.file.storage.exists(row.file.name))
        self.assertEqual(self.api(self.student, "post", f"{LEARN}/submissions/{sub.pk}/withdraw/").status_code, 409)
        self.assertEqual(self.api(self.student, "post", f"{LEARN}/submissions/{sub.pk}/submit/").status_code, 409)

    def test_draft_file_can_be_removed_and_storage_follows(self):
        draft_id = self.draft().json()["draft"]["id"]
        self.upload(self.student, f"{LEARN}/submissions/{draft_id}/files/", pdf())
        row = SubmissionFile.objects.get()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.api(self.student, "delete", f"{LEARN}/submission-files/{row.pk}/").status_code, 204)
        self.assertFalse(row.file.storage.exists(row.file.name))

    def test_graded_submission_cannot_be_withdrawn(self):
        self.submit_work()
        self.grade(self.latest())
        self.assertEqual(self.api(self.student, "post", f"{LEARN}/submissions/{self.latest().pk}/withdraw/").status_code, 409)


# --- §4.7 attempt rules, deadlines and lateness -----------------------------------------------------------------------

class AttemptRuleTests(AssignmentFixture):
    def test_attempts_counted_and_limit_enforced(self):
        self.submit_work()
        self.assertEqual(self.draft().status_code, 409)          # rule 2: ungraded submission blocks a new attempt
        self.grade(self.latest())
        self.assertEqual(self.submit_work().status_code, 200)    # attempt 2 of 2
        self.grade(self.latest())
        r = self.draft()
        self.assertEqual(r.status_code, 409)
        self.assertIn("used all your attempts", r.json()["detail"])
        detail = self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").json()
        self.assertEqual((detail["attemptsUsed"], detail["attemptsLeft"], detail["canSubmit"], detail["status"]),
                         (2, 0, False, "graded"))

    def test_resubmission_request_grants_exactly_one_extra_attempt(self):
        Assignment.objects.filter(pk=self.assignment.pk).update(max_attempts=1)
        self.submit_work()
        self.grade(self.latest(), 50)
        self.assertEqual(self.draft().status_code, 409)
        r = self.api(self.amina, "post", f"{MANAGE}/submissions/{self.latest().pk}/request-resubmission/",
                     {"note": "Please add the README."})
        self.assertEqual(r.status_code, 200, r.content)
        detail = self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").json()
        self.assertEqual((detail["status"], detail["canSubmit"], detail["attemptsLeft"]), ("pending", True, 1))
        self.assertIn("revise and resubmit", detail["statusNote"])
        self.assertEqual(detail["submissions"][0]["resubmissionNote"], "Please add the README.")
        self.assertEqual(detail["submissions"][0]["grade"]["finalPercent"], 50.0)  # rule 6: grade kept for history
        self.assertEqual(self.submit_work().status_code, 200)
        self.grade(self.latest(), 90)
        self.assertEqual(self.draft().status_code, 409)           # only one extra attempt
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").json()["grade"]["finalPercent"], 90.0)

    def test_resubmission_only_on_latest_submitted_or_graded_attempt(self):
        self.submit_work()
        first = self.latest()
        self.grade(first)
        self.submit_work()
        r = self.api(self.amina, "post", f"{MANAGE}/submissions/{first.pk}/request-resubmission/", {})
        self.assertEqual(r.status_code, 409)
        second = self.latest()
        self.api(self.student, "post", f"{LEARN}/submissions/{second.pk}/withdraw/")
        self.assertEqual(self.api(self.amina, "post", f"{MANAGE}/submissions/{second.pk}/request-resubmission/", {}).status_code, 409)

    def test_late_flag_is_decided_once_with_server_time(self):
        Assignment.objects.filter(pk=self.assignment.pk).update(due_at=timezone.now() - timedelta(hours=1))
        detail = self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").json()
        self.assertEqual((detail["status"], detail["willBeLate"]), ("late", True))
        self.submit_work()
        sub = self.latest()
        self.assertTrue(sub.is_late)
        # Moving the due date later afterwards does not make the attempt on time (rule 3).
        Assignment.objects.filter(pk=self.assignment.pk).update(due_at=timezone.now() + timedelta(days=30))
        sub.refresh_from_db()
        self.assertTrue(sub.is_late)
        self.assertEqual(self.api(self.amina, "get", f"{MANAGE}/submissions/{sub.pk}/").json()["reviewStatus"], "Late")

    def test_on_time_submission_stays_on_time_if_due_date_moves_earlier(self):
        self.submit_work()
        Assignment.objects.filter(pk=self.assignment.pk).update(due_at=timezone.now() - timedelta(days=5))
        self.assertFalse(self.latest().is_late)

    def test_late_work_refused_when_not_accepted(self):
        Assignment.objects.filter(pk=self.assignment.pk).update(due_at=timezone.now() - timedelta(minutes=1), accepts_late=False)
        r = self.draft()
        self.assertEqual(r.status_code, 409)
        self.assertIn("does not accept late", r.json()["detail"])

    def test_draft_made_in_time_cannot_be_submitted_after_a_closed_deadline(self):
        draft_id = self.draft().json()["draft"]["id"]
        self.upload(self.student, f"{LEARN}/submissions/{draft_id}/files/", pdf())
        Assignment.objects.filter(pk=self.assignment.pk).update(due_at=timezone.now() - timedelta(minutes=1), accepts_late=False)
        self.assertEqual(self.api(self.student, "post", f"{LEARN}/submissions/{draft_id}/submit/").status_code, 409)

    def test_resubmission_deadline_replaces_the_due_date(self):
        Assignment.objects.filter(pk=self.assignment.pk).update(accepts_late=False)
        self.submit_work()
        sub = self.latest()
        Assignment.objects.filter(pk=self.assignment.pk).update(due_at=timezone.now() - timedelta(days=1))
        until = timezone.now() + timedelta(days=2)
        r = self.api(self.amina, "post", f"{MANAGE}/submissions/{sub.pk}/request-resubmission/",
                     {"resubmitUntil": until.isoformat()})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.submit_work().status_code, 200)    # allowed although the due date has passed
        new = self.latest()
        self.assertFalse(new.is_late)
        self.assertEqual(new.deadline_snapshot, until)
        past = self.api(self.amina, "post", f"{MANAGE}/submissions/{new.pk}/request-resubmission/",
                        {"resubmitUntil": (timezone.now() - timedelta(hours=1)).isoformat()})
        self.assertEqual(past.status_code, 400)

    def test_default_resubmission_window_is_a_week_or_the_due_date(self):
        self.submit_work()
        self.api(self.amina, "post", f"{MANAGE}/submissions/{self.latest().pk}/request-resubmission/", {})
        until = self.latest().resubmit_until
        self.assertAlmostEqual((until - timezone.now()).total_seconds(), 7 * 86400, delta=60)

    def test_derived_statuses(self):
        rows = lambda: {r["id"]: r for r in self.api(self.student, "get", f"{LEARN}/assignments/").json()}
        late = self.make_assignment(lesson=None, title="Overdue one", due_at=timezone.now() - timedelta(days=1))
        no_due = self.make_assignment(lesson=None, title="No deadline", due_at=None)
        r = rows()
        self.assertEqual((r[self.assignment.pk]["status"], r[late.pk]["status"], r[no_due.pk]["status"]),
                         ("pending", "late", "pending"))
        self.submit_work()
        self.assertEqual(rows()[self.assignment.pk]["status"], "submitted")
        self.grade(self.latest(), 70)
        row = rows()[self.assignment.pk]
        self.assertEqual((row["status"], row["grade"]["finalPercent"], row["grade"]["pointsAwarded"]), ("graded", 70.0, 70.0))
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/assignments/summary/").json(), {"todo": 2})


# --- Grading and the one-time late penalty (U25) ----------------------------------------------------------------------

class GradingTests(AssignmentFixture):
    def late_submission(self):
        Assignment.objects.filter(pk=self.assignment.pk).update(due_at=timezone.now() - timedelta(days=9))
        self.submit_work()
        return self.latest()

    def test_late_penalty_is_applied_once_not_per_day(self):
        sub = self.late_submission()   # 9 days late
        r = self.grade(sub, 85)
        self.assertEqual(r.status_code, 200, r.content)
        g = r.json()["grade"]
        self.assertEqual((g["scorePercent"], g["latePenaltyPercent"], g["finalPercent"], g["pointsAwarded"]),
                         (85.0, 10, 76.5, 76.5))   # 85 × (1 − 10/100), not 85 × 0.9⁹ or 85 − 90
        self.assertEqual(services.apply_late_penalty(Decimal("85"), 10), Decimal("76.50"))
        self.assertEqual(services.apply_late_penalty(Decimal("33.33"), 15), Decimal("28.33"))  # half-up rounding
        self.assertEqual(services.apply_late_penalty(Decimal("100"), 100), Decimal("0.00"))

    def test_penalty_uses_the_value_frozen_at_submission_and_can_be_waived(self):
        sub = self.late_submission()
        Assignment.objects.filter(pk=self.assignment.pk).update(late_penalty_percent=50)  # changed afterwards
        self.assertEqual(self.grade(sub, 80).json()["grade"]["finalPercent"], 72.0)
        r = self.grade(sub, 80, waiveLatePenalty=True)
        self.assertEqual((r.json()["grade"]["latePenaltyPercent"], r.json()["grade"]["finalPercent"]), (0, 80.0))

    def test_regrading_never_applies_the_penalty_again(self):
        """Owner decision (U25, confirmed at Phase 10): once per late submission, also across regrades."""
        sub = self.late_submission()
        for score, expected in ((85, 76.5), (85, 76.5), (90, 81.0), (90, 81.0)):
            g = self.grade(sub, score).json()["grade"]
            self.assertEqual((g["latePenaltyPercent"], g["finalPercent"]), (10, expected))
        self.assertEqual(self.grade(sub, 90, waiveLatePenalty=True).json()["grade"]["finalPercent"], 90.0)
        self.assertEqual(self.grade(sub, 90).json()["grade"]["finalPercent"], 81.0)  # waiver not sticky, never compounded
        self.assertEqual(list(GradeRecord.objects.filter(submission=sub).values_list("final_percent", flat=True)),
                         [Decimal("76.50"), Decimal("76.50"), Decimal("81.00"), Decimal("81.00"), Decimal("90.00"),
                          Decimal("81.00")])

    def test_on_time_work_never_gets_a_penalty(self):
        self.submit_work()
        g = self.grade(self.latest(), 80).json()["grade"]
        self.assertEqual((g["latePenaltyPercent"], g["finalPercent"]), (0, 80.0))

    def test_rubric_grading(self):
        self.submit_work()
        sub = self.latest()
        ids = [c["id"] for c in sub.rubric_snapshot]
        url = f"{MANAGE}/submissions/{sub.pk}/grade/"
        bad = [[{"criterion": ids[0], "points": 61}, {"criterion": ids[1], "points": 0}],   # above the maximum
               [{"criterion": ids[0], "points": 50}],                                       # not every criterion
               [{"criterion": 999999, "points": 1}, {"criterion": ids[1], "points": 0}]]
        for scores in bad:
            with self.subTest(scores=scores):
                self.assertEqual(self.api(self.amina, "post", url, {"rubricScores": scores}).status_code, 400)
        r = self.api(self.amina, "post", url, {"rubricScores": [{"criterion": ids[0], "points": 55},
                                                                {"criterion": ids[1], "points": 30}], "feedback": "Good"})
        self.assertEqual(r.status_code, 200, r.content)
        g = r.json()["grade"]
        self.assertEqual((g["scorePercent"], [x["points"] for x in g["rubric"]]), (85.0, [55, 30]))
        self.assertEqual(self.api(self.amina, "post", url, {"feedback": "no score"}).status_code, 400)

    def test_regrade_appends_history_and_most_recent_grade_counts(self):
        self.submit_work()
        sub = self.latest()
        self.grade(sub, 60)
        self.grade(sub, 75, notify=False)
        r = self.api(self.amina, "get", f"{MANAGE}/submissions/{sub.pk}/").json()
        self.assertEqual([(h["action"], h["finalPercent"], h["notifyStudent"]) for h in r["history"]],
                         [("graded", 60.0, True), ("regraded", 75.0, False)])
        self.assertEqual(GradeRecord.objects.count(), 2)
        self.assertEqual(AuditLog.objects.filter(action="submission.graded").count(), 2)
        self.submit_work()
        newer = self.latest()
        self.api(self.amina, "post", f"{MANAGE}/submissions/{newer.pk}/grade/", {"scorePercent": 40, "feedback": "x"})
        self.grade(sub, 65)  # re-grading the older attempt later makes it the most recently graded one
        detail = self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").json()
        self.assertEqual(detail["grade"]["finalPercent"], 65.0)

    def test_only_submitted_or_graded_attempts_can_be_graded(self):
        draft_id = self.draft().json()["draft"]["id"]
        self.assertEqual(self.api(self.amina, "post", f"{MANAGE}/submissions/{draft_id}/grade/",
                                  {"scorePercent": 50}).status_code, 404)       # drafts are invisible to instructors
        self.submit_work()
        sub = self.latest()
        self.api(self.amina, "post", f"{MANAGE}/submissions/{sub.pk}/request-resubmission/", {})
        self.assertEqual(self.grade(sub).status_code, 409)
        withdrawn = self.make_assignment(lesson=None, title="W")
        self.submit_work(assignment=withdrawn)
        w = self.latest(assignment=withdrawn)
        self.api(self.student, "post", f"{LEARN}/submissions/{w.pk}/withdraw/")
        self.assertEqual(self.grade(w).status_code, 409)

    def test_grading_is_limited_to_the_courses_you_manage(self):
        self.submit_work()
        sub = self.latest()
        self.assertEqual(self.grade(sub, user=self.farah).status_code, 404)
        self.assertEqual(self.api(self.farah, "get", f"{MANAGE}/submissions/{sub.pk}/").status_code, 404)
        self.assertEqual(self.api(self.farah, "get", f"{MANAGE}/submissions/").json(), [])
        self.assertEqual(self.api(self.farah, "post", f"{MANAGE}/submissions/{sub.pk}/request-resubmission/", {}).status_code, 404)
        self.assertEqual(self.grade(sub, user=self.student).status_code, 403)
        self.assertEqual(self.grade(sub, user=self.admin).status_code, 200)

    def test_instructor_list_filters_and_badge(self):
        self.submit_work()
        late_one = self.make_assignment(lesson=None, title="Late one", due_at=timezone.now() - timedelta(days=1))
        self.submit_work(user=self.other, assignment=late_one)
        self.draft(user=self.other)          # a draft is never listed
        rows = self.api(self.amina, "get", f"{MANAGE}/submissions/").json()
        self.assertEqual(sorted(r["reviewStatus"] for r in rows), ["Late", "Needs review"])
        self.assertEqual(len(self.api(self.amina, "get", f"{MANAGE}/submissions/?status=late").json()), 1)
        self.assertEqual(len(self.api(self.amina, "get", f"{MANAGE}/submissions/?search=fartun").json()), 1)
        self.assertEqual(len(self.api(self.amina, "get", f"{MANAGE}/submissions/?course={self.course.pk}&assignment={late_one.pk}").json()), 1)
        self.assertEqual(self.api(self.amina, "get", f"{MANAGE}/submissions/?status=bogus").status_code, 400)
        self.assertEqual(self.api(self.amina, "get", f"{MANAGE}/submissions/summary/").json(), {"needsReview": 2})
        self.assertEqual(self.api(self.farah, "get", f"{MANAGE}/submissions/summary/").json(), {"needsReview": 0})


# --- History: editing never changes past attempts ---------------------------------------------------------------------

class HistoryTests(AssignmentFixture):
    def test_edits_after_submission_and_grading_leave_records_unchanged(self):
        self.submit_work()
        sub = self.latest()
        ids = [c["id"] for c in sub.rubric_snapshot]
        self.api(self.amina, "post", f"{MANAGE}/submissions/{sub.pk}/grade/",
                 {"rubricScores": [{"criterion": ids[0], "points": 50}, {"criterion": ids[1], "points": 30}], "feedback": "ok"})
        before = self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").json()["submissions"][0]
        r = self.api(self.amina, "patch", f"{MANAGE}/assignments/{self.assignment.pk}/",
                     {"title": "Renamed", "instructions": "Completely different instructions now.", "points": 10,
                      "latePenaltyPercent": 90, "dueDate": "2020-01-01",
                      "rubric": [{"name": "Single", "maxPoints": 10}]})
        self.assertEqual(r.status_code, 200, r.content)
        after = self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").json()["submissions"][0]
        self.assertEqual(before, after)
        self.assertEqual((after["grade"]["pointsAwarded"], after["grade"]["pointsPossible"], after["isLate"]), (80.0, 100, False))
        self.assertEqual([x["name"] for x in after["grade"]["rubric"]], ["Functionality", "Quality"])
        manage = self.api(self.amina, "get", f"{MANAGE}/submissions/{sub.pk}/").json()
        self.assertEqual(manage["assignmentAtSubmission"]["title"], "Portfolio Page")
        self.assertEqual(manage["latePenaltyIfLate"], 10)
        # a later regrade still uses the frozen rubric and points
        ids_after = [c["id"] for c in manage["rubric"]]
        self.assertEqual(ids_after, ids)

    def test_withdrawn_and_old_attempts_stay_in_the_history(self):
        self.submit_work()
        first = self.latest()
        self.api(self.student, "post", f"{LEARN}/submissions/{first.pk}/withdraw/")
        self.submit_work()
        detail = self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").json()
        self.assertEqual([(s["attemptNumber"], s["status"]) for s in detail["submissions"]],
                         [(2, "submitted"), (1, "withdrawn")])
        self.assertEqual(detail["attemptsUsed"], 1)


# --- Privacy and access -------------------------------------------------------------------------------------------------

class PrivacyAndAccessTests(AssignmentFixture):
    def test_students_see_only_their_own_work_and_feedback(self):
        self.submit_work(user=self.other)
        theirs = self.latest(user=self.other)
        self.grade(theirs, 90)
        file_id = theirs.files.get().pk
        detail = self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/")
        self.assertNotIn(FEEDBACK, detail.content.decode())
        self.assertEqual(detail.json()["submissions"], [])
        for method, url in [("post", f"{LEARN}/submissions/{theirs.pk}/submit/"),
                            ("post", f"{LEARN}/submissions/{theirs.pk}/withdraw/"),
                            ("get", f"{LEARN}/submission-files/{file_id}/download/"),
                            ("delete", f"{LEARN}/submission-files/{file_id}/")]:
            with self.subTest(url=url):
                self.assertEqual(self.api(self.student, method, url).status_code, 404)
        self.assertEqual(self.upload(self.student, f"{LEARN}/submissions/{theirs.pk}/files/", pdf()).status_code, 404)
        self.assertEqual(self.api(self.student, "get", f"{MANAGE}/submissions/").status_code, 403)

    def test_downloads_are_private_attachments(self):
        self.submit_work(name="page.pdf")
        row = self.latest().files.get()
        for user, url in [(self.student, f"{LEARN}/submission-files/{row.pk}/download/"),
                          (self.amina, f"{MANAGE}/submission-files/{row.pk}/download/"),
                          (self.admin, f"{MANAGE}/submission-files/{row.pk}/download/")]:
            with self.subTest(user=user.email):
                res = self.client_for(user).get(url)
                self.assertEqual(res.status_code, 200)
                self.assertEqual(b"".join(res.streaming_content), PDF)
                self.assertIn('attachment; filename="page.pdf"', res["Content-Disposition"])
                self.assertEqual((res["X-Content-Type-Options"], res["Cache-Control"]), ("nosniff", "private, no-store"))
                self.assertIn("sandbox", res["Content-Security-Policy"])
        self.assertEqual(self.client_for(self.farah).get(f"{MANAGE}/submission-files/{row.pk}/download/").status_code, 404)
        self.assertEqual(self.client_for(self.student).get(f"{MANAGE}/submission-files/{row.pk}/download/").status_code, 403)
        self.assertEqual(self.client_for(None).get(f"{LEARN}/submission-files/{row.pk}/download/").status_code, 401)
        with self.assertRaises(ValueError):
            row.file.url
        self.assertEqual(self.client_for(self.student).get(f"/media/{row.file.name}").status_code, 404)

    def test_course_access_rules(self):
        outsider = User.objects.create_user("new@mail.so", "x")
        self.assertEqual(self.api(outsider, "get", f"{LEARN}/assignments/{self.assignment.pk}/").status_code, 403)
        self.assertEqual(self.api(outsider, "get", f"{LEARN}/assignments/").json(), [])
        self.assertEqual(self.api(self.amina, "get", f"{LEARN}/assignments/{self.assignment.pk}/").status_code, 403)
        Assignment.objects.filter(pk=self.assignment.pk).update(is_active=False)
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").status_code, 404)
        Assignment.objects.filter(pk=self.assignment.pk).update(is_active=True)
        Course.objects.filter(pk=self.course.pk).update(status="draft")
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/assignments/{self.assignment.pk}/").status_code, 404)

    def test_archived_course_enrolled_students_keep_access_new_enrollments_blocked(self):
        Course.objects.filter(pk=self.course.pk).update(status="archived")
        self.assertEqual(self.submit_work().status_code, 200)
        newcomer = User.objects.create_user("late@mail.so", "x")
        self.assertEqual(self.api(newcomer, "post", f"{LEARN}/courses/{self.course.pk}/enroll/", {}).status_code, 404)

    def test_suspended_anonymous_and_csrf(self):
        self.assertEqual(self.api(None, "get", f"{LEARN}/assignments/").status_code, 401)
        client = self.client_for(self.student)
        User.objects.filter(pk=self.student.pk).update(status="suspended", is_active=False)
        self.assertEqual(self.api(None, "get", f"{LEARN}/assignments/", client=client).status_code, 401)
        User.objects.filter(pk=self.student.pk).update(status="active", is_active=True)
        no_csrf = BrowserClient()  # enforces CSRF like a browser
        no_csrf.force_login(self.student)
        r = no_csrf.put(f"{LEARN}/assignments/{self.assignment.pk}/draft/", "{}", content_type="application/json")
        self.assertEqual(r.status_code, 403)


# --- Lesson completion (requirement 14, consistent with U56) ------------------------------------------------------------

class LessonCompletionTests(AssignmentFixture):
    def complete(self):
        return self.api(self.student, "post", f"{LEARN}/lessons/{self.lesson.pk}/complete/")

    def test_submitting_completes_the_lesson_manual_completion_refused(self):
        r = self.complete()
        self.assertEqual(r.status_code, 409)
        self.assertIn("Submit the assignment", r.json()["detail"])
        self.submit_work()
        self.assertTrue(LessonProgress.objects.filter(enrollment=self.enrollment, lesson=self.lesson, completed_at__isnull=False).exists())
        self.assertEqual(self.complete().status_code, 200)  # already complete: idempotent

    def test_pass_rule_completes_only_on_a_passing_grade(self):
        Assignment.objects.filter(pk=self.assignment.pk).update(completion_rule="pass", pass_mark=70)
        self.assertIn("passing grade", self.complete().json()["detail"])
        self.submit_work()
        done = lambda: LessonProgress.objects.filter(enrollment=self.enrollment, lesson=self.lesson,
                                                     completed_at__isnull=False).exists()
        self.assertFalse(done())
        self.grade(self.latest(), 65)
        self.assertFalse(done())
        self.grade(self.latest(), 70)
        self.assertTrue(done())

    def test_late_penalty_counts_for_the_pass_rule(self):
        Assignment.objects.filter(pk=self.assignment.pk).update(completion_rule="pass", pass_mark=70,
                                                                due_at=timezone.now() - timedelta(days=1))
        self.submit_work()
        self.grade(self.latest(), 75)   # 75 − 10 % = 67.5 < 70
        self.assertFalse(LessonProgress.objects.filter(lesson=self.lesson, completed_at__isnull=False).exists())

    def test_lessons_without_an_assignment_complete_by_hand(self):
        spare = Lesson.objects.get(module=self.module1, type="assignment")
        self.assertEqual(self.api(self.student, "post", f"{LEARN}/lessons/{spare.pk}/complete/").status_code, 200)


# --- Concurrency and database constraints ---------------------------------------------------------------------------------

class ConcurrencyAndDatabaseTests(AssignmentFixture):
    def make(self, **fields):
        return Submission.objects.create(assignment=self.assignment, student=self.student,
                                         **{"attempt_number": 1, **fields})

    def test_one_draft_and_one_ungraded_submission_per_student(self):
        self.make(status="draft")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make(status="draft", attempt_number=2)
        now = timezone.now()
        self.make(status="submitted", attempt_number=3, submitted_at=now)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make(status="submitted", attempt_number=4, submitted_at=now)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make(status="graded", attempt_number=3, submitted_at=now)   # duplicate attempt number

    def test_status_consistency_checks(self):
        now = timezone.now()
        bad = [dict(status="graded", submitted_at=now),                          # graded without a grade
               dict(status="draft", is_late=True),                                # a draft can't be late
               dict(status="submitted"),                                          # submitted without a time
               dict(status="draft", submitted_at=now),
               dict(status="submitted", submitted_at=now, score_percent=Decimal("100.01")),
               dict(status="submitted", submitted_at=now, late_penalty_snapshot=101)]
        for fields in bad:
            with self.subTest(fields=fields), self.assertRaises(IntegrityError), transaction.atomic():
                self.make(**fields)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Assignment.objects.filter(pk=self.assignment.pk).update(max_file_size_mb=7)

    def test_concurrent_draft_creation_returns_the_existing_draft(self):
        first = services.save_draft(self.student, self.assignment.pk)
        real = services.state_for
        calls = {"n": 0}

        def stale(assignment, student, now=None):  # the second request read the state before the first committed
            calls["n"] += 1
            state = real(assignment, student, now)
            if calls["n"] == 1:
                state.draft = None
            return state

        with mock.patch("apps.assignments.services.state_for", side_effect=stale):
            second = services.save_draft(self.student, self.assignment.pk)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Submission.objects.count(), 1)

    def test_submit_and_grade_lock_rows(self):
        self.submit_work()
        sub = self.latest()
        with mock.patch("apps.assignments.services.Submission.objects.select_for_update",
                        wraps=Submission.objects.select_for_update) as lock:
            self.grade(sub)
        self.assertTrue(lock.called)

    def test_audit_triggers_still_installed(self):
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
            names = {r[0] for r in cursor.fetchall()}
        self.assertLessEqual({"core_auditlog_no_update", "core_auditlog_no_delete"}, names)


# --- Demo seed --------------------------------------------------------------------------------------------------------

class DemoSeedTests(TestCase):
    def test_demo_assignments_are_seeded_idempotently(self):
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "Demo-Str0ng-Passw0rd!"}):
            call_command("seed_demo", stdout=StringIO())
            counts = (Assignment.objects.count(), Submission.objects.count(), GradeRecord.objects.count())
            call_command("seed_demo", stdout=StringIO())
        self.assertEqual(counts, (5, 5, 2))
        self.assertEqual(counts, (Assignment.objects.count(), Submission.objects.count(), GradeRecord.objects.count()))
        wire = Submission.objects.get(assignment__title="Mobile App Wireframes")
        self.assertEqual((wire.status, wire.final_percent, wire.points_awarded, wire.is_late), ("graded", Decimal("92.00"), 92.0, False))
        late = Submission.objects.get(assignment__title="CSS Grid Photo Gallery")
        self.assertEqual((late.status, late.is_late, late.late_penalty_snapshot), ("submitted", True, 10))
