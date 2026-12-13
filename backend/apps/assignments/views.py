"""Assignment API (Phase 9).

Students, under /api/v1/learn/ (active students; everything scoped to request.user — another student's
submission or file id is 404; there is no endpoint that takes a student id):
    GET     assignments/?course=                  my assignments (enrolled, available courses) + my status
    GET     assignments/summary/                  {todo}: the sidebar badge
    GET     courses/<id>/assignments/             one course's assignments (learning page)
    GET     assignments/<id>/                     detail: instructions, rules, attachments, my draft + attempts
    PUT     assignments/<id>/draft/               create/update my draft {text}
    POST    submissions/<id>/files/               add a file to my draft (multipart "file")
    DELETE  submission-files/<id>/                remove a file from my draft
    POST    submissions/<id>/submit/              submit my draft {text?} (a repeated submit returns it unchanged)
    POST    submissions/<id>/withdraw/            withdraw an ungraded submission
    GET     submission-files/<id>/download/       my own file
    GET     assignment-attachments/<id>/download/ the instructor's attachment

Course owners and LMS admins, under /api/v1/manage/ (another instructor's objects: 404):
    GET/POST          courses/<id>/assignments/
    GET/PATCH/DELETE  assignments/<id>/
    POST              assignments/<id>/attachments/          (multipart "file")
    DELETE            assignment-attachments/<id>/
    GET               assignment-attachments/<id>/download/
    GET               submissions/?course=&assignment=&status=&search=
    GET               submissions/summary/                   {needsReview}: the sidebar badge
    GET               submissions/<id>/
    POST              submissions/<id>/grade/
    POST              submissions/<id>/request-resubmission/
    GET               submission-files/<id>/download/
"""
from django.db.models import Count, Prefetch, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.courses import workflow
from apps.courses.views_manage import MANAGERS
from apps.learning import services as learning
from apps.learning.views import STUDENTS

from . import services
from .models import Assignment, AssignmentAttachment, Submission, SubmissionFile
from .serializers import (AssignmentInput, GradeInput, ResubmitInput, TextInput, attachment_row, file_row,
                          manage_assignment_detail, manage_assignment_summary, manage_submission_detail,
                          manage_submission_row, student_assignment_detail, student_assignment_row, student_submission)

