"""Public catalog API (Phase 4). Read-only: only GET/HEAD/OPTIONS exist on every view, so no
student or instructor (or anyone) can modify catalog data here. Course management (owner-only
writes, IsCourseOwnerOrPlatformAdmin) arrives in Phase 6."""
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.filters import SearchFilter
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from apps.core.models import Testimonial

from .filters import CourseFilter
from .models import Category, Course, Lesson, Module
from .permissions import can_manage_course
from .serializers import (
    CategorySerializer, CourseDetailSerializer, CourseListSerializer, PublicInstructorSerializer,
    TestimonialSerializer,
)
from .services import instructors_with_stats


class PublicReadOnly:
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle, UserRateThrottle]
    http_method_names = ["get", "head", "options"]


class CatalogPagination(PageNumberPagination):
    page_size = 12
    page_size_query_param = "pageSize"
    max_page_size = 50


def card_queryset():
    return Course.objects.published().select_related("category", "instructor", "instructor__instructor_profile")


class CategoryListView(PublicReadOnly, ListAPIView):
    serializer_class = CategorySerializer
    pagination_class = None
    queryset = Category.objects.annotate(
        published_courses=Count("courses", filter=Q(courses__status=Course.Status.PUBLISHED))
    )


class CourseListView(PublicReadOnly, ListAPIView):
    """Published courses only. See filters.py for the parameters."""

    serializer_class = CourseListSerializer
    pagination_class = CatalogPagination
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = CourseFilter
    search_fields = ["title", "subtitle", "instructor__first_name", "instructor__last_name", "category__name"]

    def get_queryset(self):
        return card_queryset()


class CourseDetailView(PublicReadOnly, RetrieveAPIView):
    """Published courses for everyone; drafts etc. only for their instructor and LMS admins (404 for others)."""

    serializer_class = CourseDetailSerializer

    def get_queryset(self):
        lessons = Prefetch("lessons", queryset=Lesson.objects.order_by("order"))
        return (
            Course.objects.visible_to(self.request.user)
            .select_related("category", "instructor", "instructor__instructor_profile")
            .prefetch_related(Prefetch("modules", queryset=Module.objects.order_by("order").prefetch_related(lessons)))
        )

    def retrieve(self, request, *args, **kwargs):
        course = self.get_object()
        context = {
            **self.get_serializer_context(),
            # instructor with published-course and student totals for the "Your instructor" box
            "instructor": instructors_with_stats().filter(pk=course.instructor_id).first() or course.instructor,
            "can_manage": can_manage_course(request.user, course),
        }
        return Response(CourseDetailSerializer(course, context=context).data)


class CourseRelatedView(PublicReadOnly, APIView):
    @extend_schema(responses=CourseListSerializer(many=True))
    def get(self, request, pk):
        course = get_object_or_404(Course.objects.visible_to(request.user), pk=pk)
        others = card_queryset().exclude(pk=course.pk)
        related = list(others.filter(Q(category=course.category_id) | Q(instructor=course.instructor_id))
                       .order_by("-students_count", "-published_at")[:3])
        if len(related) < 3:  # same fallback as the prototype: fill with other published courses
            related += list(others.exclude(pk__in=[c.pk for c in related]).order_by("-published_at")[: 3 - len(related)])
        return Response(CourseListSerializer(related, many=True).data)


class InstructorListView(PublicReadOnly, APIView):
    """Active instructors with at least one published course, most students first. ?top=4"""

    @extend_schema(parameters=[OpenApiParameter("top", int, description="1-50, default 50")],
                   responses=PublicInstructorSerializer(many=True))
    def get(self, request):
        try:
            top = int(request.query_params.get("top", 50))
        except ValueError:
            raise serializers.ValidationError({"top": ["Enter a whole number."]})
        if not 1 <= top <= 50:
            raise serializers.ValidationError({"top": ["Must be between 1 and 50."]})
        rows = (instructors_with_stats().filter(published_courses__gt=0)
                .order_by("-total_students", "-published_courses", "id")[:top])
        return Response(PublicInstructorSerializer(rows, many=True).data)


class TestimonialListView(PublicReadOnly, ListAPIView):
    serializer_class = TestimonialSerializer
    pagination_class = None
    queryset = Testimonial.objects.filter(is_published=True)


class PublicStatsView(PublicReadOnly, APIView):
    """Real counts for the home page counters (no invented numbers)."""

    @extend_schema(responses=inline_serializer("PublicStats", {
        "students": serializers.IntegerField(), "courses": serializers.IntegerField(),
        "instructors": serializers.IntegerField(), "categories": serializers.IntegerField(),
        "new_courses_this_month": serializers.IntegerField(help_text="Published in the last 30 days"),
        "free_courses": serializers.IntegerField()}))
    def get(self, request):
        from datetime import timedelta

        from django.contrib.auth import get_user_model
        from django.utils import timezone

        User = get_user_model()
        published = Course.objects.published()
        return Response({
            "students": User.objects.filter(role="student", status="active").count(),
            "courses": published.count(),
            "instructors": instructors_with_stats().filter(published_courses__gt=0).count(),
            "categories": Category.objects.count(),
            # U37: real numbers for the home page claims (hero badge, call-to-action)
            "new_courses_this_month": published.filter(published_at__gte=timezone.now() - timedelta(days=30)).count(),
            "free_courses": published.count(),  # U137: every published course is free
        })
