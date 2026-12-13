"""Communication serializers (Phase 10). Inputs are strict (unknown fields -> 400); outputs are plain functions.

All text is returned as plain text: the pages escape it. Notification links are relative page paths.
"""
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from apps.quizzes.serializers import StrictSerializer

from .models import (ANNOUNCEMENT_BODY_MAX, ANNOUNCEMENT_BODY_MIN, MESSAGE_BODY_MAX, QA_BODY_MAX, QA_BODY_MIN,
                     SUBJECT_MAX, TITLE_MAX, Announcement, Notification)

T = Notification.Type

# Icon and colour of each notification type, as in the prototype's dropdown.
LOOK = {
    T.ANNOUNCEMENT: ("bi-megaphone", "primary"), T.GRADE: ("bi-check2-circle", "success"),
    T.RESUBMISSION: ("bi-arrow-repeat", "warning"), T.DEADLINE: ("bi-clock-history", "warning"),
    T.CERTIFICATE: ("bi-award", "primary"), T.COURSE_SUBMITTED: ("bi-hourglass-split", "warning"),
    T.COURSE_APPROVED: ("bi-patch-check", "success"), T.COURSE_REJECTED: ("bi-x-octagon", "danger"),
    T.ENROLLMENT: ("bi-person-plus", "primary"), T.SUBMISSION: ("bi-upload", "warning"),
    T.QA_QUESTION: ("bi-chat-dots", "primary"), T.QA_REPLY: ("bi-chat-left-text", "primary"),
    T.MESSAGE: ("bi-envelope", "primary"), T.APPLICATION_APPROVED: ("bi-person-check", "success"),
    T.APPLICATION_DECLINED: ("bi-person-x", "danger"),
    T.COURSE_ARCHIVED: ("bi-archive", "warning"),
}


# --- Inputs ------------------------------------------------------------------------------------------------------------

class AnnouncementInput(StrictSerializer):
    course = serializers.IntegerField(min_value=1, allow_null=True, required=False,
                                      help_text="A course id, or null for all my published courses")
    title = serializers.CharField(min_length=3, max_length=TITLE_MAX, trim_whitespace=True)
    body = serializers.CharField(min_length=ANNOUNCEMENT_BODY_MIN, max_length=ANNOUNCEMENT_BODY_MAX, trim_whitespace=True)
    priority = serializers.ChoiceField(choices=Announcement.Priority.choices, required=False)
    publish_at = serializers.DateTimeField(allow_null=True, required=False,
                                           help_text="An instant with a time zone offset; empty = now")
    send_email = serializers.BooleanField(required=False, default=False)

    def to_internal_value(self, data):
        # A scheduled time without a zone is ambiguous (browser, platform or server time?): refuse it instead of
        # letting it be read in the server's zone.
        raw = data.get("publish_at") if isinstance(data, dict) else None
        if isinstance(raw, str) and raw.strip():
            parsed = parse_datetime(raw.strip())
            if parsed is not None and timezone.is_naive(parsed):
                raise serializers.ValidationError(
                    {"publish_at": ["Include a time zone offset (e.g. 2026-12-10T08:00:00+03:00)."]})
        return super().to_internal_value(data)


class QaInput(StrictSerializer):
    body = serializers.CharField(min_length=QA_BODY_MIN, max_length=QA_BODY_MAX, trim_whitespace=True)


class MessageInput(StrictSerializer):
    recipient = serializers.IntegerField(min_value=1)
    subject = serializers.CharField(min_length=1, max_length=SUBJECT_MAX, trim_whitespace=True)
    body = serializers.CharField(min_length=1, max_length=MESSAGE_BODY_MAX, trim_whitespace=True)


# --- Outputs -----------------------------------------------------------------------------------------------------------

def person(user):
    return {"id": user.pk, "name": user.full_name, "avatar_color": user.avatar_color, "role": user.role}


def notification(n):
    icon, tone = LOOK.get(n.type, ("bi-bell", "primary"))
    return {"id": n.pk, "type": n.type, "actor_name": n.actor_name, "message": n.message,
            "target_title": n.target_title, "detail": n.detail, "link": n.link, "is_read": n.is_read,
            "created_at": n.created_at, "icon": icon, "tone": tone}


def _course(c):
    return {"id": c.pk, "title": c.title}


def manage_announcement(a, now=None):
    now = now or timezone.now()
    return {"id": a.pk, "title": a.title, "body": a.body, "priority": a.priority,
            "course": _course(a.course) if a.course_id else None, "all_courses": a.course_id is None,
            "courses": [_course(c) for c in a.target_courses.all()], "publish_at": a.publish_at,
            "scheduled": a.publish_at > now, "delivered_at": a.delivered_at, "send_email": a.send_email,
            "recipients_count": a.recipients_count, "reads_count": getattr(a, "reads_count", None),
            "author_name": a.author_name, "created_at": a.created_at}


def student_announcement(a, enrolled_ids, read_ids):
    return {"id": a.pk, "title": a.title, "body": a.body, "priority": a.priority, "author_name": a.author_name,
            "publish_at": a.publish_at, "courses": [_course(c) for c in a.target_courses.all() if c.pk in enrolled_ids],
            "is_read": a.pk in read_ids}


def reply_row(r, user, manager):
    return {"id": r.pk, "body": r.body, "author": person(r.author), "is_instructor": r.is_instructor,
            "created_at": r.created_at, "can_delete": manager or r.author_id == user.pk}


def thread_row(t, user, manager, liked):
    return {"id": t.pk, "body": t.body, "author": person(t.author), "created_at": t.created_at,
            "course": _course(t.course), "lesson": {"id": t.lesson_id, "title": t.lesson.title},
            "likes_count": t.likes_count, "liked_by_me": t.pk in liked, "replies_count": t.replies_count,
            "answered": t.answered_at is not None, "answered_at": t.answered_at,
            "can_delete": manager or t.author_id == user.pk,
            "replies": [reply_row(r, user, manager) for r in t.replies.all()]}


def message_row(m, user):
    return {"id": m.pk, "subject": m.subject, "body": m.body, "created_at": m.created_at, "read_at": m.read_at,
            "mine": m.sender_id == user.pk}


def conversation_row(row, user):
    latest = row["latest"]
    return {"with": person(row["with"]), "unread": row["unread"],
            "latest": {"subject": latest.subject, "preview": latest.body[:140], "created_at": latest.created_at,
                       "mine": latest.sender_id == user.pk}}


def student_recipient(e):
    s = e.student
    return {"enrollment_id": e.pk, "student": {**person(s), "email": s.email}, "course": _course(e.course),
            "progress": e.progress, "status": e.status, "enrolled_at": e.enrolled_at,
            "last_active_at": e.last_accessed_at}


def instructor_recipient(u):
    return person(u)
