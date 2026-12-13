"""Learning API (Phase 7), mounted at /api/v1/learn/.

Everything is scoped to request.user: there is no endpoint that takes a student id, so another
student's enrollment, progress, notes or bookmarks can't be addressed at all (their ids -> 404).
Suspended accounts lose their session (ActiveAccountMiddleware) and get 401 like anonymous users.
"""
from django.db.models import Count, F, Prefetch, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from apps.courses.models import Course, Lesson, LessonResource, Module
from apps.courses.serializers import CourseListSerializer
from apps.courses.workflow import Conflict
from apps.courses.video import embed_url, parse_video_url

from . import services
from .models import CourseBookmark, Enrollment, LessonBookmark, LessonNote
from .serializers import (EnrollInput, EnrollmentSerializer, LessonBookmarkSerializer, NoteSerializer, ProgressInput,
                          resource_data)

MAX_NOTES_PER_LESSON = 200
MAX_BOOKMARKS = 500


class IsActiveStudent(BasePermission):
    message = "This is only available to student accounts."

    def has_permission(self, request, view):
        return services.is_active_student(request.user)


STUDENTS = [IsAuthenticated, IsActiveStudent]


def _origin(request) -> str:
    return f"{request.scheme}://{request.get_host()}"


def _enrollments(user):
    return (Enrollment.objects.filter(student=user)
            .select_related("course__category", "course__instructor", "course__instructor__instructor_profile",
                            "last_lesson")
            .annotate(completed_lessons=Count("lesson_progress", filter=Q(lesson_progress__completed=True)))
            # explicit: Django drops Meta.ordering on aggregate (GROUP BY) queries
            .order_by(F("last_accessed_at").desc(nulls_last=True), "-enrolled_at", "-pk"))


# --- Enrollment -----------------------------------------------------------------------------------------------

class EnrollView(APIView):
    permission_classes = STUDENTS
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "enroll"

    @extend_schema(request=EnrollInput, responses={201: EnrollmentSerializer})
    def post(self, request, pk):
        data = EnrollInput(data=request.data)
        data.is_valid(raise_exception=True)
        enrollment = services.enroll(request.user, pk, expected_price=data.validated_data.get("expected_price"),
                                     request=request)
        row = _enrollments(request.user).get(pk=enrollment.pk)
        return Response(EnrollmentSerializer(row).data, status=status.HTTP_201_CREATED)


class EnrollmentListView(APIView):
    """My enrollments (My Courses, dashboard, "am I enrolled?" on the course page)."""

    permission_classes = STUDENTS

    @extend_schema(parameters=[OpenApiParameter("course", int), OpenApiParameter("status", str)],
                   responses=EnrollmentSerializer(many=True))
    def get(self, request):
        rows = _enrollments(request.user)
        course = request.query_params.get("course")
        if course is not None:
            if not course.isdigit():
                return Response([])
            rows = rows.filter(course_id=int(course))
        state = request.query_params.get("status")
        if state:
            rows = rows.filter(status=state)
        return Response(EnrollmentSerializer(rows[:500], many=True).data)


# --- Learning page ----------------------------------------------------------------------------------------------

class LearnCourseView(APIView):
    """Course outline + my progress for the learning page (enrolled students only)."""

    permission_classes = STUDENTS

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        enrollment = services.get_learn_course(request.user, pk)
        course = (Course.objects.select_related("instructor")
                  .prefetch_related(Prefetch("modules", queryset=Module.objects.order_by("order").prefetch_related(
                      Prefetch("lessons", queryset=Lesson.objects.order_by("order")))))
                  .get(pk=enrollment.course_id))
        done = services.completed_lesson_ids(enrollment)
        lesson_ids = [lesson.pk for module in course.modules.all() for lesson in module.lessons.all()]
        return Response({
            "course": {
                "id": course.pk, "title": course.title, "instructor_name": course.instructor.full_name,
                "color": course.color, "icon": course.icon,
                "thumbnail_url": course.thumbnail.url if course.thumbnail else None,
            },
            "enrollment": {
                "id": enrollment.pk, "status": enrollment.status, "progress": enrollment.progress,
                "access_type": enrollment.access_type, "enrolled_at": enrollment.enrolled_at,
                "completed_at": enrollment.completed_at, "last_accessed_at": enrollment.last_accessed_at,
                "completed_lessons": len(done & set(lesson_ids)), "total_lessons": len(lesson_ids),
                "resume_lesson_id": services.resume_lesson_id(enrollment, lesson_ids, done),
            },
            "curriculum": [{
                "id": module.pk, "title": module.title, "order": module.order,
                "lessons": [{"id": lesson.pk, "title": lesson.title, "type": lesson.type,
                             "duration": lesson.duration_label, "is_preview": lesson.is_preview,
                             "completed": lesson.pk in done} for lesson in module.lessons.all()],
            } for module in course.modules.all()],
        })


