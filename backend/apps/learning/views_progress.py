"""Phase 12 API: course reviews, certificates (own list + public verification) and the progress page.

Public (mounted at /api/v1/):   courses/{id}/reviews/ (GET; POST students) · courses/{id}/reviews/mine/
                                (PATCH/DELETE) · certificates/verify/{code}/ (GET)
Students (mounted at /api/v1/learn/): progress/ · certificates/
"""
from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.pagination import StandardPagination
from apps.courses.models import CourseReview

from . import services_achievements as ach
from . import services_certificates as certs
from . import services_reviews as reviews
from .models import Certificate, Enrollment, LessonProgress, StudyActivity
from .services import is_active_student, platform_today
from .views import STUDENTS


class StrictInput(serializers.Serializer):
    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            unknown = sorted(set(data.keys()) - set(self.fields))
            if unknown:
                raise serializers.ValidationError({k: ["Unknown field."] for k in unknown})
        return super().to_internal_value(data)


class ReviewInput(StrictInput):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="", trim_whitespace=True)


class ReviewUpdateInput(StrictInput):
    rating = serializers.IntegerField(min_value=1, max_value=5, required=False)
    comment = serializers.CharField(max_length=2000, required=False, allow_blank=True, trim_whitespace=True)


class ReviewPagination(StandardPagination):
    page_size = 10
    max_page_size = 50


def _course_or_404(request, pk):
    course = reviews.visible_course(request.user, pk)
    if course is None:
        raise NotFound("Course not found.")
    return course


class CourseReviewListView(APIView):
    """Reviews of a course with the rating summary; `mine` / `canReview` for the signed-in student."""

    permission_classes = [AllowAny]
    throttle_scope = "reviews"

    def get_throttles(self):
        return [ScopedRateThrottle()] if self.request.method == "POST" else super().get_throttles()

    @extend_schema(operation_id="course_reviews_list", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        course = _course_or_404(request, pk)
        qs = CourseReview.objects.filter(course=course).select_related("student").order_by("-created_at", "-id")
        paginator = ReviewPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        user = request.user
        mine = CourseReview.objects.filter(course=course, student=user).first() if user.is_authenticated else None
        response = paginator.get_paginated_response([reviews.review_row(r, user) for r in page])
        response.data.update({
            **reviews.summary(course),
            "mine": reviews.review_row(mine, user) if mine else None,
            "can_review": bool(mine is None and user.is_authenticated and reviews.enrollment_for(user, course)),
        })
        return response

    @extend_schema(operation_id="course_reviews_create", request=ReviewInput, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        if not is_active_student(request.user):
            raise PermissionDenied("Only student accounts can review courses.")
        course = _course_or_404(request, pk)
        body = ReviewInput(data=request.data)
        body.is_valid(raise_exception=True)
        review = reviews.create(request.user, course, body.validated_data["rating"], body.validated_data["comment"],
                                request=request)
        return Response(reviews.review_row(review, request.user), status=status.HTTP_201_CREATED)

    def check_permissions(self, request):
        if request.method == "POST" and not request.user.is_authenticated:
            self.permission_denied(request, message="Authentication credentials were not provided.")
        super().check_permissions(request)


class MyReviewView(APIView):
    permission_classes = STUDENTS

    def _mine(self, request, pk):
        course = _course_or_404(request, pk)
        return get_object_or_404(CourseReview.objects.select_related("course", "student"), course=course, student=request.user)

    @extend_schema(operation_id="course_review_update", request=ReviewUpdateInput, responses=OpenApiTypes.OBJECT)
    def patch(self, request, pk):
        review = self._mine(request, pk)
        body = ReviewUpdateInput(data=request.data)
        body.is_valid(raise_exception=True)
        review = reviews.update(review, body.validated_data.get("rating"), body.validated_data.get("comment"), request=request)
        return Response(reviews.review_row(review, request.user))

    @extend_schema(operation_id="course_review_delete", responses={204: None})
    def delete(self, request, pk):
        reviews.delete(self._mine(request, pk), request.user, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CertificateVerifyView(APIView):
    """Public. Only code, name, course, hours, issue date and validity. Unknown and malformed codes → 404."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "certificate_verify"

    @extend_schema(operation_id="certificate_verify", responses=OpenApiTypes.OBJECT)
    def get(self, request, code):
        data = certs.verification(code)
        if data is None:
            raise NotFound("No certificate matches this code. Check it and try again.")
        response = Response(data)
        response["Cache-Control"] = "no-store"
        return response


class MyCertificatesView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_certificates", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        rows = (Certificate.objects.filter(enrollment__student=request.user)
                .select_related("enrollment__course").order_by("-issued_at", "-id"))
        return Response([certs.certificate_row(c, request) for c in rows])


def weekly_hours(user, weeks=12) -> list:
    today = platform_today()
    first = today - timedelta(days=7 * weeks - 1)
    per_day = dict(StudyActivity.objects.filter(student=user, date__gte=first).values_list("date", "seconds"))
    out = []
    for w in range(weeks):
        start = first + timedelta(days=7 * w)
        seconds = sum(per_day.get(start + timedelta(days=d), 0) for d in range(7))
        out.append({"week_start": start, "hours": round(seconds / 3600, 1)})
    return out


class ProgressView(APIView):
    """Everything student/progress.html shows, computed from real records."""

    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_progress", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        user = request.user
        enrollments = list(Enrollment.objects.filter(student=user)
                           .select_related("course__instructor", "course__category")
                           .order_by("-last_accessed_at", "-enrolled_at", "-pk"))
        issued = {c.enrollment_id: c for c in Certificate.objects.filter(enrollment__student=user)}
        lessons = LessonProgress.objects.filter(enrollment__student=user, completed=True)
        extra = ach.extra_stats(user)
        in_progress = sorted((e for e in enrollments if e.status != Enrollment.Status.COMPLETED),
                             key=lambda e: -e.progress)
        nxt = in_progress[0] if in_progress else None
        return Response({
            "courses_count": len(enrollments),
            "overall_progress": round(sum(e.progress for e in enrollments) / len(enrollments)) if enrollments else 0,
            "lessons_completed": lessons.count(),
            "lessons_this_week": lessons.filter(completed_at__gte=timezone.now() - timedelta(days=7)).count(),
            "quizzes_passed": extra.get("quizzes_passed", 0),
            "quizzes_taken": extra.get("quizzes_taken", 0),
            "quiz_average": extra.get("quiz_average"),
            "certificates": sum(1 for c in issued.values() if c.is_valid),
            "next_certificate": {"course_id": nxt.course_id, "title": nxt.course.title, "progress": nxt.progress} if nxt else None,
            "streak": ach.streak(user),
            "xp": ach.xp(user, extra),
            "weekly_hours": weekly_hours(user),
            "achievements": ach.achievements(user),
            "courses": [{
                "course_id": e.course_id, "title": e.course.title, "instructor": e.course.instructor.full_name,
                "color": e.course.color, "icon": e.course.icon,
                "thumbnail_url": e.course.thumbnail.url if e.course.thumbnail else None,
                "progress": e.progress, "status": e.status, "last_accessed_at": e.last_accessed_at,
                "certificate_code": issued[e.pk].code if e.pk in issued and issued[e.pk].is_valid else None,
            } for e in enrollments],
        })

