"""Phase 15 query review: every list/detail endpoint the pages use runs a fixed number of queries,
whatever the amount of data (no N+1). Dashboards and the gradebook are covered in Phase 13
(test_analytics.py, test_gradebook.py). Lives in the last app so it may use every earlier one."""

from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.accounts.models import User
from apps.communication.models import DiscussionReply, DiscussionThread, Message, Notification
from apps.courses.models import CourseReview, Lesson, LessonResource
from apps.gradebook.tests.test_gradebook import GradebookFixture
from apps.learning import services as learning
from apps.learning.models import CourseBookmark, LessonBookmark

API = "/api/v1"


class QueryCountTests(GradebookFixture):
    def setUp(self):
        super().setUp()
        self.course = self.build()
        self.round = 0
        self.grow()

    def grow(self, n=1):
        """n more published courses with everything a page lists: lessons, materials, a quiz and an assignment
        with attempts and grades, an enrollment, a review, bookmarks, notifications, Q&A and messages."""
        for _ in range(n):
            self.round += 1
            r = self.round
            course = self.make_course(f"Grown Course Number {r}", price=0)
            first = Lesson.objects.filter(module__course=course).order_by("module__order", "order").first()
            LessonResource.objects.create(lesson=first, title=f"Link {r}", kind="link", url="https://example.com/")
            quiz = self.quiz(course, f"Quiz {r}", module=1)
            assignment = self.assignment(course, f"Assignment {r}", module=1)
            learner = User.objects.create_user(f"grown{r}@mail.so", "x", first_name=f"Grown{r}", last_name="Learner")
            for student in (self.student, learner):
                enrollment = learning.enroll(student, course.pk)
                learning.complete_lesson(enrollment, first)
                self.attempt(quiz, student, 80)
                self.graded(assignment, student, 75)
                CourseReview.objects.create(course=course, student=student, rating=4, comment=f"Good course {r}")
            CourseBookmark.objects.create(student=self.student, course=course)
            LessonBookmark.objects.create(student=self.student, lesson=first)
            thread = DiscussionThread.objects.create(course=course, lesson=first, author=learner, body=f"Question {r}?")
            DiscussionReply.objects.create(thread=thread, author=self.amina, body="Answer")
            Message.objects.create(sender=learner, recipient=self.amina, subject=f"Hello {r}", body="Hi")
            Message.objects.create(sender=self.student, recipient=self.amina, subject=f"Hi again {r}", body="Hi")
            Notification.objects.create(recipient=self.student, type=Notification.Type.choices[0][0], key=f"grow-{r}",
                                        message=f"Something happened {r}", link="dashboard.html")

    def count(self, user, path):
        client = self.client_for(user) if user else self.client_for()
        with CaptureQueriesContext(connection) as ctx:
            response = client.get(f"{API}{path}")
        self.assertEqual(response.status_code, 200, f"{path}: {response.content[:300]}")
        return len(ctx.captured_queries)

    def assert_constant(self, cases):
        before = {name: self.count(user, path()) for name, (user, path) in cases.items()}
        self.grow(3)
        after = {name: self.count(user, path()) for name, (user, path) in cases.items()}
        grew = {name: (before[name], after[name]) for name in cases if after[name] > before[name]}  # fewer is fine (e.g. a fallback query not needed)
        self.assertEqual(grew, {}, "query count grows with the data (before, after)")

    def test_public_catalog(self):
        self.assert_constant({
            "categories": (None, lambda: "/categories/"),
            "courses": (None, lambda: "/courses/"),
            "course detail": (None, lambda: f"/courses/{self.course.pk}/"),
            "related": (None, lambda: f"/courses/{self.course.pk}/related/"),
            "instructors": (None, lambda: "/instructors/"),
            "testimonials": (None, lambda: "/testimonials/"),
            "public stats": (None, lambda: "/stats/public/"),
            "reviews": (None, lambda: f"/courses/{self.course.pk}/reviews/"),
        })

    def test_student_pages(self):
        s = self.student
        self.assert_constant({
            "enrollments": (s, lambda: "/learn/enrollments/"),
            "player outline": (s, lambda: f"/learn/courses/{self.course.pk}/"),
            "quizzes": (s, lambda: "/learn/quizzes/"),
            "assignments": (s, lambda: "/learn/assignments/"),
            "course bookmarks": (s, lambda: "/learn/bookmarks/courses/"),
            "lesson bookmarks": (s, lambda: "/learn/bookmarks/lessons/"),
            "progress": (s, lambda: "/learn/progress/"),
            "certificates": (s, lambda: "/learn/certificates/"),
            "notifications": (s, lambda: "/notifications/"),
            "notification summary": (s, lambda: "/notifications/summary/"),
            "messages": (s, lambda: "/messages/"),
            "announcements": (s, lambda: "/learn/announcements/"),
            "lesson Q&A": (s, lambda: f"/qa/lessons/{Lesson.objects.filter(module__course=self.course).first().pk}/threads/"),
        })

    def test_instructor_pages(self):
        a = self.amina
        self.assert_constant({
            "my courses": (a, lambda: "/manage/courses/"),
            "builder course": (a, lambda: f"/manage/courses/{self.course.pk}/"),
            "submissions": (a, lambda: "/manage/submissions/"),
            "announcements": (a, lambda: "/manage/announcements/"),
            "Q&A questions": (a, lambda: "/qa/questions/"),
            "messages": (a, lambda: "/messages/"),
            "students": (a, lambda: "/instructor/students/"),
        })

    def test_admin_pages(self):
        adm = self.admin
        self.assert_constant({
            "users": (adm, lambda: "/admin/users/"),
            "user summary": (adm, lambda: "/admin/users/summary/"),
            "applications": (adm, lambda: "/admin/instructor-applications/"),
            "queue": (adm, lambda: "/admin/courses/queue/"),
            "categories": (adm, lambda: "/admin/categories/"),
            "audit log": (adm, lambda: "/admin/audit-log/"),
            "all courses": (adm, lambda: "/manage/courses/"),
        })