class LessonView(APIView):
    """Lesson content. Enrolled students: everything (and the resume point moves here).
    Visitors: explicitly free-preview lessons of published courses only, without materials."""

    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle, UserRateThrottle]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        lesson, mode, enrollment = services.lesson_access(request.user, pk)
        module, course = lesson.module, lesson.module.course
        progress = services.open_lesson(enrollment, lesson) if mode == "enrolled" else None
        start = progress.position_seconds if progress and not progress.completed else 0
        video_ref = parse_video_url(lesson.video_url) if lesson.type == Lesson.Type.VIDEO else None
        data = {
            "id": lesson.pk, "title": lesson.title, "type": lesson.type, "duration": lesson.duration_label,
            "duration_seconds": lesson.duration_seconds, "is_preview": lesson.is_preview,
            "body": lesson.body, "key_takeaways": lesson.key_takeaways,
            "video": {"provider": video_ref.provider,
                      "embed_url": embed_url(lesson.video_url, start=start, origin=_origin(request))} if video_ref else None,
            "module": {"id": module.pk, "title": module.title, "number": module.order},
            "number": lesson.order,
            "course": {"id": course.pk, "title": course.title, "instructor_name": course.instructor.full_name},
            "access": mode,
            "resources": [], "notes": [], "bookmarked": False, "completed": False, "position_seconds": 0,
            "previous_lesson_id": None, "next_lesson_id": None,
        }
        if mode in ("enrolled", "manager"):
            ordered = services.course_lesson_ids(course.pk)
            i = ordered.index(lesson.pk)
            data["previous_lesson_id"] = ordered[i - 1] if i > 0 else None
            data["next_lesson_id"] = ordered[i + 1] if i + 1 < len(ordered) else None
            data["resources"] = [resource_data(r) for r in lesson.resources.order_by("order", "pk")]
        if mode == "enrolled":
            data["completed"] = progress.completed
            data["position_seconds"] = progress.position_seconds
            data["bookmarked"] = LessonBookmark.objects.filter(student=request.user, lesson=lesson).exists()
            notes = LessonNote.objects.filter(student=request.user, lesson=lesson)
            data["notes"] = NoteSerializer(notes, many=True).data
        return Response(data)


class LessonCompleteView(APIView):
    permission_classes = STUDENTS

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        lesson, enrollment = services.require_enrolled_lesson(request.user, pk)
        already = enrollment.lesson_progress.filter(lesson=lesson, completed=True).exists()
        refusal = None if already else services.manual_completion_refusal(enrollment, lesson)
        if refusal:
            raise Conflict(refusal)
        course_completed = services.complete_lesson(enrollment, lesson, request=request)
        enrollment.refresh_from_db()
        return Response({
            "lesson_id": lesson.pk, "completed": True, "course_completed": course_completed,
            "enrollment": {"status": enrollment.status, "progress": enrollment.progress,
                           "completed_lessons": enrollment.lesson_progress.filter(completed=True).count(),
                           "total_lessons": Lesson.objects.filter(module__course_id=enrollment.course_id).count()},
        })


