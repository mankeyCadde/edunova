"""Communication (Phase 10): announcements, notifications, lesson Q&A and student–instructor messages.

Privacy rules (enforced by the services and views, tested):
* A notification belongs to one recipient; a message to its sender and recipient. No endpoint takes
  another user's id to read them.
* Announcements reach only students enrolled in the targeted courses, and only once published.
* Q&A is visible to the course's enrolled students and the people who manage the course.

Duplicate protection: every notification carries a `key` naming the event that caused it
(e.g. "grade:12", "deadline:4:2026-12-10T20:59:59+00:00:1d"); (recipient, key) is unique, so a signal
or a command that runs twice cannot notify twice.
"""
from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.courses.models import Course, Lesson

TITLE_MAX = 80
ANNOUNCEMENT_BODY_MIN = 20
ANNOUNCEMENT_BODY_MAX = 5000
QA_BODY_MIN = 5
QA_BODY_MAX = 3000
SUBJECT_MAX = 150
MESSAGE_BODY_MAX = 5000


class Announcement(models.Model):
    class Priority(models.TextChoices):
        NORMAL = "normal", "Normal"
        IMPORTANT = "important", "Important"

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                               related_name="announcements")
    author_name = models.CharField(max_length=150)
    # What the author picked: one course, or empty = "All my courses" (resolved into target_courses when saved).
    course = models.ForeignKey(Course, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    target_courses = models.ManyToManyField(Course, related_name="announcements")
    title = models.CharField(max_length=TITLE_MAX)
    body = models.TextField(max_length=ANNOUNCEMENT_BODY_MAX)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    publish_at = models.DateTimeField(db_index=True, help_text="Students see it from this moment (UTC).")
    send_email = models.BooleanField(default=False)
    delivered_at = models.DateTimeField(null=True, blank=True, db_index=True,
                                        help_text="When the notifications (and emails) went out. Set once.")
    recipients_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-publish_at", "-pk")
        constraints = [
            models.CheckConstraint(condition=Q(priority__in=["normal", "important"]), name="announcement_priority_valid"),
            models.CheckConstraint(condition=~Q(title=""), name="announcement_title_not_blank"),
            models.CheckConstraint(condition=Q(delivered_at__isnull=True) | Q(delivered_at__gte=F("publish_at")),
                                   name="announcement_delivered_after_publish"),
        ]

    def __str__(self):
        return self.title


class AnnouncementRead(models.Model):
    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name="reads")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("announcement", "user"), name="announcement_read_once")]


class Notification(models.Model):
    class Type(models.TextChoices):
        ANNOUNCEMENT = "announcement", "New announcement"
        GRADE = "grade", "Assignment graded"
        RESUBMISSION = "resubmission", "Resubmission requested"
        DEADLINE = "deadline", "Deadline reminder"
        CERTIFICATE = "certificate", "Certificate earned"
        COURSE_SUBMITTED = "course_submitted", "Course submitted for review"
        COURSE_APPROVED = "course_approved", "Course approved"
        COURSE_REJECTED = "course_rejected", "Course rejected"
        ENROLLMENT = "enrollment", "New student enrolled"
        SUBMISSION = "submission", "New assignment submission"
        QA_QUESTION = "qa_question", "New question"
        QA_REPLY = "qa_reply", "New Q&A reply"
        MESSAGE = "message", "New message"
        APPLICATION_APPROVED = "application_approved", "Instructor application approved"
        APPLICATION_DECLINED = "application_declined", "Instructor application declined"
        COURSE_ARCHIVED = "course_archived", "Course archived"

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    type = models.CharField(max_length=24, choices=Type.choices)
    key = models.CharField(max_length=160, help_text="The event that caused it; unique per recipient (no duplicates).")
    # Shown as: <strong>actor_name</strong> message <strong>target_title</strong> detail (all plain text, escaped).
    actor_name = models.CharField(max_length=150, blank=True)
    message = models.CharField(max_length=200)
    target_title = models.CharField(max_length=200, blank=True)
    detail = models.CharField(max_length=200, blank=True)
    link = models.CharField(max_length=200, blank=True,
                            help_text="A page relative to the recipient's area, e.g. assignments.html?id=3. Never a URL.")
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = [models.Index(fields=("recipient", "is_read"), name="notification_unread_idx")]
        constraints = [
            models.UniqueConstraint(fields=("recipient", "key"), name="notification_once_per_event"),
            models.CheckConstraint(condition=Q(is_read=False, read_at__isnull=True) | Q(is_read=True, read_at__isnull=False),
                                   name="notification_read_consistent"),
            # Links are relative page paths, never absolute URLs or scheme links (also checked in the service).
            models.CheckConstraint(condition=~Q(link__contains=":") & ~Q(link__startswith="/") & ~Q(link__contains="\\"),
                                   name="notification_link_relative"),
        ]

    def __str__(self):
        return f"{self.type} → {self.recipient_id}"


class DiscussionThread(models.Model):
    """A student's (or instructor's) question on a lesson."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="threads")
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="threads")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="threads")
    body = models.TextField(max_length=QA_BODY_MAX)
    replies_count = models.PositiveIntegerField(default=0)
    likes_count = models.PositiveIntegerField(default=0)
    answered_at = models.DateTimeField(null=True, blank=True, help_text="First reply by someone who manages the course.")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [models.CheckConstraint(condition=~Q(body=""), name="thread_body_not_blank")]


class DiscussionReply(models.Model):
    thread = models.ForeignKey(DiscussionThread, on_delete=models.CASCADE, related_name="replies")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="thread_replies")
    body = models.TextField(max_length=QA_BODY_MAX)
    is_instructor = models.BooleanField(default=False, help_text="The author managed the course when replying.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [models.CheckConstraint(condition=~Q(body=""), name="reply_body_not_blank")]


class ThreadLike(models.Model):
    thread = models.ForeignKey(DiscussionThread, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("thread", "user"), name="thread_like_once")]


class Message(models.Model):
    """A private message between a student and an instructor of one of the student's courses."""

    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sent_messages")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="received_messages")
    subject = models.CharField(max_length=SUBJECT_MAX)
    body = models.TextField(max_length=MESSAGE_BODY_MAX)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("created_at", "pk")
        indexes = [models.Index(fields=("recipient", "read_at"), name="message_unread_idx")]
        constraints = [
            models.CheckConstraint(condition=~Q(sender=F("recipient")), name="message_not_to_self"),
            models.CheckConstraint(condition=~Q(subject="") & ~Q(body=""), name="message_not_blank"),
        ]
