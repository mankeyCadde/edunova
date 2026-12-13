"""Demo seeder for communication (Phase 10) — DEMO DATABASE ONLY (seed_demo refuses the real database).

* The prototype's three announcements by Dr. Amina Yusuf (courses 1, 9, 14), delivered through the real
  service (so the enrolled students get their notification), plus one scheduled for tomorrow 08:00
  (platform time) to show scheduling. No emails are sent while seeding.
* The prototype's three Flexbox-lesson questions (course 1), Amina's answer to the first, a few likes.
* One conversation: Amina -> Abdirahman about the portfolio, and his reply.
* Notifications for earlier demo events (graded wireframes, submissions waiting for review, the pending
  course for the admin) and today's deadline reminders, created by the same receivers/services that
  handle live events. Keys make all of this idempotent: running the seeder again adds nothing.
"""
from datetime import datetime, time, timedelta

from django.utils import timezone

from apps.assignments.models import GradeRecord, Submission
from apps.courses.models import Course, Lesson
from apps.learning.models import Enrollment

from . import receivers, services
from .models import Announcement, AnnouncementRead, DiscussionThread, Message, ThreadLike

DAY = timedelta(days=1)

ANNOUNCEMENTS = [  # course, title, body, priority, days ago (None = scheduled for tomorrow 08:00)
    (1, "Live Q&A session this Thursday",
     "Join me on Thursday at 7 PM (EAT) for a live Q&A about Flexbox and Grid. Bring your questions and projects!",
     "important", 3),
    (9, "New module: Async/Await deep dive",
     "I have added 6 new lessons on promises, async/await and error handling. Check them out in Module 5.",
     "normal", 10),
    (14, "Assignment deadline extended",
     "Due to the public holiday, the database normalization assignment is now due on December 12.", "normal", 18),
    (1, "Office hours next week",
     "I will hold extra office hours next Monday and Tuesday from 6 PM (EAT) for portfolio feedback.", "normal", None),
]

QUESTIONS = [  # author, text, likers, instructor answer
    ("fartun", "What is the difference between align-items and align-content?", ("student", "layla", "bashir"),
     "align-items aligns items within a single line; align-content distributes space between multiple lines "
     "when flex-wrap is on."),
    ("bashir", "Is Flexbox or Grid better for a full page layout?", ("fartun",), None),
    ("layla", "The starter files link is great — thank you!", ("student",), None),
]


def _announcements(ctx, amina):
    zone = services._platform_zone()
    now = timezone.now()
    for course_id, title, body, priority, days_ago in ANNOUNCEMENTS:
        course = Course.objects.filter(pk=course_id, instructor=amina).first()
        if course is None or Announcement.objects.filter(title=title, target_courses=course).exists():
            ctx.count("announcements", False)
            continue
        if days_ago is None:
            tomorrow = timezone.localtime(now, zone).date() + DAY
            publish_at = datetime.combine(tomorrow, time(8, 0), tzinfo=zone)
        else:
            publish_at = now - DAY * days_ago
        ann = Announcement.objects.create(author=amina, author_name=amina.full_name, course=course, title=title,
                                          body=body, priority=priority, publish_at=publish_at)
        ann.target_courses.set([course])
        if days_ago is not None:
            services.deliver(ann.pk)
        ctx.count("announcements", True)
    # Abdirahman already read the async/await one.
    student = ctx.users.get("student")
    read = Announcement.objects.filter(title="New module: Async/Await deep dive").first()
    if student and read:
        AnnouncementRead.objects.get_or_create(announcement=read, user=student)
        services._mark_keys_read(student, [f"announcement:{read.pk}"])


def _questions(ctx, amina):
    lesson = Lesson.objects.filter(module__course_id=1, title="Flexbox Layouts in Practice").first()
    if lesson is None:
        return
    for author_key, text, likers, answer in QUESTIONS:
        author = ctx.users.get(author_key)
        if author is None or not Enrollment.objects.filter(student=author, course_id=1).exists():
            continue
        if DiscussionThread.objects.filter(lesson=lesson, author=author, body=text).exists():
            ctx.count("qa threads", False)
            continue
        thread = services.create_thread(author, lesson, text)
        for key in likers:
            liker = ctx.users.get(key)
            if liker and Enrollment.objects.filter(student=liker, course_id=1).exists():
                ThreadLike.objects.get_or_create(thread=thread, user=liker)
        DiscussionThread.objects.filter(pk=thread.pk).update(likes_count=thread.likes.count())
        if answer and amina:
            services.reply(amina, thread.pk, answer)
        ctx.count("qa threads", True)


def _messages(ctx, amina):
    student = ctx.users.get("student")
    if not (student and amina) or Message.objects.filter(sender=amina, recipient=student).exists():
        ctx.count("messages", False)
        return
    services.send_message(amina, student.pk, "Your portfolio project",
                          "Hi Abdirahman, I looked at your progress on the portfolio page. Remember to include the "
                          "README that explains your layout decisions. Let me know if you have questions!")
    services.send_message(student, amina.pk, "Re: Your portfolio project",
                          "Thank you! I will add the README before submitting.")
    ctx.count("messages", True)


def _earlier_events(ctx):
    """Notifications for demo events that happened before this app existed (same code as live events)."""
    for record in GradeRecord.objects.filter(action=GradeRecord.Action.GRADED).select_related("submission"):
        receivers.on_graded(Submission, record.submission, notify=True)
    for sub in Submission.objects.filter(status=Submission.Status.SUBMITTED).select_related("assignment__course"):
        receivers.on_submitted(Submission, sub)
    for course in Course.objects.filter(status=Course.Status.PENDING).select_related("instructor"):
        receivers.on_course_submitted(Course, course, course.instructor)
    counts = services.send_deadline_reminders(send_email=False)
    ctx.count("deadline reminders", bool(counts["notified"]))


def run(ctx):
    amina = ctx.users.get("i1")
    if amina is None:
        return
    _announcements(ctx, amina)
    _questions(ctx, amina)
    _messages(ctx, amina)
    _earlier_events(ctx)
