"""Quiz API (Phase 8).

Students, under /api/v1/learn/ (active students only; everything scoped to request.user — another
student's attempt id is 404, there is no endpoint that takes a student id):
    GET   quizzes/?course=            my quizzes (enrolled, available courses)
    GET   courses/<id>/quizzes/       the quizzes of one course (learning page)
    GET   quizzes/<id>/               intro: settings, my attempts, what I can do next (no questions)
    POST  quizzes/<id>/attempts/      start, or resume the open attempt (201 new / 200 resumed)
    GET   attempts/<id>/              running: questions without answers; finished: result (+ review)
    PATCH attempts/<id>/              autosave {answers: [{position, selected, flagged}]}
    POST  attempts/<id>/submit/       finish (idempotent: a repeated submit returns the same result)

Course owners and LMS admins, under /api/v1/manage/ (another instructor's quiz/course: 404):
    GET/POST          courses/<id>/quizzes/
    GET/PATCH/DELETE  quizzes/<id>/
"""
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.courses import workflow
from apps.courses.views_manage import MANAGERS
from apps.learning import services as learning
from apps.learning.views import STUDENTS

from . import services
from .models import Quiz
from .serializers import (AnswersInput, QuizInput, attempt_detail, manage_quiz_detail, manage_quiz_summary,
                          student_quiz_detail, student_quiz_row)


def _attempt_response(attempt, code=status.HTTP_200_OK):
    attempt = (type(attempt).objects.select_related("quiz__course", "quiz__lesson", "student")
               .prefetch_related("answers").get(pk=attempt.pk))
    response = Response(attempt_detail(attempt), status=code)
    response["Cache-Control"] = "private, no-store"
    return response


# --- Students ------------------------------------------------------------------------------------------------------

def _student_list(user, course_id=None):
    quizzes = list(services.student_quizzes(user, course_id))
    sums = services.summaries(user, [q.pk for q in quizzes])
    return [student_quiz_row(q, sums[q.pk]) for q in quizzes]


class MyQuizListView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_my_quizzes", parameters=[OpenApiParameter("course", int)],
                   responses=OpenApiTypes.OBJECT)
    def get(self, request):
        services.expire_overdue(student=request.user)
        course = request.query_params.get("course")
        if course is not None and not course.isdigit():
            return Response([])
        return Response(_student_list(request.user, int(course) if course else None))


class CourseQuizListView(APIView):
    """The learning page's quizzes ("Take module quiz", quiz lessons)."""

    permission_classes = STUDENTS

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        learning.get_learn_course(request.user, pk)  # 403 not enrolled / 404 not available
        services.expire_overdue(student=request.user)
        return Response(_student_list(request.user, pk))


class QuizDetailView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_quiz_detail", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        quiz, _ = services.student_quiz(request.user, pk)
        services.expire_overdue(quiz, request.user)
        return Response(student_quiz_detail(quiz, request.user))


class StartAttemptView(APIView):
    permission_classes = STUDENTS
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "quiz_start"

    @extend_schema(request=None, responses={201: OpenApiTypes.OBJECT, 200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        attempt, created = services.start_attempt(request.user, pk)
        return _attempt_response(attempt, status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class AttemptView(APIView):
    permission_classes = STUDENTS

    def get_throttles(self):
        if self.request.method == "PATCH":
            self.throttle_scope = "quiz_answers"
            return [ScopedRateThrottle()]
        return super().get_throttles()

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        attempt = services.own_attempt(request.user, pk)
        if not attempt.is_finished and services.is_overdue(attempt):
            attempt, _ = services.finish_attempt(attempt.pk)
        return _attempt_response(attempt)

    @extend_schema(request=AnswersInput, responses=OpenApiTypes.OBJECT)
    def patch(self, request, pk):
        body = AnswersInput(data=request.data)
        body.is_valid(raise_exception=True)
        attempt = services.save_answers(request.user, pk, body.validated_data["answers"])
        return Response({"id": attempt.pk, "status": attempt.status, "saved": len(body.validated_data["answers"])})


class SubmitAttemptView(APIView):
    permission_classes = STUDENTS

    @extend_schema(request=AnswersInput, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        body = AnswersInput(data=request.data)
        body.is_valid(raise_exception=True)
        attempt, _ = services.submit_attempt(request.user, pk, body.validated_data["answers"])
        return _attempt_response(attempt)


# --- Course owners / LMS admins ----------------------------------------------------------------------------------------

def _managed_quiz(request, pk):
    return get_object_or_404(services.managed_quizzes(request.user).select_related("course", "module", "lesson__module"),
                             pk=pk)


class ManageCourseQuizzesView(APIView):
    permission_classes = MANAGERS

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        course = get_object_or_404(workflow.managed_courses(request.user), pk=pk)
        quizzes = (course.quizzes.select_related("module", "lesson__module")
                   .annotate(question_count=Count("questions", distinct=True),
                             attempts_count=Count("attempts", distinct=True))
                   .order_by("module__order", "lesson__order", "pk"))
        points = dict(Quiz.objects.filter(course=course).annotate(t=Sum("questions__points")).values_list("pk", "t"))
        rows = []
        for quiz in quizzes:
            quiz.total_points = points.get(quiz.pk)
            rows.append(manage_quiz_summary(quiz))
        return Response(rows)

    @extend_schema(request=QuizInput, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        course = get_object_or_404(workflow.managed_courses(request.user), pk=pk)
        body = QuizInput(data=request.data)
        body.is_valid(raise_exception=True)
        quiz = services.create_quiz(course, dict(body.validated_data), request.user, request=request)
        return Response(manage_quiz_detail(quiz), status=status.HTTP_201_CREATED)


class ManageQuizView(APIView):
    permission_classes = MANAGERS

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        return Response(manage_quiz_detail(_managed_quiz(request, pk)))

    @extend_schema(request=QuizInput, responses=OpenApiTypes.OBJECT)
    def patch(self, request, pk):
        quiz = _managed_quiz(request, pk)
        body = QuizInput(data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        quiz = services.update_quiz(quiz, dict(body.validated_data), request.user, request=request)
        return Response(manage_quiz_detail(_managed_quiz(request, quiz.pk)))

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        services.delete_quiz(_managed_quiz(request, pk), request.user, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)
