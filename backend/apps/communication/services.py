"""Communication rules (Phase 10). Views stay thin; every permission decision is made here.

Notifications
    notify() is the only way a notification is created. It skips inactive accounts and the categories a
    user switched off (profile "Email & push notifications": grades, announcements, Q&A replies,
    deadlines), refuses links that are not relative page paths, and is idempotent per (recipient, key).

Announcements
    For one course or for "All my courses" (resolved to the author's published/archived courses when
    saved). publish_at is an instant (stored in UTC); students see the announcement from then on. The
    notifications/emails are delivered exactly once: deliver() claims the row with a conditional UPDATE
    (delivered_at IS NULL) inside the transaction that writes the notifications.

Deadline reminders
    send_deadline_reminders() (daily command) reminds students who still have to submit, 3 days and 1 day
    before their deadline. Keys contain the deadline, so a re-run sends nothing and a moved deadline is
    reminded again. Day counting uses the platform time zone.

Q&A
    Readable and writable by the course's enrolled students and the people who manage the course; others
    get 404 for thread ids (no leaks) and 403 on a lesson page they can't join. Authors delete their own
    posts; course managers moderate (audited). PlatformSettings.qa_enabled switches Q&A off.

Messages
    Only between a student and an instructor who teaches one of the student's courses. A conversation is
    visible only to its two participants.
"""
import re
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.permissions import is_platform_admin
from apps.core.services import get_platform_settings
from apps.courses import workflow
from apps.courses.permissions import can_manage_course
from apps.learning import services as learning
from apps.learning.models import Enrollment

from . import emails
from .models import (Announcement, AnnouncementRead, DiscussionReply, DiscussionThread, Message, Notification,
                     ThreadLike)

User = get_user_model()
A = AuditLog.Action
T = Notification.Type
ACCESSIBLE = learning.ACCESSIBLE_STATUSES
AREA = {"student": "student", "instructor": "instructor", "admin": "admin"}

# A page of the recipient's own area (student/, instructor/ or admin/) with numeric query values only.
LINK_RE = re.compile(r"[a-z0-9][a-z0-9-]*\.html(?:\?[a-zA-Z]+=\d+(?:&[a-zA-Z]+=\d+)*)?(?:#[a-z0-9-]+)?")

# Profile switches ("Email & push notifications"). Types without a switch are always delivered.
PREFERENCE_FOR = {T.ANNOUNCEMENT: "notify_announcements", T.GRADE: "notify_grades", T.RESUBMISSION: "notify_grades",
                  T.DEADLINE: "notify_deadlines", T.QA_REPLY: "notify_qa_replies"}

SCHEDULE_MAX_DAYS = 365
REMINDER_WINDOWS = (("1d", timedelta(days=1)), ("3d", timedelta(days=3)))


# --- Notifications -----------------------------------------------------------------------------------------------------

def is_reachable(user) -> bool:
    return bool(user and user.is_active and user.status == User.Status.ACTIVE)


def wants(user, type_) -> bool:
    field = PREFERENCE_FOR.get(type_)
    if field is None:
        return True
    try:
        prefs = user.preferences
    except Exception:  # noqa: BLE001  (no preferences row: defaults apply)
        return type_ != T.QA_REPLY
    return bool(getattr(prefs, field))


