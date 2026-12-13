"""Phase 10: notifications (events, preferences, no duplicates), announcements (targeting, scheduling, time
zones, email), deadline reminders, lesson Q&A, student–instructor messages, and the privacy rules behind
them. BACKEND_PROGRESS.md §4.11."""
import smtplib
from datetime import datetime, timedelta, timezone as dt_timezone
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import RequestFactory, override_settings
from django.utils import timezone

from apps.accounts.services import instructor_application_decided
from apps.assignments.models import Submission
from apps.assignments.services import submission_graded
from apps.assignments.tests.test_assignments import LEARN, MANAGE, AssignmentFixture
from apps.communication import services
from apps.communication.models import (Announcement, AnnouncementRead, DiscussionThread, Message, Notification,
                                       ThreadLike)
from apps.core.models import AuditLog, PlatformSettings
from apps.courses import workflow
from apps.courses.models import Lesson
from apps.learning import services as learning
from apps.learning.models import Enrollment

API = "/api/v1"
T = Notification.Type
UTC = dt_timezone.utc


class CommFixture(AssignmentFixture):
    """The Phase 9 fixture (Amina's published course, two enrolled students) plus helpers."""

    def setUp(self):
        super().setUp()
        self.video = Lesson.objects.filter(module__course=self.course, type="video").order_by("module__order").first()
        self.farah_course = self.make_course("Data Analysis Course", instructor=self.farah)
        self.outsider = self.make_user("outsider@mail.so", "Ifrah", "Jama")
        learning.enroll(self.outsider, self.farah_course.pk)

    def make_user(self, email, first, last, role="student"):
        from django.contrib.auth import get_user_model
        return get_user_model().objects.create_user(email, "x", first_name=first, last_name=last, role=role)

    def notes(self, user, type_=None):
        qs = Notification.objects.filter(recipient=user)
        return qs.filter(type=type_) if type_ else qs

    def prefs(self, user, **values):
        for k, v in values.items():
            setattr(user.preferences, k, v)
        user.preferences.save()

    def announce(self, user=None, **data):
        body = {"course": self.course.pk, "title": "Live Q&A on Thursday",
                "body": "Join me on Thursday at 7 PM for a live session about Flexbox and Grid.", **data}
        with self.captureOnCommitCallbacks(execute=True):
            return self.api(user or self.amina, "post", f"{MANAGE}/announcements/", body)


# --- Notification service -----------------------------------------------------------------------------------------------

class NotificationServiceTests(CommFixture):
    def test_one_notification_per_event_key(self):
        first = services.notify(self.student, T.CERTIFICATE, key="certificate:1", message="x", link="progress.html")
        second = services.notify(self.student, T.CERTIFICATE, key="certificate:1", message="x", link="progress.html")
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(self.notes(self.student, T.CERTIFICATE).count(), 1)

    def test_database_refuses_a_duplicate_key(self):
        services.notify(self.student, T.MESSAGE, key="message:1", message="x")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.create(recipient=self.student, type=T.MESSAGE, key="message:1", message="y")

    def test_links_are_relative_pages_only(self):
        for bad in ("https://evil.example/x", "javascript:alert(1)", "/student/x.html", "//evil.example",
                    "assignments.html?id=<script>", "../admin/users.html"):
            with self.assertRaises(ValueError, msg=bad):
                services.notify(self.student, T.MESSAGE, key=f"k:{bad}", message="x", link=bad)
        with self.assertRaises(IntegrityError), transaction.atomic():  # the database refuses them too
            Notification.objects.create(recipient=self.student, type=T.MESSAGE, key="raw", message="x",
                                        link="javascript:alert(1)")
        self.assertIsNotNone(services.notify(self.student, T.QA_REPLY, key="ok", message="x",
                                             link="learning.html?course=1&lesson=2#qa") or True)

    def test_preferences_and_inactive_accounts(self):
        self.prefs(self.student, notify_grades=False)
        self.assertIsNone(services.notify(self.student, T.GRADE, key="grade:1", message="x"))
        self.assertIsNone(services.notify(self.student, T.QA_REPLY, key="qa:1", message="x"))  # off by default
        self.prefs(self.student, notify_qa_replies=True)
        self.assertIsNotNone(services.notify(self.student, T.QA_REPLY, key="qa:1", message="x"))
        self.other.status = "suspended"
        self.other.save()
        self.assertIsNone(services.notify(self.other, T.MESSAGE, key="m:1", message="x"))