ST = Submission.Status
FILE_SCHEMA = {"multipart/form-data": {"type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}}
LIST_LIMIT = 500


def _private(response):
    response["Cache-Control"] = "private, no-store"
    return response


def _download(field_file, name):
    """A private file, always as a download (never rendered by the browser), never cached."""
    try:
        handle = field_file.open("rb")
    except FileNotFoundError:
        raise NotFound("File not found.")
    response = FileResponse(handle, as_attachment=True, filename=name, content_type="application/octet-stream")
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["X-Content-Type-Options"] = "nosniff"
    return _private(response)


def _upload(request):
    upload = request.FILES.get("file")
    if upload is None or len(request.FILES) != 1:
        raise ValidationError({"file": ["Send exactly one file in the field “file”."]})
    return upload


# --- Students ------------------------------------------------------------------------------------------------------------

def _detail(user, assignment):
    assignment = (Assignment.objects.select_related("course", "module", "lesson__module")
                  .prefetch_related("criteria", "attachments").get(pk=assignment.pk))
    rows = list(Submission.objects.filter(assignment=assignment, student=user)
                .select_related("graded_by").prefetch_related("files"))
    return _private(Response(student_assignment_detail(assignment, services.State(assignment, rows))))


def _student_list(user, course_id=None):
    assignments = list(services.student_assignments(user, course_id))
    states = services.states_for(user, assignments)
    return [student_assignment_row(a, states[a.pk]) for a in assignments]


class MyAssignmentListView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_my_assignments", parameters=[OpenApiParameter("course", int)],
                   responses=OpenApiTypes.OBJECT)
    def get(self, request):
        course = request.query_params.get("course")
        if course is not None and not course.isdigit():
            return Response([])
        return _private(Response(_student_list(request.user, int(course) if course else None)))


class MyAssignmentSummaryView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_assignment_summary", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return _private(Response({"todo": services.todo_count(request.user)}))


class CourseAssignmentListView(APIView):
    permission_classes = STUDENTS

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        learning.get_learn_course(request.user, pk)  # 403 not enrolled / 404 not available
        return _private(Response(_student_list(request.user, pk)))


class AssignmentDetailView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_assignment_detail", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        assignment, _ = services.student_assignment(request.user, pk)
        return _detail(request.user, assignment)


class DraftView(APIView):
    permission_classes = STUDENTS

    @extend_schema(request=TextInput, responses=OpenApiTypes.OBJECT)
    def put(self, request, pk):
        body = TextInput(data=request.data)
        body.is_valid(raise_exception=True)
        services.save_draft(request.user, pk, body.validated_data.get("text"))
        assignment, _ = services.student_assignment(request.user, pk)
        return _detail(request.user, assignment)


class SubmissionFilesView(APIView):
    permission_classes = STUDENTS
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "assignment_upload"

    @extend_schema(request=FILE_SCHEMA, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        row = services.add_file(request.user, pk, _upload(request))
        return _private(Response(file_row(row, "learn"), status=status.HTTP_201_CREATED))


class SubmissionFileView(APIView):
    permission_classes = STUDENTS

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        services.remove_file(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SubmitView(APIView):
    permission_classes = STUDENTS
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "assignment_submit"

    @extend_schema(request=TextInput, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        body = TextInput(data=request.data)
        body.is_valid(raise_exception=True)
        sub, _ = services.submit(request.user, pk, body.validated_data.get("text"))
        return _detail(request.user, sub.assignment)


class WithdrawView(APIView):
    permission_classes = STUDENTS

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        sub = services.withdraw(request.user, pk)
        return _detail(request.user, sub.assignment)


class StudentFileDownloadView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_submission_file_download",
                   responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        row = SubmissionFile.objects.filter(pk=pk, submission__student=request.user).first()
        if row is None:
            raise NotFound("File not found.")
        return _download(row.file, row.original_name)


class StudentAttachmentDownloadView(APIView):
    permission_classes = STUDENTS

    @extend_schema(operation_id="learn_attachment_download",
                   responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        att = AssignmentAttachment.objects.filter(pk=pk).first()
        if att is None:
            raise NotFound("File not found.")
        services.student_assignment(request.user, att.assignment_id)  # 403/404 otherwise
        return _download(att.file, att.original_name)


# --- Course owners / LMS admins ----------------------------------------------------------------------------------------------

def _managed(request, pk):
    return get_object_or_404(services.managed_assignments(request.user)
                             .select_related("course", "module", "lesson__module")
                             .prefetch_related("criteria", "attachments"), pk=pk)


def _with_counts(qs):
    return qs.annotate(submission_count=Count("submissions", filter=~Q(submissions__status=ST.DRAFT), distinct=True),
                       to_review=Count("submissions", filter=Q(submissions__status=ST.SUBMITTED), distinct=True))


class ManageCourseAssignmentsView(APIView):
    permission_classes = MANAGERS

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        course = get_object_or_404(workflow.managed_courses(request.user), pk=pk)
        rows = _with_counts(course.assignments.select_related("module", "lesson__module")).order_by(
            "module__order", "lesson__order", "pk")
        return Response([manage_assignment_summary(a) for a in rows])

    @extend_schema(request=AssignmentInput, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        course = get_object_or_404(workflow.managed_courses(request.user), pk=pk)
        body = AssignmentInput(data=request.data)
        body.is_valid(raise_exception=True)
        assignment = services.create_assignment(course, body.validated_data, request.user, request)
        return Response(manage_assignment_detail(_managed(request, assignment.pk)), status=status.HTTP_201_CREATED)


class ManageAssignmentView(APIView):
    permission_classes = MANAGERS

    @extend_schema(operation_id="manage_assignment_detail", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        return Response(manage_assignment_detail(_managed(request, pk)))

    @extend_schema(request=AssignmentInput, responses=OpenApiTypes.OBJECT)
    def patch(self, request, pk):
        body = AssignmentInput(data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        services.update_assignment(_managed(request, pk), body.validated_data, request.user, request)
        return Response(manage_assignment_detail(_managed(request, pk)))

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        services.delete_assignment(_managed(request, pk), request.user, request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ManageAttachmentsView(APIView):
    permission_classes = MANAGERS
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request=FILE_SCHEMA, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        att = services.add_attachment(_managed(request, pk), _upload(request), request.user)
        return Response(attachment_row(att, "manage"), status=status.HTTP_201_CREATED)


def _managed_attachment(request, pk):
    return get_object_or_404(AssignmentAttachment.objects.select_related("assignment__course")
                             .filter(assignment__in=services.managed_assignments(request.user)), pk=pk)


class ManageAttachmentView(APIView):
    permission_classes = MANAGERS

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        services.remove_attachment(_managed_attachment(request, pk), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ManageAttachmentDownloadView(APIView):
    permission_classes = MANAGERS

    @extend_schema(operation_id="manage_attachment_download",
                   responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        att = _managed_attachment(request, pk)
        return _download(att.file, att.original_name)


class ManageSubmissionListView(APIView):
    permission_classes = MANAGERS

    @extend_schema(parameters=[OpenApiParameter("course", int), OpenApiParameter("assignment", int),
                               OpenApiParameter("status", str, description="needs_review | late | graded | "
                                                                           "resubmission_requested | withdrawn | all"),
                               OpenApiParameter("search", str)],
                   responses=OpenApiTypes.OBJECT)
    def get(self, request):
        qs = (services.managed_submissions(request.user)
              .select_related("student", "assignment__course").annotate(file_count=Count("files")))
        params = request.query_params
        for key, field in (("course", "assignment__course_id"), ("assignment", "assignment_id")):
            if params.get(key):
                if not params[key].isdigit():
                    return Response([])
                qs = qs.filter(**{field: int(params[key])})
        wanted = params.get("status", "")
        filters = {"needs_review": Q(status=ST.SUBMITTED, is_late=False), "late": Q(status=ST.SUBMITTED, is_late=True),
                   "graded": Q(status=ST.GRADED), "resubmission_requested": Q(status=ST.RESUBMISSION_REQUESTED),
                   "withdrawn": Q(status=ST.WITHDRAWN), "all": Q()}
        if wanted and wanted not in filters:
            raise ValidationError({"status": [f"Use one of: {', '.join(filters)}."]})
        qs = qs.filter(filters[wanted]) if wanted else qs.exclude(status=ST.WITHDRAWN)
        search = params.get("search", "").strip()[:100]
        if search:
            qs = qs.filter(Q(student__first_name__icontains=search) | Q(student__last_name__icontains=search)
                           | Q(student__email__icontains=search) | Q(assignment__title__icontains=search))
        rows = qs.order_by("-submitted_at", "-pk")[:LIST_LIMIT]
        return _private(Response([manage_submission_row(s) for s in rows]))


class ManageSubmissionSummaryView(APIView):
    permission_classes = MANAGERS

    @extend_schema(operation_id="manage_submission_summary", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return _private(Response({"needs_review": services.needs_review_count(request.user)}))


def _submission_response(request, pk):
    sub = get_object_or_404(services.managed_submissions(request.user)
                            .select_related("student", "assignment__course", "graded_by")
                            .prefetch_related("files", "grade_history"), pk=pk)
    attempts = (Submission.objects.filter(assignment=sub.assignment, student=sub.student).exclude(status=ST.DRAFT)
                .order_by("-attempt_number"))
    return _private(Response(manage_submission_detail(sub, attempts)))


class ManageSubmissionView(APIView):
    permission_classes = MANAGERS

    @extend_schema(operation_id="manage_submission_detail", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        return _submission_response(request, pk)


class GradeView(APIView):
    permission_classes = MANAGERS

    @extend_schema(request=GradeInput, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        body = GradeInput(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        services.grade(request.user, pk, score_percent=d.get("score_percent"), rubric_scores=d.get("rubric_scores"),
                       feedback=d["feedback"], waive_late_penalty=d["waive_late_penalty"], notify=d["notify"],
                       request=request)
        return _submission_response(request, pk)


class RequestResubmissionView(APIView):
    permission_classes = MANAGERS

    @extend_schema(request=ResubmitInput, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        body = ResubmitInput(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        services.request_resubmission(request.user, pk, note=d["note"], resubmit_until=d["resubmit_until"],
                                      notify=d["notify"], request=request)
        return _submission_response(request, pk)


class ManageFileDownloadView(APIView):
    permission_classes = MANAGERS

    @extend_schema(operation_id="manage_submission_file_download",
                   responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        row = get_object_or_404(SubmissionFile.objects.filter(submission__in=services.managed_submissions(request.user)),
                                pk=pk)
        return _download(row.file, row.original_name)
