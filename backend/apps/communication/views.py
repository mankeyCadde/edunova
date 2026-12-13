"""Communication API (Phase 10).

Any signed-in, active user (suspended/pending accounts are signed out by the account middleware):
    GET   notifications/?unread=1&page=&pageSize=     my notifications, newest first (+ "unread" count)
    GET   notifications/summary/                     {unread, messages}: the bell dot and badges
    POST  notifications/<id>/read/                   mark one of mine read (another user's id: 404)
    POST  notifications/read-all/
    GET   messages/                                  my conversations (one row per person)
    POST  messages/                                  {recipient, subject, body}: students <-> their instructors
    GET   messages/with/<user_id>/                   one conversation (marks incoming messages read)
    GET   messages/recipients/?course=&search=       who I may message (instructors: their students)
    GET   qa/lessons/<id>/threads/   POST            a lesson's questions (enrolled students, course managers)
    GET   qa/threads/<id>/           DELETE          one question (author or course manager deletes)
    POST  qa/threads/<id>/replies/
    DELETE qa/replies/<id>/
    PUT/DELETE qa/threads/<id>/like/
    GET   qa/questions/?course=&unanswered=1&search=  course managers: questions in their courses
    GET   qa/questions/summary/                       {unanswered}

Students, under /api/v1/learn/:
    GET   announcements/?course=                     published announcements of my courses
    GET   announcements/<id>/                        one of them (recorded as read)

Course owners and LMS admins, under /api/v1/manage/:
    GET   announcements/          POST               mine (admins: all), with reads; create / schedule
    GET   announcements/courses/                     courses I can announce to
    DELETE announcements/<id>/
"""
from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.courses.views_manage import MANAGERS
from apps.learning.models import Enrollment
from apps.learning.views import STUDENTS

from . import services
from .models import AnnouncementRead
from .serializers import (AnnouncementInput, MessageInput, QaInput, conversation_row, instructor_recipient,
                          manage_announcement, message_row, notification, person, student_announcement,
                          student_recipient, thread_row)

SIGNED_IN = [IsAuthenticated]


def _private(response):
    response["Cache-Control"] = "private, no-store"
    return response


def _int(value):
    return int(value) if value and str(value).isdigit() else None


class NotificationPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "pageSize"
    max_page_size = 50


# --- Notifications -----------------------------------------------------------------------------------------------------

class NotificationListView(APIView):
    permission_classes = SIGNED_IN

    @extend_schema(operation_id="notifications_list", parameters=[OpenApiParameter("unread", bool)],
                   responses=OpenApiTypes.OBJECT)
    def get(self, request):
        services.deliver_due_announcements()  # scheduled announcements also go out without the cron job
        qs = services.notifications_for(request.user, request.query_params.get("unread") in ("1", "true"))
        paginator = NotificationPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        response = paginator.get_paginated_response([notification(n) for n in page])
        response.data["unread"] = services.unread_count(request.user)
        return _private(response)


