"""Phase 11 across apps: what students see while changes to a published course wait for review, progress
that survives approval, the notifications for revisions / archived courses / instructor applications,
and anonymising a user with learning history (§4.12)."""
from django.core import mail
from django.utils import timezone

from apps.accounts.models import User
from apps.courses.models import CourseRevision, Lesson
from apps.learning.models import LessonNote, LessonProgress

from ..models import Notification
from .test_communication import API, CommFixture

ADMIN, MANAGE, LEARN = "/api/v1/admin", "/api/v1/manage", "/api/v1/learn"
T = Notification.Type


class RevisionEventsTests(CommFixture):
    def curriculum(self):
        return {"modules": [{"id": m.pk, "title": m.title, "lessons": [
            {"id": les.pk, "title": les.title, "type": les.type, "duration": les.duration_label or "10:00",
             "isPreview": les.is_preview, "videoUrl": les.video_url} for les in m.lessons.order_by("order")]}
            for m in self.course.modules.order_by("order")]}

    def learn_titles(self):
        data = self.api(self.student, "get", f"{LEARN}/courses/{self.course.pk}/").json()
        return [les["title"] for m in data["curriculum"] for les in m["lessons"]]

    def test_students_keep_the_approved_version_and_their_progress(self):
        lesson = self.video
        LessonProgress.objects.create(enrollment=self.enrollment, lesson=lesson, completed=True, completed_at=timezone.now())
        LessonNote.objects.create(student=self.student, lesson=lesson, text="Remember flex-basis")
        before = self.learn_titles()
        payload = self.curriculum()
        payload["modules"][0]["lessons"].insert(0, {"title": "Welcome and setup", "type": "reading", "duration": "5 min"})
        self.assertEqual(self.api(self.amina, "put", f"{MANAGE}/courses/{self.course.pk}/curriculum/", payload).status_code, 200)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.api(self.amina, "post", f"{MANAGE}/courses/{self.course.pk}/submit/").status_code, 200)
        self.assertEqual(self.learn_titles(), before)                         # pending: students see the old version
        note = self.notes(self.admin, T.COURSE_SUBMITTED).get()
        self.assertEqual(note.message, "submitted changes to a published course for review:")
        rev = CourseRevision.objects.get(course=self.course)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.api(self.admin, "post", f"{ADMIN}/revisions/{rev.pk}/approve/").status_code, 200)
        self.assertEqual(self.learn_titles(), ["Welcome and setup"] + before)
        progress = LessonProgress.objects.get(enrollment=self.enrollment, lesson=lesson)  # same lesson id
        self.assertTrue(progress.completed)
        self.assertTrue(LessonNote.objects.filter(lesson=lesson, student=self.student).exists())
        approved = self.notes(self.amina, T.COURSE_APPROVED).get()
        self.assertIn("your changes were approved", approved.detail)

    def test_rejected_changes_notify_the_instructor(self):
        self.api(self.amina, "patch", f"{MANAGE}/courses/{self.course.pk}/", {"title": "A Completely Different Title"})
        with self.captureOnCommitCallbacks(execute=True):
            self.api(self.amina, "post", f"{MANAGE}/courses/{self.course.pk}/submit/")
        rev = CourseRevision.objects.get(course=self.course)
        with self.captureOnCommitCallbacks(execute=True):
            self.api(self.admin, "post", f"{ADMIN}/revisions/{rev.pk}/reject/",
                     {"reason": "Other", "message": "The new title does not describe the course."})
        note = self.notes(self.amina, T.COURSE_REJECTED).get()
        self.assertIn("Students still see the approved version", note.detail)

    def test_archived_course_tells_enrolled_students(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.api(self.admin, "post", f"{MANAGE}/courses/{self.course.pk}/archive/").status_code, 200)
        note = self.notes(self.student, T.COURSE_ARCHIVED).get()
        self.assertEqual((note.link, note.target_title), ("my-courses.html", self.course.title))
        self.assertEqual(self.notes(self.other, T.COURSE_ARCHIVED).count(), 1)
        self.assertEqual(self.notes(self.amina, T.COURSE_ARCHIVED).count(), 1)
        # Archived courses stay available to enrolled students (Phase 8 decision).
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/courses/{self.course.pk}/").status_code, 200)


class AccountEventsTests(CommFixture):
    def test_application_decisions(self):
        applicant = User.objects.create_user("yusuf.w@mail.so", "x", first_name="Yusuf", role="instructor", status="pending")
        with self.captureOnCommitCallbacks(execute=True):
            self.api(self.admin, "post", f"{ADMIN}/instructor-applications/{applicant.pk}/approve/")
        self.assertEqual(self.notes(applicant, T.APPLICATION_APPROVED).count(), 1)
        self.assertIn("was approved", mail.outbox[-1].subject)
        declined = User.objects.create_user("asha@mail.so", "x", first_name="Asha", role="instructor", status="pending")
        with self.captureOnCommitCallbacks(execute=True):
            self.api(self.admin, "post", f"{ADMIN}/instructor-applications/{declined.pk}/decline/", {"reason": "Too little experience"})
        self.assertIn("stays open as a student account", mail.outbox[-1].body)
        self.assertIn("Reason: Too little experience", mail.outbox[-1].body)

    def test_user_with_history_is_anonymised(self):
        self.api(self.student, "get", f"{API}/notifications/")
        r = self.api(self.admin, "delete", f"{ADMIN}/users/{self.other.pk}/")
        self.assertEqual(r.json(), {"result": "anonymised"})
        self.other.refresh_from_db()
        self.assertEqual((self.other.full_name, self.other.email, self.other.status),
                         ("Deleted user", f"deleted-{self.other.pk}@invalid", "suspended"))
        self.assertIsNotNone(self.other.deleted_at)
        self.assertFalse(self.other.has_usable_password())
        self.assertTrue(self.other.enrollments.exists())                       # history kept
        rows = self.api(self.admin, "get", f"{ADMIN}/users/?pageSize=100").json()["results"]
        self.assertNotIn(self.other.pk, [r["id"] for r in rows])
        self.assertEqual(self.api(self.admin, "delete", f"{ADMIN}/users/{self.amina.pk}/").status_code, 409)  # owns courses
        self.assertTrue(Lesson.objects.filter(module__course=self.course).exists())
