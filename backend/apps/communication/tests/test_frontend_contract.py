"""Phase 10: the communication pages against the API.

* Contract: every field the pages read exists in the API responses.
* Source guards: the bell, the dashboard widget, announcements, students/messages, lesson Q&A and the
  notifications page no longer use prototype data, escape server text, and only follow relative page
  links (the page-side link rule is the server's). The D8 pages reuse the existing shell.
(Behaviour in a real browser is covered by tools/browser/communication_e2e.mjs.)
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from apps.communication import services

from .test_communication import API, LEARN, MANAGE, CommFixture

FRONTEND = Path(settings.FRONTEND_DIR)

NOTIFICATION = {"id", "type", "actorName", "message", "targetTitle", "detail", "link", "isRead", "createdAt", "icon", "tone"}
MANAGE_ANN = {"id", "title", "body", "priority", "course", "allCourses", "courses", "publishAt", "scheduled",
              "recipientsCount", "readsCount", "sendEmail"}
STUDENT_ANN = {"id", "title", "body", "priority", "authorName", "courses", "publishAt", "isRead"}
THREAD = {"id", "body", "author", "createdAt", "likesCount", "likedByMe", "repliesCount", "answered", "canDelete",
          "course", "lesson", "replies"}
REPLY = {"id", "body", "author", "isInstructor", "createdAt", "canDelete"}


class CommunicationApiContractTests(CommFixture):
    def test_notifications_and_announcements(self):
        ann = self.announce().json()
        self.assertLessEqual(MANAGE_ANN, set(ann))
        page = self.api(self.student, "get", f"{API}/notifications/?pageSize=8").json()
        self.assertLessEqual({"count", "results", "unread"}, set(page))
        self.assertLessEqual(NOTIFICATION, set(page["results"][0]))
        self.assertEqual(set(self.api(self.student, "get", f"{API}/notifications/summary/").json()), {"unread", "messages"})
        self.assertLessEqual(STUDENT_ANN, set(self.api(self.student, "get", f"{LEARN}/announcements/{ann['id']}/").json()))
        self.assertLessEqual({"id", "title"}, set(self.api(self.amina, "get", f"{MANAGE}/announcements/courses/").json()[0]))

    def test_qa_and_messages(self):
        tid = self.api(self.student, "post", f"{API}/qa/lessons/{self.video.pk}/threads/",
                       {"body": "How does flex-basis work?"}).json()["id"]
        thread = self.api(self.amina, "post", f"{API}/qa/threads/{tid}/replies/", {"body": "It sets the start size."}).json()
        self.assertLessEqual(THREAD, set(thread))
        self.assertLessEqual(REPLY, set(thread["replies"][0]))
        self.assertLessEqual({"name", "avatarColor"}, set(thread["author"]))
        self.assertLessEqual({"id", "title"}, set(thread["lesson"]))
        self.assertEqual(set(self.api(self.amina, "get", f"{API}/qa/questions/summary/").json()), {"unanswered"})
        self.api(self.amina, "post", f"{API}/messages/", {"recipient": self.student.pk, "subject": "Hi", "body": "Hello"})
        conv = self.api(self.student, "get", f"{API}/messages/").json()[0]
        self.assertLessEqual({"with", "unread", "latest"}, set(conv))
        self.assertLessEqual({"subject", "createdAt", "mine"}, set(conv["latest"]))
        detail = self.api(self.student, "get", f"{API}/messages/with/{self.amina.pk}/").json()
        self.assertLessEqual({"with", "canReply", "messages"}, set(detail))
        self.assertLessEqual({"subject", "body", "createdAt", "mine"}, set(detail["messages"][0]))
        row = self.api(self.amina, "get", f"{API}/messages/recipients/").json()[0]
        self.assertLessEqual({"enrollmentId", "student", "course", "progress", "status", "enrolledAt", "lastActiveAt"}, set(row))
        self.assertLessEqual({"id", "name", "email", "avatarColor"}, set(row["student"]))


class CommunicationPagesSourceGuards(SimpleTestCase):
    def read(self, rel):
        return (FRONTEND / rel).read_text(encoding="utf-8")

    def section(self, source, start, end):
        return source[source.index(start):source.index(end)]

    def test_bell_and_dashboard_widget_use_the_api(self):
        shell = self.read("js/dashboard.js")
        self.assertNotIn("LMS.data.notifications", shell)
        self.assertIn("getNotifications", shell)
        self.assertIn("readAllNotifications", shell)
        self.assertIn('href="notifications.html"', shell)
        # The page-side link rule is the server's rule.
        js_rule = re.search(r"LINK: /\^(.+)\$/,", shell).group(1).replace("\\\\", "\\")
        self.assertEqual(js_rule, services.LINK_RE.pattern)
        student = self.section(self.read("js/pages/student.js"), "function dashboardPage()", "// Recommended")
        self.assertNotIn("LMS.data.notifications", student)

    def test_text_is_escaped(self):
        instructor, shell = self.read("js/pages/instructor.js"), self.read("js/dashboard.js")
        sources = {  # the Phase 10 code (other parts of these files are later phases' prototype pages)
            "notifications.js": self.read("js/pages/notifications.js"),
            "dashboard.js bell": self.section(shell, "async liveNotifications()", "init() {"),
            "dashboard.js notify + qa": self.section(shell, "LMS.notify = {", "/* 3. Charts"),
            "announcements": self.section(instructor, "function announcements()", "/* ---- Q&A"),
            "students": self.section(instructor, "function students()", "/* ---- Assignment review"),
            "questions": self.section(instructor, "function questions()", "/* ---- Analytics"),
            "learning Q&A": self.section(self.read("js/pages/learning.js"), "// ---- Q&A (Phase 10)", "#tabQa"),
        }
        for rel, src in sources.items():
            for field in ("n.message", "n.actorName", "n.targetTitle", "n.detail", "a.title", "a.body", "t.body",
                          "r.body", "m.body", "m.subject", "r.name", "r.email", "t.author.name", "r.author.name",
                          "c.with.name", "r.with.name", "a.authorName", "r.course.title", "c.title"):
                self.assertNotRegex(src, r"\$\{" + re.escape(field) + r"\}", (rel, field))

    def test_pages_no_longer_use_prototype_data(self):
        instructor = self.read("js/pages/instructor.js")
        ann = self.section(instructor, "function announcements()", "/* ---- Q&A")
        self.assertNotIn("list.unshift", ann)
        self.assertIn("createAnnouncement", ann)
        students = self.section(instructor, "function students()", "/* ---- Assignment review")
        self.assertNotIn("LMS.data.students", students)
        self.assertIn("sendMessage", students)
        learning = self.read("js/pages/learning.js")
        self.assertNotIn("Lesson Q&A is not available yet", learning)
        self.assertIn("getLessonThreads", learning)

    def test_new_pages_reuse_the_shell(self):
        shell_head = self.read("student/bookmarks.html").split("<title>")[0]
        for rel in ("student/notifications.html", "instructor/notifications.html", "admin/notifications.html",
                    "instructor/questions.html"):
            html = self.read(rel)
            self.assertTrue(html.startswith(shell_head), rel)
            self.assertNotIn("<style", html)
            self.assertIn('<aside class="sidebar" id="sidebar"></aside>', html)
            self.assertIn('../css/dashboard.css', html)
        for rel, element_id in (("student/dashboard.html", "notifNew"), ("instructor/dashboard.html", "qaAttention"),
                                ("instructor/announcements.html", "annSchedule"), ("instructor/students.html", "msgSubject"),
                                ("student/learning.html", "qaList")):
            self.assertIn(f'id="{element_id}"', self.read(rel))
