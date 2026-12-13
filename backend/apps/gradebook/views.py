"""Editable gradebook API (§4.10): `GET/PUT /api/v1/instructor/gradebook/?course=<id>`.

Course owners (active instructors) and LMS admins only; any other course answers 404."""
from django.http import Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.courses.views_manage import MANAGERS
from apps.courses.workflow import managed_courses
from apps.learning.views_progress import StrictInput

from . import services

COURSE = OpenApiParameter("course", int, required=True, description="Course id")


class CellInput(StrictInput):
    enrollment_id = serializers.IntegerField()
    type = serializers.ChoiceField(choices=[services.QUIZ, services.ASSIGNMENT])
    id = serializers.IntegerField()
    score = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, allow_null=True)


class GradebookInput(StrictInput):
    cells = CellInput(many=True, allow_empty=False, max_length=2000)
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


def _course(request):
    raw = request.query_params.get("course", "")
    if not raw.isdigit():
        raise Http404
    course = managed_courses(request.user).filter(pk=int(raw)).first()
    if course is None:
        raise Http404
    return course


class GradebookView(APIView):
    permission_classes = MANAGERS

    @extend_schema(operation_id="gradebook_read", parameters=[COURSE], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(services.course_gradebook(_course(request)))

    @extend_schema(operation_id="gradebook_save", parameters=[COURSE], request=GradebookInput,
                   responses=OpenApiTypes.OBJECT)
    def put(self, request):
        course = _course(request)
        body = GradebookInput(data=request.data)
        body.is_valid(raise_exception=True)
        counts = services.save_overrides(course, body.validated_data["cells"], request.user,
                                         reason=body.validated_data["reason"], request=request)
        return Response({**counts, **services.course_gradebook(course)})
