"""Dashboard, analytics and report endpoints (Phase 13). All read-only; CSV exports are audited.

* learn/   (active students):    dashboard/, streak/, recommended/
* instructor/ (active instructors, own courses only): dashboard/, students/, students/<id>/,
  students/export.csv, analytics/
* admin/   (LMS admins):         dashboard/, health/, reports/, reports/export.csv
"""
import time

from django.http import Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.permissions import IsPlatformAdmin
from apps.courses.serializers import CourseListSerializer
from apps.courses.workflow import is_active_instructor
from apps.learning.views import STUDENTS

from . import csv
from .services import admin as admin_stats
from .services import instructor as instructor_stats
from .services import student as student_stats

ADMINS = [IsAuthenticated, IsPlatformAdmin]
MONTH_CHOICES = (3, 6, 12)
COURSE = OpenApiParameter("course", int, required=False, description="One of your courses (default: all)")
MONTHS = OpenApiParameter("months", int, required=False, description="3, 6 or 12 (default 12)")


class IsActiveInstructor(BasePermission):
    message = "Only instructor accounts can open instructor analytics."

    def has_permission(self, request, view):
        return is_active_instructor(request.user)


INSTRUCTORS = [IsAuthenticated, IsActiveInstructor]


def _months(request):
    raw = request.query_params.get("months", "12")
    if not raw.isdigit() or int(raw) not in MONTH_CHOICES:
        raise ValidationError({"months": ["Choose 3, 6 or 12."]})
    return int(raw)


def _own_course(request):
    """?course= must be one of the instructor's courses (anything else: 404, nothing leaks)."""
    raw = request.query_params.get("course", "")
    if raw == "":
        return None
    if not raw.isdigit() or not instructor_stats.courses_of(request.user).filter(pk=int(raw)).exists():
        raise Http404
    return int(raw)


# --- Student ----------------------------------------------------------------------------------------------------

class StudentDashboardView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_dashboard", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(student_stats.dashboard(request.user))


class StreakView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_streak", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(student_stats.streak_card(request.user))


class RecommendedView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_recommended", responses=CourseListSerializer(many=True))
    def get(self, request):
        return Response(CourseListSerializer(student_stats.recommended(request.user), many=True).data)


# --- Instructor -------------------------------------------------------------------------------------------------

class InstructorDashboardView(APIView):
    permission_classes = INSTRUCTORS

    @extend_schema(operation_id="instructor_dashboard", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(instructor_stats.dashboard(request.user))


class InstructorStudentsView(APIView):
    permission_classes = INSTRUCTORS

    @extend_schema(operation_id="instructor_students", parameters=[COURSE], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        rows = instructor_stats.student_rows(request.user, _own_course(request))
        return Response({"summary": instructor_stats.students_summary(rows), "results": rows})


class InstructorStudentDetailView(APIView):
    permission_classes = INSTRUCTORS

    @extend_schema(operation_id="instructor_student_detail", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        data = instructor_stats.student_detail(request.user, pk)
        if data is None:
            raise Http404
        return Response(data)


class InstructorStudentsCsvView(APIView):
    permission_classes = INSTRUCTORS

    @extend_schema(operation_id="instructor_students_csv", parameters=[COURSE], responses={(200, "text/csv"): OpenApiTypes.STR})
    def get(self, request):
        course = _own_course(request)
        rows = instructor_stats.student_rows(request.user, course)
        audit(AuditLog.Action.REPORT_EXPORTED, request=request, target_type="report", target_id="instructor-students",
              target_repr="Students (CSV)", metadata={"rows": len(rows), "course_id": course})
        return csv.response("students.csv",
                            ["Name", "Email", "Course", "Progress (%)", "Status", "Grade", "Letter", "At risk",
                             "Enrolled", "Last active"],
                            [[r["student"]["name"], r["student"]["email"], r["course"]["title"], r["progress"],
                              r["status"], r["grade"], r["letter"], r["at_risk"], r["enrolled_at"].date().isoformat(),
                              r["last_active_at"].isoformat(timespec="minutes") if r["last_active_at"] else ""]
                             for r in rows])


class InstructorAnalyticsView(APIView):
    permission_classes = INSTRUCTORS

    @extend_schema(operation_id="instructor_analytics", parameters=[COURSE, MONTHS], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(instructor_stats.analytics(request.user, _own_course(request), _months(request)))


# --- Admin ------------------------------------------------------------------------------------------------------

class AdminDashboardView(APIView):
    permission_classes = ADMINS

    @extend_schema(operation_id="admin_dashboard", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response({"daily_active_users": admin_stats.daily_active_users()})


class AdminHealthView(APIView):
    permission_classes = ADMINS

    @extend_schema(operation_id="admin_health", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        response = Response(admin_stats.health(started=getattr(request, "_started", None) or time.perf_counter()))
        response["Cache-Control"] = "no-store"
        return response

    def initial(self, request, *args, **kwargs):
        request._started = time.perf_counter()
        super().initial(request, *args, **kwargs)


class AdminReportsView(APIView):
    permission_classes = ADMINS

    @extend_schema(operation_id="admin_reports", parameters=[MONTHS], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(admin_stats.reports(_months(request)))


class AdminReportsCsvView(APIView):
    permission_classes = ADMINS

    @extend_schema(operation_id="admin_reports_csv", parameters=[MONTHS], responses={(200, "text/csv"): OpenApiTypes.STR})
    def get(self, request):
        data = admin_stats.reports(_months(request))
        audit(AuditLog.Action.REPORT_EXPORTED, request=request, target_type="report", target_id="platform",
              target_repr="Platform report (CSV)", metadata={"months": data["months"]})
        return csv.response("edunova-report.csv",
                            ["Month", "New users", "Enrollments", "Certificates issued", "Revenue (USD)",
                             "Simulated sales (not revenue)"],
                            [[r["month"].strftime("%Y-%m"), r["users"], r["enrollments"], r["certificates"],
                              r["revenue"], r["simulated_sales"]] for r in data["per_month"]])
