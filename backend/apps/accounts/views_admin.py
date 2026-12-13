"""User administration API (Phase 11), mounted at /api/v1/admin/. Active LMS administrators only
(everyone else: 401 anonymous / 403 signed in). Rules live in services_admin.

  GET    users/                       list (?search=&role=&status=&page=&pageSize=&ordering=-joined|name)
  POST   users/                       create {name, email, role, status, invite}
  GET    users/<id>/                  one user
  PATCH  users/<id>/                  {name, email, role, status}
  DELETE users/<id>/                  delete, or anonymise when the user has history -> {result}
  POST   users/<id>/send-reset/       email a password reset code
  GET    users/summary/               counts for the role tabs
  GET    instructor-applications/     pending instructor applications
  POST   instructor-applications/<id>/approve/
  POST   instructor-applications/<id>/decline/   {reason}
"""
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from drf_spectacular.types import OpenApiTypes
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.pagination import StandardPagination
from apps.core.permissions import IsPlatformAdmin

from . import services_admin as svc
from .models import User
from .serializers_admin import DeclineInput, UserCreateInput, UserUpdateInput, application_row, user_row

ADMIN_ONLY = [IsAuthenticated, IsPlatformAdmin]
ORDERING = {"-joined": ("-date_joined", "-id"), "joined": ("date_joined", "id"), "name": ("first_name", "last_name", "id")}


def with_course_counts(queryset):
    """Courses taught (instructors) or enrolled in (students). Reverse relations by name: no import of later apps."""
    return queryset.annotate(
        taught=Count("courses_taught", distinct=True), enrolled=Count("enrollments", distinct=True))


def _row(user, actor):
    user.courses = user.taught if user.role == User.Role.INSTRUCTOR else user.enrolled if user.role == User.Role.STUDENT else 0
    return user_row(user, actor)


class EmailThrottled:
    """Creating users and sending resets send email: limited per administrator."""

    throttle_scope = "admin_email"

    def get_throttles(self):
        return [ScopedRateThrottle()] if self.request.method == "POST" else []


class UserListView(EmailThrottled, APIView):
    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_users_list", parameters=[OpenApiParameter("search", str), OpenApiParameter("role", str),
                               OpenApiParameter("status", str), OpenApiParameter("ordering", str)], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        qs = svc.managed_users()
        params = request.query_params
        if search := params.get("search", "").strip()[:100]:
            for word in search.split():
                qs = qs.filter(Q(first_name__icontains=word) | Q(last_name__icontains=word) | Q(email__icontains=word))
        for key, choices in (("role", User.Role.values), ("status", User.Status.values)):
            if value := params.get(key, ""):
                if value not in choices:
                    raise serializers.ValidationError({key: [f"Unknown {key}."]})
                qs = qs.filter(**{key: value})
        qs = with_course_counts(qs).order_by(*ORDERING.get(params.get("ordering", "-joined"), ORDERING["-joined"]))
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([_row(u, request.user) for u in page])

    @extend_schema(operation_id="admin_users_create", request=UserCreateInput, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        body = UserCreateInput(data=request.data)
        body.is_valid(raise_exception=True)
        user = svc.create_user(request.user, request=request, **body.validated_data)
        return Response(_row(with_course_counts(User.objects.filter(pk=user.pk)).get(), request.user),
                        status=status.HTTP_201_CREATED)


class UserSummaryView(APIView):
    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_users_summary", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        qs = svc.managed_users()
        counts = {r["role"]: r["n"] for r in qs.values("role").annotate(n=Count("id"))}
        return Response({"all": sum(counts.values()), **{role: counts.get(role, 0) for role in User.Role.values},
                         "pending_instructors": svc.applications().count()})


class UserDetailView(APIView):
    permission_classes = ADMIN_ONLY

    def get_user(self, pk):
        return get_object_or_404(with_course_counts(svc.managed_users()), pk=pk)

    @extend_schema(operation_id="admin_user_detail", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        return Response(_row(self.get_user(pk), request.user))

    @extend_schema(operation_id="admin_user_update", request=UserUpdateInput, responses=OpenApiTypes.OBJECT)
    def patch(self, request, pk):
        user = self.get_user(pk)
        body = UserUpdateInput(data=request.data)
        body.is_valid(raise_exception=True)
        svc.update_user(request.user, user, body.validated_data, request=request)
        return Response(_row(self.get_user(pk), request.user))

    @extend_schema(operation_id="admin_user_delete", responses=OpenApiTypes.OBJECT)
    def delete(self, request, pk):
        result = svc.delete_user(request.user, self.get_user(pk), request=request)
        return Response({"result": result})


class UserSendResetView(EmailThrottled, APIView):
    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_user_send_reset", request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        user = get_object_or_404(svc.managed_users(), pk=pk)
        svc.send_reset(request.user, user, request)
        return Response({"detail": f"A password reset code was sent to {user.email}."})


class ApplicationListView(APIView):
    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_applications_list", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response([application_row(u) for u in svc.applications()[:200]])


class ApplicationDecisionView(APIView):
    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_application_decision", request=DeclineInput, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk, decision):
        if decision == "approve":
            user = svc.approve_application(request.user, pk, request=request)
        elif decision == "decline":
            body = DeclineInput(data=request.data)
            body.is_valid(raise_exception=True)
            user = svc.decline_application(request.user, pk, body.validated_data["reason"], request=request)
        else:
            return Response({"detail": "Not found.", "errors": {}}, status=404)
        return Response(_row(with_course_counts(User.objects.filter(pk=user.pk)).get(), request.user))