class NotificationSummaryView(APIView):
    permission_classes = SIGNED_IN

    @extend_schema(operation_id="notifications_summary", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        services.deliver_due_announcements()
        return _private(Response({"unread": services.unread_count(request.user),
                                  "messages": services.unread_messages(request.user)}))


class NotificationReadView(APIView):
    permission_classes = SIGNED_IN

    @extend_schema(operation_id="notifications_read", request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        return _private(Response(notification(services.mark_read(request.user, pk))))


class NotificationReadAllView(APIView):
    permission_classes = SIGNED_IN

    @extend_schema(operation_id="notifications_read_all", request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        return _private(Response({"updated": services.mark_all_read(request.user), "unread": 0}))


# --- Announcements ------------------------------------------------------------------------------------------------------

class StudentAnnouncementListView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_announcements", parameters=[OpenApiParameter("course", int)],
                   responses=OpenApiTypes.OBJECT)
    def get(self, request):
        services.deliver_due_announcements()
        course = request.query_params.get("course")
        if course is not None and not course.isdigit():
            return Response([])
        anns = list(services.student_announcements(request.user, int(course) if course else None)[:200])
        enrolled = set(Enrollment.objects.filter(student=request.user).values_list("course_id", flat=True))
        read = set(AnnouncementRead.objects.filter(user=request.user, announcement__in=anns)
                   .values_list("announcement_id", flat=True))
        return _private(Response([student_announcement(a, enrolled, read) for a in anns]))


class StudentAnnouncementDetailView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_announcement", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        ann = services.student_announcement(request.user, pk)
        enrolled = set(Enrollment.objects.filter(student=request.user).values_list("course_id", flat=True))
        return _private(Response(student_announcement(ann, enrolled, {ann.pk})))


class ManageAnnouncementListView(APIView):
    permission_classes = MANAGERS
    throttle_scope = "announcement_create"

    def get_throttles(self):
        return [ScopedRateThrottle()] if self.request.method == "POST" else []

    @extend_schema(operation_id="manage_announcements", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        services.deliver_due_announcements()
        return _private(Response([manage_announcement(a) for a in services.managed_announcements(request.user)[:200]]))

    @extend_schema(operation_id="manage_announcement_create", request=AnnouncementInput, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        data = AnnouncementInput(data=request.data)
        data.is_valid(raise_exception=True)
        ann = services.create_announcement(request.user, data.validated_data, request=request)
        ann = services.managed_announcements(request.user).get(pk=ann.pk)
        return _private(Response(manage_announcement(ann), status=status.HTTP_201_CREATED))


class ManageAnnouncementCoursesView(APIView):
    permission_classes = MANAGERS

    @extend_schema(operation_id="manage_announcement_courses", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return _private(Response([{"id": c.pk, "title": c.title, "status": c.status}
                                  for c in services.announcement_courses(request.user).order_by("title")]))


class ManageAnnouncementDetailView(APIView):
    permission_classes = MANAGERS

    @extend_schema(operation_id="manage_announcement_delete", responses={204: None})
    def delete(self, request, pk):
        ann = services.managed_announcements(request.user).filter(pk=pk).first()
        if ann is None:
            return Response({"detail": "Announcement not found."}, status=status.HTTP_404_NOT_FOUND)
        services.delete_announcement(request.user, ann, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Q&A ---------------------------------------------------------------------------------------------------------------

def _threads(request, threads, manager_of):
    threads = list(threads)
    liked = services.liked_ids(request.user, threads)
    return [thread_row(t, request.user, manager_of(t), liked) for t in threads]


class PostThrottled(APIView):
    throttle_scope = "qa_post"

    def get_throttles(self):
        return [ScopedRateThrottle()] if self.request.method == "POST" else []


class LessonThreadsView(PostThrottled):
    permission_classes = SIGNED_IN

    @extend_schema(operation_id="qa_lesson_threads", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        lesson, manager = services.qa_lesson(request.user, pk)
        return _private(Response(_threads(request, services.lesson_threads(lesson)[:200], lambda t: manager)))

    @extend_schema(operation_id="qa_thread_create", request=QaInput, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        lesson, manager = services.qa_lesson(request.user, pk)
        data = QaInput(data=request.data)
        data.is_valid(raise_exception=True)
        thread = services.create_thread(request.user, lesson, data.validated_data["body"])
        row = services.lesson_threads(lesson).get(pk=thread.pk)
        return _private(Response(_threads(request, [row], lambda t: manager)[0], status=status.HTTP_201_CREATED))


class ThreadView(APIView):
    permission_classes = SIGNED_IN

    @extend_schema(operation_id="qa_thread", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        thread, manager = services.qa_thread(request.user, pk)
        row = services.lesson_threads(thread.lesson).get(pk=pk)
        return _private(Response(_threads(request, [row], lambda t: manager)[0]))

    @extend_schema(operation_id="qa_thread_delete", responses={204: None})
    def delete(self, request, pk):
        services.delete_thread(request.user, pk, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ThreadRepliesView(PostThrottled):
    permission_classes = SIGNED_IN

    @extend_schema(operation_id="qa_reply_create", request=QaInput, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        data = QaInput(data=request.data)
        services.qa_thread(request.user, pk)  # 404 before validation errors (no leaks)
        data.is_valid(raise_exception=True)
        services.reply(request.user, pk, data.validated_data["body"])
        thread, manager = services.qa_thread(request.user, pk)
        row = services.lesson_threads(thread.lesson).get(pk=pk)
        return _private(Response(_threads(request, [row], lambda t: manager)[0], status=status.HTTP_201_CREATED))


class ReplyView(APIView):
    permission_classes = SIGNED_IN

    @extend_schema(operation_id="qa_reply_delete", responses={204: None})
    def delete(self, request, pk):
        services.delete_reply(request.user, pk, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ThreadLikeView(APIView):
    permission_classes = SIGNED_IN

    def _answer(self, request, thread):
        return _private(Response({"likesCount": thread.likes_count,
                                  "likedByMe": thread.likes.filter(user=request.user).exists()}))

    @extend_schema(operation_id="qa_like", request=None, responses=OpenApiTypes.OBJECT)
    def put(self, request, pk):
        return self._answer(request, services.set_like(request.user, pk, True))

    @extend_schema(operation_id="qa_unlike", request=None, responses=OpenApiTypes.OBJECT)
    def delete(self, request, pk):
        return self._answer(request, services.set_like(request.user, pk, False))


def _managed_questions(request):
    services._qa_on()
    qs = services.managed_threads(request.user)
    course = _int(request.query_params.get("course"))
    if course:
        qs = qs.filter(course_id=course)
    return qs


class ManagedQuestionsView(APIView):
    permission_classes = MANAGERS

    @extend_schema(operation_id="qa_questions", parameters=[OpenApiParameter("course", int),
                   OpenApiParameter("unanswered", bool), OpenApiParameter("search", str)],
                   responses=OpenApiTypes.OBJECT)
    def get(self, request):
        qs = _managed_questions(request)
        if request.query_params.get("unanswered") in ("1", "true"):
            qs = qs.filter(answered_at__isnull=True)
        search = (request.query_params.get("search") or "").strip()[:100]
        if search:
            qs = qs.filter(Q(body__icontains=search) | Q(lesson__title__icontains=search)
                           | Q(author__first_name__icontains=search) | Q(author__last_name__icontains=search))
        return _private(Response(_threads(request, qs[:300], lambda t: True)))


class ManagedQuestionsSummaryView(APIView):
    permission_classes = MANAGERS

    @extend_schema(operation_id="qa_questions_summary", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return _private(Response({"unanswered": _managed_questions(request).filter(answered_at__isnull=True).count()}))


# --- Messages ----------------------------------------------------------------------------------------------------------

class MessageListView(APIView):
    permission_classes = SIGNED_IN
    throttle_scope = "message_send"

    def get_throttles(self):
        return [ScopedRateThrottle()] if self.request.method == "POST" else []

    @extend_schema(operation_id="messages_conversations", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return _private(Response([conversation_row(r, request.user) for r in services.conversations(request.user)]))

    @extend_schema(operation_id="messages_send", request=MessageInput, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        data = MessageInput(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        msg = services.send_message(request.user, d["recipient"], d["subject"], d["body"])
        return _private(Response(message_row(msg, request.user), status=status.HTTP_201_CREATED))


class ConversationView(APIView):
    permission_classes = SIGNED_IN

    @extend_schema(operation_id="messages_conversation", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        other, messages, can_reply = services.conversation(request.user, pk)
        return _private(Response({"with": person(other), "canReply": can_reply,
                                  "messages": [message_row(m, request.user) for m in messages]}))


class RecipientsView(APIView):
    permission_classes = SIGNED_IN

    @extend_schema(operation_id="messages_recipients", parameters=[OpenApiParameter("course", int),
                   OpenApiParameter("search", str)], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        kind, rows = services.recipients(request.user, _int(request.query_params.get("course")),
                                         (request.query_params.get("search") or "").strip()[:100])
        out = ([student_recipient(e) for e in rows] if kind == "students"
               else [instructor_recipient(u) for u in rows])
        return _private(Response(out))