class NotificationApiTests(CommFixture):
    def setUp(self):
        super().setUp()
        for i in range(25):
            services.notify(self.student, T.MESSAGE, key=f"m:{i}", message=f"note {i}")
        services.notify(self.other, T.MESSAGE, key="m:x", message="NOT-FOR-STUDENT")

    def test_list_is_paginated_private_and_counts_unread(self):
        r = self.api(self.student, "get", f"{API}/notifications/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Cache-Control"], "private, no-store")
        body = r.json()
        self.assertEqual((body["count"], len(body["results"]), body["unread"]), (25, 20, 25))
        self.assertNotIn("NOT-FOR-STUDENT", r.content.decode())
        self.assertLessEqual({"id", "type", "actorName", "message", "targetTitle", "detail", "link", "isRead",
                              "createdAt", "icon", "tone"}, set(body["results"][0]))
        page2 = self.api(self.student, "get", f"{API}/notifications/?page=2").json()
        self.assertEqual(len(page2["results"]), 5)
        self.assertEqual(len(self.api(self.student, "get", f"{API}/notifications/?pageSize=5").json()["results"]), 5)

    def test_mark_read_only_own(self):
        mine = self.notes(self.student).first()
        theirs = self.notes(self.other).first()
        self.assertEqual(self.api(self.student, "post", f"{API}/notifications/{theirs.pk}/read/").status_code, 404)
        theirs.refresh_from_db()
        self.assertFalse(theirs.is_read)
        r = self.api(self.student, "post", f"{API}/notifications/{mine.pk}/read/")
        self.assertTrue(r.json()["isRead"])
        self.assertEqual(self.api(self.student, "get", f"{API}/notifications/summary/").json()["unread"], 24)
        self.assertEqual(len(self.api(self.student, "get", f"{API}/notifications/?unread=1&pageSize=50").json()["results"]), 24)

    def test_read_all_touches_only_mine(self):
        self.assertEqual(self.api(self.student, "post", f"{API}/notifications/read-all/").json()["updated"], 25)
        self.assertEqual(self.notes(self.student).filter(is_read=False).count(), 0)
        self.assertEqual(self.notes(self.other).filter(is_read=False).count(), 1)

    def test_signed_in_users_only(self):
        anon = self.client_for(None)
        self.assertEqual(anon.get(f"{API}/notifications/").status_code, 401)
        self.assertEqual(self.api(None, "post", f"{API}/notifications/read-all/", client=anon).status_code, 401)


# --- Events from earlier phases -----------------------------------------------------------------------------------------