def _clip(value, limit):
    value = " ".join(str(value or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def build(recipient, type_, *, key, message, actor_name="", target_title="", detail="", link="") -> Notification:
    if link and not LINK_RE.fullmatch(link):
        raise ValueError(f"Notification links must be relative page paths: {link!r}")
    return Notification(recipient=recipient, type=type_, key=key[:160], message=_clip(message, 200),
                        actor_name=_clip(actor_name, 150), target_title=_clip(target_title, 200),
                        detail=_clip(detail, 200), link=link)


def notify(recipient, type_, **fields) -> Notification | None:
    """Create one notification; None when the user is not reachable, opted out, or already has it."""
    if not is_reachable(recipient) or not wants(recipient, type_):
        return None
    row = build(recipient, type_, **fields)
    try:
        with transaction.atomic():
            row.save()
    except IntegrityError:
        return None  # this event was already notified (a signal or a command ran twice)
    return row


def notifications_for(user, unread_only=False):
    qs = Notification.objects.filter(recipient=user)
    return qs.filter(is_read=False) if unread_only else qs


def unread_count(user) -> int:
    return Notification.objects.filter(recipient=user, is_read=False).count()


def mark_read(user, notification_id) -> Notification:
    row = Notification.objects.filter(recipient=user, pk=notification_id).first()
    if row is None:
        raise NotFound("Notification not found.")
    if not row.is_read:
        Notification.objects.filter(pk=row.pk, is_read=False).update(is_read=True, read_at=timezone.now())
        row.refresh_from_db()
    return row


def mark_all_read(user) -> int:
    return Notification.objects.filter(recipient=user, is_read=False).update(is_read=True, read_at=timezone.now())


def _mark_keys_read(user, keys):
    if keys:
        Notification.objects.filter(recipient=user, key__in=list(keys), is_read=False).update(
            is_read=True, read_at=timezone.now())


# --- Announcements -----------------------------------------------------------------------------------------------------

def announcement_courses(user):
    """Courses this user may announce to: managed courses that have (or keep) enrolled students."""
    return workflow.managed_courses(user).filter(status__in=ACCESSIBLE)


def managed_announcements(user):
    qs = Announcement.objects.all() if is_platform_admin(user) else Announcement.objects.filter(author=user)
    return (qs.select_related("course").prefetch_related("target_courses")
            .annotate(reads_count=Count("reads", distinct=True)))


def create_announcement(user, data, request=None) -> Announcement:
    allowed = announcement_courses(user)
    course_id = data.get("course")
    if course_id:
        course = allowed.filter(pk=course_id).first()
        if course is None:
            raise ValidationError({"course": ["Choose one of your published courses."]})
        targets = [course]
    else:
        targets = list(allowed.filter(instructor=user))
        if not targets:
            raise ValidationError({"course": ["You have no published courses to announce to."]})
    now = timezone.now()
    publish_at = data.get("publish_at")
    if publish_at is not None:
        if publish_at < now - timedelta(minutes=5):
            raise ValidationError({"publish_at": ["Choose a time in the future."]})
        if publish_at > now + timedelta(days=SCHEDULE_MAX_DAYS):
            raise ValidationError({"publish_at": [f"Schedule at most {SCHEDULE_MAX_DAYS} days ahead."]})
    if publish_at is None or publish_at <= now:
        publish_at = now
    with transaction.atomic():
        ann = Announcement.objects.create(
            author=user, author_name=user.full_name, course=targets[0] if course_id else None,
            title=data["title"], body=data["body"], priority=data.get("priority", Announcement.Priority.NORMAL),
            publish_at=publish_at, send_email=data.get("send_email", False))
        ann.target_courses.set(targets)
        audit(A.ANNOUNCEMENT_CREATED, request=request, actor=user, target=ann,
              metadata={"courses": [c.pk for c in targets], "scheduled": publish_at > now,
                        "publish_at": publish_at.isoformat(), "send_email": ann.send_email})
        if publish_at <= now:
            transaction.on_commit(lambda: deliver(ann.pk))
    return ann


def deliver(announcement_id, now=None, *, background_email=True) -> int:
    """Notify (and email) the enrolled students once. Returns how many were notified (0 if already done)."""
    now = now or timezone.now()
    with transaction.atomic():
        claimed = (Announcement.objects.filter(pk=announcement_id, delivered_at__isnull=True, publish_at__lte=now)
                   .update(delivered_at=now))
        if not claimed:
            return 0
        ann = Announcement.objects.get(pk=announcement_id)
        target_ids = list(ann.target_courses.values_list("pk", flat=True))
        course_of = {}
        for student_id, title in (Enrollment.objects.filter(course_id__in=target_ids, course__status__in=ACCESSIBLE)
                                  .order_by("course_id").values_list("student_id", "course__title")):
            course_of.setdefault(student_id, title)
        students = list(User.objects.filter(pk__in=course_of, role=User.Role.STUDENT, status=User.Status.ACTIVE,
                                            is_active=True).select_related("preferences"))
        rows, mails = [], []
        link = f"notifications.html?announcement={ann.pk}"
        for student in students:
            if not wants(student, T.ANNOUNCEMENT):
                continue
            rows.append(build(student, T.ANNOUNCEMENT, key=f"announcement:{ann.pk}", actor_name=ann.author_name,
                              message="posted a new announcement in", target_title=course_of[student.pk],
                              detail=ann.title, link=link))
            if ann.send_email:
                url = emails.page_url("student", link)
                mails.append((f"{'[Important] ' if ann.priority == 'important' else ''}{ann.title}",
                              f"Hello {student.first_name or 'there'},\n\n{ann.author_name} posted an announcement in "
                              f"{course_of[student.pk]}:\n\n{ann.title}\n\n{ann.body}"
                              + (f"\n\nRead it online: {url}" if url else "") + emails.footer(), student.email))
        Notification.objects.bulk_create(rows, ignore_conflicts=True)
        Announcement.objects.filter(pk=ann.pk).update(recipients_count=len(rows))
        emails.send(mails, background=background_email)
    return len(rows)


def deliver_due_announcements(now=None, *, background_email=True, limit=100) -> int:
    now = now or timezone.now()
    due = list(Announcement.objects.filter(delivered_at__isnull=True, publish_at__lte=now)
               .order_by("publish_at").values_list("pk", flat=True)[:limit])
    delivered = 0
    for pk in due:
        deliver(pk, now, background_email=background_email)
        delivered += 1
    return delivered


def delete_announcement(user, ann, request=None):
    if not (is_platform_admin(user) or ann.author_id == user.pk):
        raise NotFound("Announcement not found.")
    with transaction.atomic():
        Notification.objects.filter(key=f"announcement:{ann.pk}").delete()
        audit(A.ANNOUNCEMENT_DELETED, request=request, actor=user, target=ann,
              metadata={"published": ann.publish_at <= timezone.now(), "reads": ann.reads.count()})
        ann.delete()


def student_announcements(user, course_id=None):
    enrolled = Enrollment.objects.filter(student=user, course__status__in=ACCESSIBLE)
    if course_id is not None:
        enrolled = enrolled.filter(course_id=course_id)
    return (Announcement.objects.filter(publish_at__lte=timezone.now(),
                                        target_courses__in=enrolled.values("course_id"))
            .distinct().prefetch_related("target_courses"))


def student_announcement(user, announcement_id) -> Announcement:
    ann = student_announcements(user).filter(pk=announcement_id).first()
    if ann is None:
        raise NotFound("Announcement not found.")
    try:
        with transaction.atomic():
            AnnouncementRead.objects.get_or_create(announcement=ann, user=user)
    except IntegrityError:
        pass  # read twice at the same moment
    _mark_keys_read(user, [f"announcement:{ann.pk}"])
    return ann


# --- Deadline reminders -----------------------------------------------------------------------------------------------

def _platform_zone():
    try:
        return ZoneInfo(get_platform_settings().timezone)
    except Exception:  # noqa: BLE001
        return ZoneInfo("UTC")


def due_phrase(deadline, now, zone) -> str:
    days = (timezone.localtime(deadline, zone).date() - timezone.localtime(now, zone).date()).days
    return "is due today" if days <= 0 else "is due tomorrow" if days == 1 else f"is due in {days} days"


def send_deadline_reminders(now=None, *, send_email=True, background_email=False) -> dict:
    """Remind students who have not submitted yet, 3 days and 1 day before their deadline (idempotent)."""
    from apps.assignments.models import Assignment, Submission
    from apps.assignments.services import State

    now = now or timezone.now()
    horizon = now + REMINDER_WINDOWS[-1][1]
    zone = _platform_zone()
    granted = Submission.objects.filter(status=Submission.Status.RESUBMISSION_REQUESTED,
                                        resubmit_until__gt=now, resubmit_until__lte=horizon)
    assignments = (Assignment.objects.filter(is_active=True, course__status=workflow.S.PUBLISHED)
                   .filter(Q(due_at__gt=now, due_at__lte=horizon) | Q(pk__in=granted.values("assignment_id")))
                   .select_related("course"))
    counts = {"checked": 0, "notified": 0, "emailed": 0}
    mails = []
    for assignment in assignments:
        students = User.objects.filter(enrollments__course_id=assignment.course_id, role=User.Role.STUDENT,
                                       status=User.Status.ACTIVE, is_active=True).select_related("preferences")
        rows = {}
        for sub in Submission.objects.filter(assignment=assignment, student__in=students):
            rows.setdefault(sub.student_id, []).append(sub)
        for student in students:
            counts["checked"] += 1
            state = State(assignment, rows.get(student.pk, []), now)
            if state.status != "pending" or not state.can_submit or state.deadline is None:
                continue
            if not (now < state.deadline <= horizon):
                continue
            window = next(name for name, span in REMINDER_WINDOWS if state.deadline - now <= span)
            local = timezone.localtime(state.deadline, zone)
            phrase = due_phrase(state.deadline, now, zone)
            when = f"{local:%b} {local.day}, {local:%H:%M} ({zone.key})"
            link = f"assignments.html?id={assignment.pk}"
            row = notify(student, T.DEADLINE, key=f"deadline:{assignment.pk}:{state.deadline.isoformat()}:{window}",
                         target_title=assignment.title, message="", detail=f"{phrase} · {when}", link=link)
            if row is None:
                continue
            counts["notified"] += 1
            if send_email:
                url = emails.page_url("student", link)
                mails.append((f"Reminder: {assignment.title} {phrase}",
                              f"Hello {student.first_name or 'there'},\n\nYour assignment \"{assignment.title}\" in "
                              f"{assignment.course.title} {phrase} (deadline {when}). You have not submitted it yet."
                              + (f"\n\nOpen it: {url}" if url else "") + emails.footer(), student.email))
    counts["emailed"] = len(mails)
    emails.send(mails, background=background_email)
    return counts


# --- Q&A ---------------------------------------------------------------------------------------------------------------

def _qa_on():
    if not get_platform_settings().qa_enabled:
        raise PermissionDenied("Q&A is turned off on this platform.")


def qa_lesson(user, lesson_id):
    """(lesson, is_manager) for a lesson page the user may discuss on."""
    lesson, mode, _ = learning.lesson_access(user, lesson_id)
    if mode == "preview":
        raise PermissionDenied("Enroll in this course to join the discussion.")
    _qa_on()
    return lesson, mode == "manager"


def qa_thread(user, thread_id, *, lock=False):
    """(thread, is_manager). A thread the user can't see is reported as missing (no leaks)."""
    _qa_on()
    qs = DiscussionThread.objects.select_related("course", "lesson", "author")
    thread = (qs.select_for_update() if lock else qs).filter(pk=thread_id).first()
    if thread is None:
        raise NotFound("Question not found.")
    try:
        _, mode, _ = learning.lesson_access(user, thread.lesson_id)
    except (PermissionDenied, NotFound):
        raise NotFound("Question not found.")
    if mode == "preview":
        raise NotFound("Question not found.")
    return thread, mode == "manager"


def lesson_threads(lesson):
    return (DiscussionThread.objects.filter(lesson=lesson).select_related("author", "course", "lesson")
            .prefetch_related("replies__author"))


def managed_threads(user):
    return (DiscussionThread.objects.filter(course__in=workflow.managed_courses(user))
            .select_related("author", "course", "lesson").prefetch_related("replies__author"))


def liked_ids(user, threads):
    return set(ThreadLike.objects.filter(user=user, thread__in=threads).values_list("thread_id", flat=True))


def _learning_link(thread):
    return f"learning.html?course={thread.course_id}&lesson={thread.lesson_id}#qa"


def create_thread(user, lesson, body) -> DiscussionThread:
    with transaction.atomic():
        thread = DiscussionThread.objects.create(course=lesson.module.course, lesson=lesson, author=user, body=body)
        instructor = thread.course.instructor
        if instructor and instructor.pk != user.pk:
            notify(instructor, T.QA_QUESTION, key=f"qa_question:{thread.pk}", actor_name=user.full_name,
                   message="asked a question in", target_title=lesson.title, detail=_clip(body, 120),
                   link=f"questions.html?thread={thread.pk}")
    return thread


def reply(user, thread_id, body) -> DiscussionReply:
    with transaction.atomic():
        thread, _ = qa_thread(user, thread_id, lock=True)
        manager = can_manage_course(user, thread.course)
        row = DiscussionReply.objects.create(thread=thread, author=user, body=body, is_instructor=manager)
        changes = {"replies_count": thread.replies.count()}
        if manager and thread.answered_at is None:
            changes["answered_at"] = row.created_at
        DiscussionThread.objects.filter(pk=thread.pk).update(**changes)
        author = thread.author
        if author.pk != user.pk:
            link = _learning_link(thread) if author.role == User.Role.STUDENT else f"questions.html?thread={thread.pk}"
            notify(author, T.QA_REPLY, key=f"qa_reply:{row.pk}", actor_name=user.full_name,
                   message="replied to your question in", target_title=thread.lesson.title,
                   detail=_clip(body, 120), link=link)
    return row


def set_like(user, thread_id, liked: bool) -> DiscussionThread:
    with transaction.atomic():
        thread, _ = qa_thread(user, thread_id, lock=True)
        if liked:
            try:
                with transaction.atomic():
                    ThreadLike.objects.get_or_create(thread=thread, user=user)
            except IntegrityError:
                pass
        else:
            ThreadLike.objects.filter(thread=thread, user=user).delete()
        DiscussionThread.objects.filter(pk=thread.pk).update(likes_count=thread.likes.count())
        thread.refresh_from_db()
    return thread


def _removed(user, thread, request, kind, author_id, body):
    if author_id != user.pk:  # moderation by the course instructor or an LMS admin
        audit(A.QA_REMOVED, request=request, actor=user, target=thread,
              metadata={"kind": kind, "course_id": thread.course_id, "author_id": author_id, "length": len(body)})


def delete_thread(user, thread_id, request=None):
    with transaction.atomic():
        thread, manager = qa_thread(user, thread_id, lock=True)
        if not (manager or thread.author_id == user.pk):
            raise PermissionDenied("You can only delete your own questions.")
        reply_keys = [f"qa_reply:{pk}" for pk in thread.replies.values_list("pk", flat=True)]
        Notification.objects.filter(key__in=[f"qa_question:{thread.pk}", *reply_keys]).delete()
        _removed(user, thread, request, "question", thread.author_id, thread.body)
        thread.delete()


def delete_reply(user, reply_id, request=None):
    with transaction.atomic():
        row = DiscussionReply.objects.select_related("thread").filter(pk=reply_id).first()
        if row is None:
            raise NotFound("Reply not found.")
        thread, manager = qa_thread(user, row.thread_id, lock=True)
        if not (manager or row.author_id == user.pk):
            raise PermissionDenied("You can only delete your own replies.")
        Notification.objects.filter(key=f"qa_reply:{row.pk}").delete()
        _removed(user, thread, request, "reply", row.author_id, row.body)
        row.delete()
        first = thread.replies.filter(is_instructor=True).order_by("created_at").first()
        DiscussionThread.objects.filter(pk=thread.pk).update(replies_count=thread.replies.count(),
                                                             answered_at=first.created_at if first else None)


# --- Messages ----------------------------------------------------------------------------------------------------------

def _teaches(instructor, student) -> bool:
    return Enrollment.objects.filter(student=student, course__instructor=instructor,
                                     course__status__in=ACCESSIBLE).exists()


def can_message(sender, recipient) -> bool:
    if recipient is None or sender.pk == recipient.pk or not (is_reachable(sender) and is_reachable(recipient)):
        return False
    roles = (sender.role, recipient.role)
    if roles == (User.Role.INSTRUCTOR, User.Role.STUDENT):
        return _teaches(sender, recipient)
    if roles == (User.Role.STUDENT, User.Role.INSTRUCTOR):
        return _teaches(recipient, sender)
    return False


def send_message(sender, recipient_id, subject, body) -> Message:
    recipient = User.objects.filter(pk=recipient_id).first()
    if not can_message(sender, recipient):
        raise NotFound("You can only message students of your courses, or the instructors of your courses.")
    with transaction.atomic():
        msg = Message.objects.create(sender=sender, recipient=recipient, subject=subject, body=body)
        notify(recipient, T.MESSAGE, key=f"message:{msg.pk}", actor_name=sender.full_name,
               message="sent you a message:", target_title=subject, link=f"notifications.html?with={sender.pk}")
    return msg


def conversations(user, limit=1000):
    """One row per person: the latest message and how many of theirs are unread."""
    rows = {}
    for msg in (Message.objects.filter(Q(sender=user) | Q(recipient=user)).select_related("sender", "recipient")
                .order_by("-created_at", "-pk")[:limit]):
        other = msg.recipient if msg.sender_id == user.pk else msg.sender
        row = rows.setdefault(other.pk, {"with": other, "latest": msg, "unread": 0})
        if msg.recipient_id == user.pk and msg.read_at is None:
            row["unread"] += 1
    return list(rows.values())


def conversation(user, other_id):
    other = User.objects.filter(pk=other_id).first()
    if other is None or other.pk == user.pk:
        raise NotFound("Conversation not found.")
    messages = list(Message.objects.filter(Q(sender=user, recipient=other) | Q(sender=other, recipient=user))
                    .select_related("sender", "recipient"))
    can_reply = can_message(user, other)
    if not messages and not can_reply:
        raise NotFound("Conversation not found.")
    unread = [m.pk for m in messages if m.recipient_id == user.pk and m.read_at is None]
    if unread:
        now = timezone.now()
        Message.objects.filter(pk__in=unread).update(read_at=now)
        for m in messages:
            if m.pk in unread:
                m.read_at = now
        _mark_keys_read(user, [f"message:{pk}" for pk in unread])
    return other, messages, can_reply


def unread_messages(user) -> int:
    return Message.objects.filter(recipient=user, read_at__isnull=True).count()


def recipients(user, course_id=None, search=""):
    """Instructors: one row per enrollment in their courses. Students: the instructors of their courses."""
    if user.role == User.Role.INSTRUCTOR:
        qs = (Enrollment.objects.filter(course__instructor=user, course__status__in=ACCESSIBLE,
                                        student__status=User.Status.ACTIVE, student__is_active=True)
              .select_related("student", "course").order_by("-enrolled_at", "-pk"))
        if course_id:
            qs = qs.filter(course_id=course_id)
        if search:
            qs = qs.filter(Q(student__first_name__icontains=search) | Q(student__last_name__icontains=search)
                           | Q(student__email__icontains=search))
        return "students", list(qs[:1000])
    if user.role == User.Role.STUDENT:
        qs = (User.objects.filter(courses_taught__enrollments__student=user, courses_taught__status__in=ACCESSIBLE,
                                  role=User.Role.INSTRUCTOR, status=User.Status.ACTIVE).distinct())
        return "instructors", list(qs)
    return "none", []


# --- Events (called by receivers.py) ------------------------------------------------------------------------------------

def application_decided(user, approved, reason=""):
    """The applicant gets an email (a declined applicant can't sign in); an approved one also a notification."""
    site = get_platform_settings().site_name or "EduNova"
    if approved:
        row = notify(user, T.APPLICATION_APPROVED, key=f"application:{user.pk}:approved",
                     message="Your instructor application was approved. You can now create courses.",
                     link="dashboard.html")
        if row is None:
            return
        url = (emails.page_url("instructor", "dashboard.html"))
        body = (f"Hello {user.first_name or 'there'},\n\nGood news: your instructor application on {site} was approved. "
                "You can now sign in and create your first course." + (f"\n\nSign in: {url}" if url else ""))
        emails.send([(f"Your {site} instructor application was approved", body + emails.footer(), user.email)])
    else:
        body = (f"Hello {user.first_name or 'there'},\n\nThank you for applying to teach on {site}. "
                "Unfortunately your instructor application was not approved."
                + (" Your account stays open as a student account: you can sign in and enrol in courses."
                   if user.is_active else "")
                + (f"\n\nReason: {reason}" if reason else "")
                + f"\n\nIf you have questions, contact {get_platform_settings().support_email}.")
        emails.send([(f"Your {site} instructor application", body + emails.footer(), user.email)])