class LessonProgressView(APIView):
    """Player heartbeat (about every 30 s): resume position + study time."""

    permission_classes = STUDENTS
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "progress"

    @extend_schema(request=ProgressInput, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        data = ProgressInput(data=request.data)
        data.is_valid(raise_exception=True)
        lesson, enrollment = services.require_enrolled_lesson(request.user, pk)
        row, added = services.record_progress(enrollment, lesson,
                                              position_seconds=data.validated_data.get("position_seconds"),
                                              watched_seconds=data.validated_data.get("watched_seconds", 0))
        return Response({"position_seconds": row.position_seconds, "study_seconds_added": added})


# --- Notes ----------------------------------------------------------------------------------------------------

class LessonNotesView(APIView):
    permission_classes = STUDENTS

    @extend_schema(responses=NoteSerializer(many=True))
    def get(self, request, pk):
        lesson, _ = services.require_enrolled_lesson(request.user, pk)
        return Response(NoteSerializer(LessonNote.objects.filter(student=request.user, lesson=lesson), many=True).data)

    @extend_schema(request=NoteSerializer, responses={201: NoteSerializer})
    def post(self, request, pk):
        lesson, _ = services.require_enrolled_lesson(request.user, pk)
        serializer = NoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if LessonNote.objects.filter(student=request.user, lesson=lesson).count() >= MAX_NOTES_PER_LESSON:
            return Response({"detail": f"A lesson can hold at most {MAX_NOTES_PER_LESSON} notes."},
                            status=status.HTTP_400_BAD_REQUEST)
        note = serializer.save(student=request.user, lesson=lesson)
        return Response(NoteSerializer(note).data, status=status.HTTP_201_CREATED)


class NoteDetailView(APIView):
    permission_classes = STUDENTS

    def _note(self, request, pk):
        return get_object_or_404(LessonNote, pk=pk, student=request.user)  # another student's note -> 404

    @extend_schema(request=NoteSerializer, responses=NoteSerializer)
    def patch(self, request, pk):
        note = self._note(request, pk)
        serializer = NoteSerializer(note, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        self._note(request, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Bookmarks --------------------------------------------------------------------------------------------------

class CourseBookmarkListView(APIView):
    """Saved courses that are still public (cards)."""

    permission_classes = STUDENTS

    @extend_schema(responses=CourseListSerializer(many=True))
    def get(self, request):
        ids = CourseBookmark.objects.filter(student=request.user).values_list("course_id", flat=True)
        courses = (Course.objects.published().filter(pk__in=list(ids))
                   .select_related("category", "instructor", "instructor__instructor_profile"))
        order = {pk: i for i, pk in enumerate(ids)}
        return Response(CourseListSerializer(sorted(courses, key=lambda c: order[c.pk]), many=True).data)


class CourseBookmarkView(APIView):
    permission_classes = STUDENTS

    @extend_schema(request=None, responses={204: None})
    def put(self, request, pk):
        course = get_object_or_404(Course.objects.published(), pk=pk)
        if CourseBookmark.objects.filter(student=request.user).count() >= MAX_BOOKMARKS:
            return Response({"detail": "You have reached the bookmark limit."}, status=status.HTTP_400_BAD_REQUEST)
        CourseBookmark.objects.get_or_create(student=request.user, course=course)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        CourseBookmark.objects.filter(student=request.user, course_id=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class LessonBookmarkListView(APIView):
    permission_classes = STUDENTS

    @extend_schema(responses=LessonBookmarkSerializer(many=True))
    def get(self, request):
        rows = (LessonBookmark.objects.filter(student=request.user,
                                              lesson__module__course__enrollments__student=request.user,
                                              lesson__module__course__status__in=services.ACCESSIBLE_STATUSES)
                .select_related("lesson__module__course").distinct())
        return Response(LessonBookmarkSerializer(rows, many=True).data)


class LessonBookmarkView(APIView):
    permission_classes = STUDENTS

    @extend_schema(request=None, responses={204: None})
    def put(self, request, pk):
        lesson, _ = services.require_enrolled_lesson(request.user, pk)
        if LessonBookmark.objects.filter(student=request.user).count() >= MAX_BOOKMARKS:
            return Response({"detail": "You have reached the bookmark limit."}, status=status.HTTP_400_BAD_REQUEST)
        LessonBookmark.objects.get_or_create(student=request.user, lesson=lesson)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        LessonBookmark.objects.filter(student=request.user, lesson_id=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Materials --------------------------------------------------------------------------------------------------

class ResourceDownloadView(APIView):
    """A private learning material, for students enrolled in its course. Always a download
    (never rendered by the browser), never cached by shared caches."""

    permission_classes = STUDENTS

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        resource = LessonResource.objects.filter(pk=pk).select_related("lesson").first()
        if resource is None:
            raise NotFound("Material not found.")
        services.require_enrolled_lesson(request.user, resource.lesson_id)  # 403/404 otherwise
        if not resource.file:
            raise NotFound("This material is a link, not a file.")
        try:
            handle = resource.file.open("rb")
        except FileNotFoundError:
            raise NotFound("Material not found.")
        name = resource.original_name or resource.file.name.rsplit("/", 1)[-1]
        response = FileResponse(handle, as_attachment=True, filename=name, content_type="application/octet-stream")
        response["Cache-Control"] = "private, no-store"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        response["X-Content-Type-Options"] = "nosniff"
        return response