class EventTests(CommFixture):
    def test_enrollment_notifies_the_instructor_once(self):
        newcomer = self.make_user("new@mail.so", "Omar", "Gedi")
        with self.captureOnCommitCallbacks(execute=True):
            learning.enroll(newcomer, self.course.pk)
        n = self.notes(self.amina, T.ENROLLMENT).get()
        self.assertEqual((n.actor_name, n.target_title, n.link), ("Omar Gedi", self.course.title, "students.html"))
        learning.student_enrolled.send(sender=Enrollment, enrollment=Enrollment.objects.get(student=newcomer))
        self.assertEqual(self.notes(self.amina, T.ENROLLMENT).count(), 1)

    def test_grading_regrading_and_the_notify_switch(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.submit_work()
        self.assertEqual(self.notes(self.amina, T.SUBMISSION).count(), 1)
        sub = self.latest()
        with self.captureOnCommitCallbacks(execute=True):
            self.grade(sub, 80)
        n = self.notes(self.student, T.GRADE).get()
        self.assertEqual((n.message, n.target_title, n.detail), ("Your assignment", "Portfolio Page", "was graded: 80/100"))
        self.assertEqual(n.link, f"assignments.html?id={self.assignment.pk}")
        submission_graded.send(sender=Submission, submission=sub, notify=True)  # delivered twice: still one
        self.assertEqual(self.notes(self.student, T.GRADE).count(), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.grade(sub, 90)
        self.assertEqual(self.notes(self.student, T.GRADE).count(), 2)
        self.assertTrue(self.notes(self.student, T.GRADE).filter(detail="was updated: 90/100").exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.grade(sub, 70, notify=False)
        self.assertEqual(self.notes(self.student, T.GRADE).count(), 2)

    def test_grade_preference_respected(self):
        self.prefs(self.student, notify_grades=False)
        with self.captureOnCommitCallbacks(execute=True):
            self.submit_work()
            self.grade(self.latest(), 80)
        self.assertFalse(self.notes(self.student, T.GRADE).exists())

    def test_resubmission_request(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.submit_work()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.api(self.amina, "post", f"{MANAGE}/submissions/{self.latest().pk}/request-resubmission/",
                         {"note": "Please add a README."})
        self.assertEqual(r.status_code, 200, r.content)
        n = self.notes(self.student, T.RESUBMISSION).get()
        self.assertEqual(n.actor_name, "Amina Yusuf")
        self.assertIn("new deadline", n.detail)

    def test_course_review_decisions(self):
        draft = self.make_course("Pending Course", status="draft")
        with self.captureOnCommitCallbacks(execute=True):
            workflow.submit(draft, self.amina)
        self.assertEqual(self.notes(self.admin, T.COURSE_SUBMITTED).count(), 1)
        with self.captureOnCommitCallbacks(execute=True):
            workflow.reject(draft, self.admin, reason="quality", message="Add more lessons.")
        self.assertIn("was not approved", self.notes(self.amina, T.COURSE_REJECTED).get().detail)
        with self.captureOnCommitCallbacks(execute=True):
            workflow.submit(draft, self.amina)
        self.assertEqual(self.notes(self.admin, T.COURSE_SUBMITTED).count(), 2)  # a new submission is a new event
        with self.captureOnCommitCallbacks(execute=True):
            workflow.approve(draft, self.admin)
        self.assertEqual(self.notes(self.amina, T.COURSE_APPROVED).get().target_title, "Pending Course")

    def test_direct_publish_without_approval_notifies_nobody(self):
        PlatformSettings.objects.filter(pk=1).update(course_approval_required=False)
        from apps.core.services import clear_platform_settings_cache
        clear_platform_settings_cache()
        draft = self.make_course("Self Published", status="draft")
        with self.captureOnCommitCallbacks(execute=True):
            workflow.submit(draft, self.amina)
        self.assertFalse(self.notes(self.amina, T.COURSE_APPROVED).exists())
        self.assertFalse(self.notes(self.admin, T.COURSE_SUBMITTED).exists())

    def test_certificate_signal_for_phase_12(self):
        for _ in range(2):
            learning.certificate_earned.send(sender=Enrollment, enrollment=self.enrollment, code="EDN-1")
        n = self.notes(self.student, T.CERTIFICATE).get()
        self.assertEqual((n.target_title, n.link), (self.course.title, "progress.html"))

    def test_instructor_application_decisions(self):
        applicant = self.make_user("yusuf@mail.so", "Yusuf", "Warsame", role="instructor")
        applicant.status = "active"
        applicant.save()
        with self.captureOnCommitCallbacks(execute=True):
            instructor_application_decided.send(sender=type(applicant), user=applicant, approved=True, by=self.admin)
            instructor_application_decided.send(sender=type(applicant), user=applicant, approved=True, by=self.admin)
        self.assertEqual(self.notes(applicant, T.APPLICATION_APPROVED).count(), 1)
        self.assertEqual([m.to for m in mail.outbox], [["yusuf@mail.so"]])
        declined = self.make_user("no@mail.so", "Ali", "Nur", role="instructor")
        declined.status = "suspended"
        declined.save()
        with self.captureOnCommitCallbacks(execute=True):
            instructor_application_decided.send(sender=type(declined), user=declined, approved=False, by=self.admin,
                                                reason="Missing teaching experience.")
        self.assertFalse(self.notes(declined).exists())  # can't sign in: email only
        self.assertIn("Missing teaching experience.", mail.outbox[-1].body)

    def test_django_admin_approval_sends_the_signal(self):
        from django.contrib.admin.sites import site
        from apps.accounts.admin import UserAdmin
        applicant = self.make_user("pending@mail.so", "Hodan", "Ali", role="instructor")
        applicant.status = "pending"
        applicant.save()
        applicant.status = "active"
        request = RequestFactory().post("/")
        request.user = self.admin
        form = mock.Mock(changed_data=["status"])
        with self.captureOnCommitCallbacks(execute=True):
            UserAdmin(type(applicant), site).save_model(request, applicant, form, True)
        self.assertTrue(self.notes(applicant, T.APPLICATION_APPROVED).exists())


# --- Announcements -----------------------------------------------------------------------------------------------------

class AnnouncementTests(CommFixture):
    def test_reaches_enrolled_students_of_that_course_only(self):
        r = self.announce(sendEmail=True, priority="important")
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual((body["scheduled"], body["allCourses"]), (False, False))
        self.assertEqual(Announcement.objects.get(pk=body["id"]).recipients_count, 2)
        for user in (self.student, self.other):
            n = self.notes(user, T.ANNOUNCEMENT).get()
            self.assertEqual((n.actor_name, n.target_title, n.detail), ("Amina Yusuf", self.course.title,
                                                                         "Live Q&A on Thursday"))
            self.assertEqual(n.link, f"notifications.html?announcement={body['id']}")
        self.assertFalse(self.notes(self.outsider, T.ANNOUNCEMENT).exists())
        self.assertFalse(self.notes(self.amina, T.ANNOUNCEMENT).exists())
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["fartun@mail.so", "student@edunova.so"])
        self.assertTrue(all(len(m.to) == 1 and not m.cc and not m.bcc for m in mail.outbox))
        self.assertTrue(mail.outbox[0].subject.startswith("[Important]"))
        self.assertEqual(AuditLog.objects.filter(action="announcement.created").count(), 1)

    def test_no_email_unless_asked_and_preferences_respected(self):
        self.prefs(self.other, notify_announcements=False)
        self.announce(sendEmail=True)
        self.assertEqual([m.to for m in mail.outbox], [["student@edunova.so"]])
        self.assertFalse(self.notes(self.other, T.ANNOUNCEMENT).exists())
        mail.outbox.clear()
        self.announce(title="Second one")
        self.assertEqual(mail.outbox, [])

    def test_all_my_courses(self):
        second = self.make_course("Advanced Course")
        third = self.make_user("third@mail.so", "Sagal", "Hirsi")
        learning.enroll(third, second.pk)
        self.make_course("Draft Course", status="draft")
        r = self.announce(course=None)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(sorted(c["title"] for c in r.json()["courses"]), ["Advanced Course", "Complete Web Basics Course"])
        self.assertEqual(Announcement.objects.get(pk=r.json()["id"]).recipients_count, 3)
        self.assertFalse(self.notes(self.outsider).filter(type=T.ANNOUNCEMENT).exists())

    def test_who_may_announce(self):
        self.assertEqual(self.announce(course=self.farah_course.pk).status_code, 400)  # not her course
        self.assertEqual(self.announce(user=self.student).status_code, 403)
        self.assertEqual(self.api(None, "post", f"{MANAGE}/announcements/", {}, client=self.client_for(None)).status_code, 401)
        self.assertEqual(self.announce(user=self.admin).status_code, 201)  # admins may post to any course
        self.assertEqual(self.announce(extra="x").status_code, 400)
        self.assertEqual(self.announce(body="too short").status_code, 400)
        self.assertEqual(self.announce(title="x" * 81).status_code, 400)
        courses = self.api(self.amina, "get", f"{MANAGE}/announcements/courses/").json()
        self.assertEqual([c["id"] for c in courses], [self.course.pk])

    def test_scheduled_announcement_is_hidden_then_delivered_once(self):
        at = timezone.now() + timedelta(hours=5)
        r = self.announce(publishAt=at.isoformat(), sendEmail=True)
        self.assertEqual(r.status_code, 201, r.content)
        ann = Announcement.objects.get(pk=r.json()["id"])
        self.assertTrue(r.json()["scheduled"])
        self.assertIsNone(ann.delivered_at)
        self.assertFalse(Notification.objects.filter(type=T.ANNOUNCEMENT).exists())
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/announcements/").json(), [])
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/announcements/{ann.pk}/").status_code, 404)
        self.assertEqual(mail.outbox, [])
        later = at + timedelta(minutes=1)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(services.deliver_due_announcements(now=later, background_email=False), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(services.deliver(ann.pk, later + timedelta(minutes=1)), 0)  # second run: nothing
            self.assertEqual(services.deliver_due_announcements(now=later), 0)
        self.assertEqual(Notification.objects.filter(type=T.ANNOUNCEMENT).count(), 2)
        self.assertEqual(len(mail.outbox), 2)

    def test_publish_command(self):
        at = timezone.now() + timedelta(seconds=2)
        ann_id = self.announce(publishAt=at.isoformat()).json()["id"]
        out = StringIO()
        with mock.patch("django.utils.timezone.now", return_value=at + timedelta(seconds=1)):
            call_command("publish_announcements", stdout=out)
        self.assertIn("delivered: 1", out.getvalue())
        self.assertIsNotNone(Announcement.objects.get(pk=ann_id).delivered_at)

    def test_time_zones(self):
        at = (timezone.now() + timedelta(days=30)).astimezone(dt_timezone(timedelta(hours=3))).replace(
            hour=8, minute=0, second=0, microsecond=0)
        r = self.announce(publishAt=at.isoformat())  # 08:00 in Mogadishu (+03:00)
        self.assertEqual(r.status_code, 201, r.content)
        stored = Announcement.objects.get(pk=r.json()["id"]).publish_at
        self.assertEqual((stored, stored.astimezone(UTC).hour), (at, 5))
        self.assertEqual(self.announce(publishAt=at.replace(tzinfo=None).isoformat()).status_code, 400)  # no offset: ambiguous
        past = (timezone.now() - timedelta(hours=1)).isoformat()
        self.assertEqual(self.announce(publishAt=past).status_code, 400)
        self.assertEqual(self.announce(publishAt=(timezone.now() + timedelta(days=400)).isoformat()).status_code, 400)

    def test_student_reads_and_instructor_sees_read_counts(self):
        ann_id = self.announce().json()["id"]
        rows = self.api(self.student, "get", f"{LEARN}/announcements/").json()
        self.assertEqual(([a["id"] for a in rows], rows[0]["isRead"]), ([ann_id], False))
        r = self.api(self.student, "get", f"{LEARN}/announcements/{ann_id}/")
        self.assertTrue(r.json()["isRead"])
        self.assertTrue(self.notes(self.student, T.ANNOUNCEMENT).get().is_read)  # the bell follows
        self.api(self.student, "get", f"{LEARN}/announcements/{ann_id}/")
        self.assertEqual(AnnouncementRead.objects.count(), 1)
        self.assertEqual(self.api(self.outsider, "get", f"{LEARN}/announcements/{ann_id}/").status_code, 404)
        self.assertEqual(self.api(self.amina, "get", f"{LEARN}/announcements/").status_code, 403)
        listed = self.api(self.amina, "get", f"{MANAGE}/announcements/").json()
        self.assertEqual((listed[0]["readsCount"], listed[0]["recipientsCount"]), (1, 2))
        self.assertEqual(self.api(self.farah, "get", f"{MANAGE}/announcements/").json(), [])

    def test_delete(self):
        ann_id = self.announce().json()["id"]
        self.assertEqual(self.api(self.farah, "delete", f"{MANAGE}/announcements/{ann_id}/").status_code, 404)
        self.assertEqual(self.api(self.amina, "delete", f"{MANAGE}/announcements/{ann_id}/").status_code, 204)
        self.assertFalse(Notification.objects.filter(type=T.ANNOUNCEMENT).exists())
        self.assertEqual(self.api(self.student, "get", f"{LEARN}/announcements/").json(), [])
        self.assertEqual(AuditLog.objects.filter(action="announcement.deleted").count(), 1)


# --- Deadline reminders ------------------------------------------------------------------------------------------------

class DeadlineReminderTests(CommFixture):
    def setUp(self):
        super().setUp()
        # Due 2030-01-10 23:59:59 in Mogadishu (UTC+3) = 20:59:59 UTC.
        self.due = datetime(2030, 1, 10, 20, 59, 59, tzinfo=UTC)
        Submission.objects.all().delete()
        self.assignment.due_at = self.due
        self.assignment.save()

    def run_at(self, now, **kw):
        with self.captureOnCommitCallbacks(execute=True):
            return services.send_deadline_reminders(now, **kw)

    def test_three_days_then_one_day_never_twice(self):
        now = self.due - timedelta(days=2, hours=12)
        counts = self.run_at(now)
        self.assertEqual(counts["notified"], 2)  # both enrolled students, nothing submitted yet
        n = self.notes(self.student, T.DEADLINE).get()
        self.assertEqual((n.target_title, n.link), ("Portfolio Page", f"assignments.html?id={self.assignment.pk}"))
        self.assertTrue(n.detail.startswith("is due in 2 days · Jan 10, 23:59 (Africa/Mogadishu)"), n.detail)
        self.assertEqual(self.run_at(now + timedelta(hours=3))["notified"], 0)  # daily job ran twice
        self.assertEqual(self.run_at(self.due - timedelta(hours=10))["notified"], 2)  # the 1-day reminder
        self.assertEqual(self.run_at(self.due - timedelta(hours=2))["notified"], 0)
        self.assertEqual(self.notes(self.student, T.DEADLINE).count(), 2)
        self.assertEqual(len(mail.outbox), 4)
        self.assertTrue(all(len(m.to) == 1 for m in mail.outbox))

    def test_days_are_counted_in_the_platform_time_zone(self):
        # 22:00 UTC on Jan 9 is already 01:00 on Jan 10 in Mogadishu: the deadline is "today", not "tomorrow".
        self.run_at(datetime(2030, 1, 9, 22, 0, tzinfo=UTC))
        self.assertTrue(self.notes(self.student, T.DEADLINE).get().detail.startswith("is due today"))
        PlatformSettings.objects.filter(pk=1).update(timezone="UTC")
        from apps.core.services import clear_platform_settings_cache
        clear_platform_settings_cache()
        self.assertEqual(services.due_phrase(self.due, datetime(2030, 1, 9, 22, 0, tzinfo=UTC),
                                             services._platform_zone()), "is due tomorrow")

    def test_only_students_who_still_have_to_submit(self):
        self.assignment.due_at = timezone.now() + timedelta(days=2)
        self.assignment.save()
        with self.captureOnCommitCallbacks(execute=True):
            self.submit_work(self.other)
        self.prefs(self.student, notify_deadlines=False)
        self.assertEqual(self.run_at(timezone.now())["notified"], 0)
        self.prefs(self.student, notify_deadlines=True)
        self.assertEqual(self.run_at(timezone.now())["notified"], 1)
        self.assertFalse(self.notes(self.other, T.DEADLINE).exists())

    def test_moved_deadline_is_reminded_again_and_closed_assignments_are_skipped(self):
        now = self.due - timedelta(hours=20)
        self.assertEqual(self.run_at(now)["notified"], 2)
        self.assignment.due_at = self.due + timedelta(hours=6)
        self.assignment.save()
        self.assertEqual(self.run_at(now)["notified"], 2)
        self.assignment.is_active = False
        self.assignment.save()
        self.assignment.due_at = self.due + timedelta(hours=12)
        self.assignment.save()
        self.assertEqual(self.run_at(now)["notified"], 0)

    def test_command(self):
        out = StringIO()
        with mock.patch("django.utils.timezone.now", return_value=self.due - timedelta(hours=5)):
            call_command("send_deadline_reminders", "--no-email", stdout=out)
        self.assertIn("2 sent, 0 emailed", out.getvalue())
        self.assertEqual(mail.outbox, [])


# --- Q&A ---------------------------------------------------------------------------------------------------------------

class QaTests(CommFixture):
    def ask(self, user=None, body="What is the difference between align-items and align-content?", lesson=None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.api(user or self.student, "post", f"{API}/qa/lessons/{(lesson or self.video).pk}/threads/",
                            {"body": body})

    def test_enrolled_student_asks_and_the_instructor_is_told(self):
        r = self.ask()
        self.assertEqual(r.status_code, 201, r.content)
        thread = r.json()
        self.assertEqual((thread["author"]["name"], thread["answered"], thread["canDelete"]), ("Abdirahman Ali", False, True))
        n = self.notes(self.amina, T.QA_QUESTION).get()
        self.assertEqual(n.link, f"questions.html?thread={thread['id']}")
        rows = self.api(self.other, "get", f"{API}/qa/lessons/{self.video.pk}/threads/").json()
        self.assertEqual(([t["id"] for t in rows], rows[0]["canDelete"]), ([thread["id"]], False))

    def test_outsiders_cannot_read_or_write(self):
        tid = self.ask().json()["id"]
        url = f"{API}/qa/lessons/{self.video.pk}/threads/"
        self.assertEqual(self.api(self.outsider, "get", url).status_code, 403)
        self.assertEqual(self.ask(self.outsider).status_code, 403)
        for method, path in (("get", f"qa/threads/{tid}/"), ("post", f"qa/threads/{tid}/replies/"),
                             ("put", f"qa/threads/{tid}/like/"), ("delete", f"qa/threads/{tid}/")):
            data = None if method == "get" else {"body": "Let me in please"}
            self.assertEqual(self.api(self.outsider, method, f"{API}/{path}", data).status_code, 404, (method, path))
            self.assertEqual(self.api(self.farah, method, f"{API}/{path}", data).status_code, 404, (method, path))
        self.assertEqual(self.client_for(None).get(url).status_code, 401)
        self.assertTrue(DiscussionThread.objects.filter(pk=tid).exists())

    def test_instructor_answer_and_reply_notifications(self):
        tid = self.ask().json()["id"]
        with self.captureOnCommitCallbacks(execute=True):
            r = self.api(self.amina, "post", f"{API}/qa/threads/{tid}/replies/",
                         {"body": "align-items works per line; align-content distributes the lines."})
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertTrue(body["answered"])
        self.assertTrue(body["replies"][0]["isInstructor"])
        self.assertFalse(self.notes(self.student, T.QA_REPLY).exists())  # "Q&A replies" is off by default
        self.prefs(self.student, notify_qa_replies=True)
        with self.captureOnCommitCallbacks(execute=True):
            self.api(self.other, "post", f"{API}/qa/threads/{tid}/replies/", {"body": "Thanks, this helped me too."})
        n = self.notes(self.student, T.QA_REPLY).get()
        self.assertEqual((n.actor_name, n.link), ("Fartun Mohamud",
                                                  f"learning.html?course={self.course.pk}&lesson={self.video.pk}#qa"))
        self.assertFalse(DiscussionThread.objects.get(pk=tid).replies.filter(author=self.other, is_instructor=True).exists())

    def test_likes_are_idempotent(self):
        tid = self.ask().json()["id"]
        for _ in range(2):
            r = self.api(self.other, "put", f"{API}/qa/threads/{tid}/like/")
        self.assertEqual(r.json(), {"likesCount": 1, "likedByMe": True})
        self.api(self.student, "put", f"{API}/qa/threads/{tid}/like/")
        self.assertEqual(self.api(self.other, "delete", f"{API}/qa/threads/{tid}/like/").json()["likesCount"], 1)
        self.assertEqual(ThreadLike.objects.count(), 1)

    def test_deleting_and_moderation(self):
        tid = self.ask().json()["id"]
        self.assertEqual(self.api(self.other, "delete", f"{API}/qa/threads/{tid}/").status_code, 403)
        reply = self.api(self.other, "post", f"{API}/qa/threads/{tid}/replies/", {"body": "Me too, same question."}).json()
        rid = reply["replies"][0]["id"]
        self.assertEqual(self.api(self.student, "delete", f"{API}/qa/replies/{rid}/").status_code, 403)
        self.assertEqual(self.api(self.amina, "delete", f"{API}/qa/replies/{rid}/").status_code, 204)
        self.assertEqual(AuditLog.objects.filter(action="qa.removed").count(), 1)
        self.assertEqual(DiscussionThread.objects.get(pk=tid).replies_count, 0)
        self.assertEqual(self.api(self.student, "delete", f"{API}/qa/threads/{tid}/").status_code, 204)
        self.assertEqual(AuditLog.objects.filter(action="qa.removed").count(), 1)  # own post: no moderation record
        self.assertFalse(self.notes(self.amina, T.QA_QUESTION).exists())

    def test_instructor_question_list(self):
        t1 = self.ask().json()["id"]
        t2 = self.ask(self.other, body="Is Flexbox or Grid better for a full page layout?").json()["id"]
        self.api(self.amina, "post", f"{API}/qa/threads/{t1}/replies/", {"body": "See the Flexbox lesson again."})
        rows = self.api(self.amina, "get", f"{API}/qa/questions/?unanswered=1").json()
        self.assertEqual([t["id"] for t in rows], [t2])
        self.assertEqual(self.api(self.amina, "get", f"{API}/qa/questions/summary/").json(), {"unanswered": 1})
        self.assertEqual(len(self.api(self.amina, "get", f"{API}/qa/questions/?search=grid").json()), 1)
        self.assertEqual(self.api(self.farah, "get", f"{API}/qa/questions/").json(), [])
        self.assertEqual(len(self.api(self.admin, "get", f"{API}/qa/questions/").json()), 2)
        self.assertEqual(self.api(self.student, "get", f"{API}/qa/questions/").status_code, 403)

    def test_switched_off_validation_and_plain_text(self):
        self.assertEqual(self.ask(body="hi").status_code, 400)
        self.assertEqual(self.api(self.student, "post", f"{API}/qa/lessons/{self.video.pk}/threads/",
                                  {"body": "A valid question here", "pinned": True}).status_code, 400)
        r = self.ask(body="<img src=x onerror=alert(1)> is this safe?")
        self.assertEqual(r.json()["body"], "<img src=x onerror=alert(1)> is this safe?")  # stored as text, escaped by pages
        PlatformSettings.objects.filter(pk=1).update(qa_enabled=False)
        from apps.core.services import clear_platform_settings_cache
        clear_platform_settings_cache()
        self.assertEqual(self.api(self.student, "get", f"{API}/qa/lessons/{self.video.pk}/threads/").status_code, 403)
        self.assertEqual(self.api(self.amina, "get", f"{API}/qa/questions/").status_code, 403)


# --- Messages ----------------------------------------------------------------------------------------------------------

class MessageTests(CommFixture):
    def send(self, sender, recipient, subject="Your project", body="Great progress on the portfolio!"):
        with self.captureOnCommitCallbacks(execute=True):
            return self.api(sender, "post", f"{API}/messages/", {"recipient": recipient.pk, "subject": subject,
                                                                 "body": body})

    def test_conversation_between_instructor_and_student(self):
        r = self.send(self.amina, self.student)
        self.assertEqual(r.status_code, 201, r.content)
        n = self.notes(self.student, T.MESSAGE).get()
        self.assertEqual((n.actor_name, n.target_title, n.link), ("Amina Yusuf", "Your project",
                                                                  f"notifications.html?with={self.amina.pk}"))
        convs = self.api(self.student, "get", f"{API}/messages/").json()
        self.assertEqual((convs[0]["with"]["name"], convs[0]["unread"]), ("Amina Yusuf", 1))
        self.assertEqual(self.api(self.student, "get", f"{API}/notifications/summary/").json()["messages"], 1)
        thread = self.api(self.student, "get", f"{API}/messages/with/{self.amina.pk}/").json()
        self.assertEqual((len(thread["messages"]), thread["canReply"], thread["messages"][0]["mine"]), (1, True, False))
        self.assertIsNotNone(Message.objects.get().read_at)
        self.assertTrue(self.notes(self.student, T.MESSAGE).get().is_read)
        self.assertEqual(self.send(self.student, self.amina, "Re: Your project", "Thank you!").status_code, 201)
        self.assertEqual(self.notes(self.amina, T.MESSAGE).get().link, f"notifications.html?with={self.student.pk}")

    def test_only_students_and_their_instructors(self):
        self.assertEqual(self.send(self.amina, self.outsider).status_code, 404)    # not her student
        self.assertEqual(self.send(self.student, self.other).status_code, 404)     # student to student
        self.assertEqual(self.send(self.student, self.farah).status_code, 404)     # not his instructor
        self.assertEqual(self.send(self.admin, self.student).status_code, 404)     # admins: Phase 11 decides
        self.assertEqual(self.send(self.amina, self.amina).status_code, 404)
        self.other.status = "suspended"
        self.other.save()
        self.assertEqual(self.send(self.amina, self.other).status_code, 404)
        self.assertEqual(Message.objects.count(), 0)
        self.assertEqual(self.api(self.student, "post", f"{API}/messages/", {"recipient": self.amina.pk,
                                                                             "subject": "", "body": "x"}).status_code, 400)

    def test_conversations_are_private(self):
        self.send(self.amina, self.student, body="PRIVATE-TO-ABDIRAHMAN")
        seen = self.api(self.other, "get", f"{API}/messages/with/{self.amina.pk}/")
        self.assertEqual(seen.status_code, 200)  # Fartun may write to her instructor...
        self.assertEqual(seen.json()["messages"], [])  # ...but sees none of another student's messages
        self.assertNotIn("PRIVATE-TO-ABDIRAHMAN", self.api(self.other, "get", f"{API}/messages/").content.decode())
        self.assertEqual(self.api(self.outsider, "get", f"{API}/messages/with/{self.amina.pk}/").status_code, 404)
        self.assertEqual(self.api(self.farah, "get", f"{API}/messages/with/{self.student.pk}/").status_code, 404)
        self.assertIsNone(Message.objects.get().read_at)  # nobody else's read marks it read

    def test_recipients(self):
        rows = self.api(self.amina, "get", f"{API}/messages/recipients/").json()
        self.assertEqual(sorted(r["student"]["email"] for r in rows), ["fartun@mail.so", "student@edunova.so"])
        self.assertLessEqual({"enrollmentId", "student", "course", "progress", "status", "enrolledAt", "lastActiveAt"},
                             set(rows[0]))
        self.assertEqual(len(self.api(self.amina, "get", f"{API}/messages/recipients/?search=fartun").json()), 1)
        self.assertEqual([r["name"] for r in self.api(self.student, "get", f"{API}/messages/recipients/").json()],
                         ["Amina Yusuf"])
        self.assertEqual(self.api(self.admin, "get", f"{API}/messages/recipients/").json(), [])

    def test_database_rules(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Message.objects.create(sender=self.student, recipient=self.student, subject="x", body="y")


# --- Email safety ------------------------------------------------------------------------------------------------------

class EmailSafetyTests(CommFixture):
    @override_settings(EMAIL_HOST_PASSWORD="hunter2-SECRET", EMAIL_HOST_USER="smtp-user@edunova.so")
    def test_delivery_failure_logs_no_secrets_and_breaks_nothing(self):
        error = smtplib.SMTPAuthenticationError(535, b"5.7.8 auth failed for smtp-user@edunova.so hunter2-SECRET")
        with mock.patch("apps.communication.emails.get_connection") as conn, \
                self.assertLogs("apps.communication.emails", level="ERROR") as logs:
            conn.return_value.send_messages.side_effect = error
            r = self.announce(sendEmail=True)
        self.assertEqual(r.status_code, 201)
        text = "\n".join(logs.output)
        self.assertIn("SMTPAuthenticationError", text)
        for secret in ("hunter2-SECRET", "smtp-user@edunova.so", "student@edunova.so", "535"):
            self.assertNotIn(secret, text)
        self.assertEqual(Notification.objects.filter(type=T.ANNOUNCEMENT).count(), 2)  # in-app delivery unaffected

    @override_settings(SITE_URL="https://lms.example.so")
    def test_email_links_use_the_configured_site(self):
        ann_id = self.announce(sendEmail=True).json()["id"]
        self.assertIn(f"https://lms.example.so/student/notifications.html?announcement={ann_id}", mail.outbox[0].body)


# --- Demo data ----------------------------------------------------------------------------------------------------------

class DemoSeedTests(AssignmentFixture.__mro__[1]):  # a plain TestCase: the seeder builds its own data
    def test_demo_communication_is_seeded_idempotently(self):
        import os
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "Demo-Str0ng-Passw0rd!"}):
            call_command("seed_demo", stdout=StringIO())
            counts = (Announcement.objects.count(), DiscussionThread.objects.count(), Message.objects.count(),
                      Notification.objects.count())
            call_command("seed_demo", stdout=StringIO())
        self.assertEqual(counts[:3], (4, 3, 2))
        self.assertEqual(counts, (Announcement.objects.count(), DiscussionThread.objects.count(), Message.objects.count(),
                                  Notification.objects.count()))
        scheduled = Announcement.objects.get(title="Office hours next week")
        self.assertIsNone(scheduled.delivered_at)
        self.assertGreater(scheduled.publish_at, timezone.now())
        self.assertEqual(len(mail.outbox), 0)  # seeding never emails anyone
        student = Notification.objects.filter(recipient__email="student@edunova.so")
        self.assertTrue({"announcement", "grade", "message"} <= set(student.values_list("type", flat=True)))
