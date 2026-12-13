"""Course management API (Phase 6), mounted at /api/v1/manage/.

Who: active instructors (their own courses) and active LMS administrators (all courses). Students,
pending/suspended accounts: 403. Anonymous: 401. Every object is looked up through the
workflow.managed_*() querysets, so another instructor's course/module/lesson/material is 404 —
whether addressed in the URL or referenced by id inside a request body.
"""
import re

from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.permissions import is_platform_admin

from django.http import FileResponse

from apps.core.storage import private_storage

from . import revisions, workflow
from .models import Course, CourseRevision, Lesson, LessonResource, Module
from .serializers_manage import (
    CourseWriteSerializer, CurriculumInput, LessonManageSerializer, ManageCourseDetailSerializer,
    ManageCourseListSerializer, ModuleManageSerializer, RejectInput, ReorderInput, ResourceLinkInput,
    ResourceSerializer,
)
from .uploads import RESOURCES_PER_LESSON, process_resource, process_thumbnail

A = AuditLog.Action


class CanManageCourses(BasePermission):
    message = "Only instructors and administrators can manage courses."

    def has_permission(self, request, view):
        return workflow.can_use_course_management(request.user)


MANAGERS = [IsAuthenticated, CanManageCourses]


class ManagePagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "pageSize"
    max_page_size = 100


def course_detail_queryset(user):
    return (workflow.managed_courses(user).select_related("category", "instructor", "instructor__instructor_profile")
            .prefetch_related("modules__lessons__resources", "review_decisions")
            .annotate(module_count=Count("modules", distinct=True)))


def get_course(request, pk):
    return get_object_or_404(course_detail_queryset(request.user), pk=pk)


def course_payload(request, course):
    """The detail as the course builder needs it. For a published course with open changes (U43) the
    proposal is laid over the live values, and `revision` says what is waiting; live rows are untouched."""
    course = get_course(request, course.pk)  # fresh, with annotations/prefetches
    data = ManageCourseDetailSerializer(course).data
    rev = revisions.open_revision(course)
    if rev is not None:
        data = revisions.working_copy(course, rev, data)
    data["revision"] = revisions.summary(rev)
    return data


def detail_response(request, course, status_code=200):
    return Response(course_payload(request, course), status=status_code)


STRUCTURE_LOCKED = ("This course is published. Add, remove, move or reorder its modules and lessons in the course "
                    "builder: those changes go to an administrator for review while students keep the current version.")
MATERIALS_LOCKED = ("A link of a published course can't be changed. Remove the material and add a new one: "
                    "both go to an administrator for review.")
MATERIAL_PROPOSED = ("Saved as a change for review. Students keep the current materials until an administrator approves.")


def block_structure(course, user, message=STRUCTURE_LOCKED):
    if revisions.needs_review(course, user):
        raise workflow.Conflict(message)


def review_answer(result, item):
    """Answer of a single-item edit on a published course: 202 when it waits for review, else the live item."""
    if result["review"]:
        return Response({"detail": "Saved as a change for review. Students keep the current version until an "
                                   "administrator approves.", "review": True, "reasons": result["reasons"]},
                        status=status.HTTP_202_ACCEPTED)
    return Response(item)


def curriculum_changed(request, course, op, **meta):
    workflow.touch(course)
    audit(A.CURRICULUM_CHANGED, request=request, target=course, metadata={"op": op, **meta})


# --- Courses ---------------------------------------------------------------------------------------------------------

class ManageCourseListView(APIView):
    permission_classes = MANAGERS

    @extend_schema(parameters=[OpenApiParameter("status", str, many=True), OpenApiParameter("search", str),
                               OpenApiParameter("instructor", int, description="Administrators only")],
                   responses=ManageCourseListSerializer(many=True))
    def get(self, request):
        qs = course_detail_queryset(request.user).order_by("-updated_at", "-id")
        statuses = [s for s in request.query_params.getlist("status") if s]
        if statuses:
            invalid = set(statuses) - set(Course.Status.values)
            if invalid:
                raise serializers.ValidationError({"status": [f"Unknown status: {', '.join(sorted(invalid))}."]})
            qs = qs.filter(status__in=statuses)
        if search := request.query_params.get("search", "").strip():
            qs = qs.filter(title__icontains=search)
        if instructor := request.query_params.get("instructor"):
            if not is_platform_admin(request.user):
                raise PermissionDenied("Only administrators can filter by instructor.")
            if not instructor.isdigit():
                raise serializers.ValidationError({"instructor": ["Enter a whole number."]})
            qs = qs.filter(instructor_id=int(instructor))
        paginator = ManagePagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        open_revs = {r.course_id: r for r in CourseRevision.objects.filter(
            course__in=[c.pk for c in page], status__in=CourseRevision.OPEN).prefetch_related("decisions")}
        rows = ManageCourseListSerializer(page, many=True).data
        for row in rows:
            row["revision"] = revisions.summary(open_revs.get(row["id"]))
        return paginator.get_paginated_response(rows)

    @extend_schema(request=CourseWriteSerializer, responses={201: ManageCourseDetailSerializer})
    def post(self, request):
        serializer = CourseWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        instructor = data.pop("instructor", None)
        if is_platform_admin(request.user):
            if instructor is None:
                raise serializers.ValidationError({"instructor": ["Choose the instructor who owns this course."]})
        else:
            if instructor is not None and instructor != request.user:
                raise PermissionDenied("Only administrators can create courses for another instructor.")
            instructor = request.user
        from django.utils import timezone

        course = Course.objects.create(instructor=instructor, status=Course.Status.DRAFT,
                                       content_updated_on=timezone.localdate(), **data)
        audit(A.COURSE_CREATED, request=request, target=course, metadata={"instructor_id": instructor.pk})
        return detail_response(request, course, status.HTTP_201_CREATED)


class ManageCourseDetailView(APIView):
    permission_classes = MANAGERS

    @extend_schema(responses=ManageCourseDetailSerializer)
    def get(self, request, pk):
        return detail_response(request, get_course(request, pk))

    @extend_schema(request=CourseWriteSerializer, responses=ManageCourseDetailSerializer)
    def patch(self, request, pk):
        course = get_course(request, pk)
        workflow.assert_editable(course, request.user)
        serializer = CourseWriteSerializer(course, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if "instructor" in serializer.validated_data and not is_platform_admin(request.user):
            raise PermissionDenied("Only administrators can change a course's instructor.")
        if revisions.needs_review(course, request.user):  # U43: significant changes wait for review
            result = revisions.propose_basics(course, serializer.validated_data, request.user, request=request)
            if result["review"]:
                audit(A.COURSE_UPDATED, request=request, target=course,
                      metadata={"fields": [], "fields_for_review": result["review"], "fields_live": result["live"]})
            return detail_response(request, course)
        changed = sorted(k for k, v in serializer.validated_data.items() if getattr(course, k) != v)
        serializer.save()
        workflow.touch(course)
        audit(A.COURSE_UPDATED, request=request, target=course, metadata={"fields": changed})
        return detail_response(request, course)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        workflow.delete(get_course(request, pk), request.user, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ManageCourseActionView(APIView):
    """POST /manage/courses/<id>/<action>/ — submit, withdraw, unpublish, archive, restore, duplicate;
    approve and reject are for LMS administrators only."""

    permission_classes = MANAGERS
    ACTIONS = {"submit", "withdraw", "unpublish", "archive", "restore", "duplicate", "approve", "reject",
               "discard", "feature", "unfeature"}
    ADMIN_ONLY = {"approve", "reject", "feature", "unfeature"}

    @extend_schema(operation_id="manage_course_action", request=RejectInput, responses=ManageCourseDetailSerializer,
                   description="action: submit | withdraw | unpublish | archive | restore | duplicate | approve | reject")
    def post(self, request, pk, action):
        if action not in self.ACTIONS:
            return Response({"detail": "Not found.", "errors": {}}, status=404)
        course = get_course(request, pk)
        if action in self.ADMIN_ONLY and not is_platform_admin(request.user):
            raise PermissionDenied("Only administrators can approve, reject or feature courses.")
        if course.status == Course.Status.PUBLISHED and action in ("submit", "withdraw"):
            getattr(revisions, action)(course, request.user, request=request)  # U43: the open changes
        elif action == "discard":
            revisions.discard(course, request.user, request=request)
        elif action in ("feature", "unfeature"):
            workflow.set_featured(course, request.user, action == "feature", request=request)
        elif action == "reject":
            body = RejectInput(data=request.data)
            body.is_valid(raise_exception=True)
            workflow.reject(course, request.user, body.validated_data["reason"], body.validated_data["message"], request=request)
        elif action == "duplicate":
            clone = workflow.duplicate(course, request.user, request=request)
            return detail_response(request, clone, status.HTTP_201_CREATED)
        elif action == "approve":
            workflow.approve(course, request.user, request=request)
        else:
            getattr(workflow, action)(course, request.user, request=request)
        return detail_response(request, course)


class ManageThumbnailView(APIView):
    """POST multipart {file} (validated + re-encoded image) / DELETE."""

    permission_classes = MANAGERS
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request={"multipart/form-data": {"type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}},
                   responses=ManageCourseDetailSerializer)
    def post(self, request, pk):
        course = get_course(request, pk)
        workflow.assert_editable(course, request.user)
        upload = request.FILES.get("file")
        if upload is None:
            raise serializers.ValidationError({"file": ["Choose an image to upload."]})
        image = process_thumbnail(upload)
        if revisions.needs_review(course, request.user):
            revisions.propose_thumbnail(course, image, request.user, request=request)
            return detail_response(request, course)
        old = course.thumbnail.name if course.thumbnail else None
        with transaction.atomic():
            course.thumbnail.save(image.name, image, save=True)
            if old:
                storage = course.thumbnail.storage
                transaction.on_commit(lambda: storage.delete(old))
            audit(A.COURSE_THUMBNAIL_CHANGED, request=request, target=course, metadata={"op": "upload"})
        return detail_response(request, course)

    @extend_schema(responses=ManageCourseDetailSerializer)
    def delete(self, request, pk):
        course = get_course(request, pk)
        workflow.assert_editable(course, request.user)
        if revisions.needs_review(course, request.user):
            revisions.propose_thumbnail_removal(course, request.user, request=request)
            return detail_response(request, course)
        if course.thumbnail:
            course.thumbnail.delete(save=True)
            audit(A.COURSE_THUMBNAIL_CHANGED, request=request, target=course, metadata={"op": "remove"})
        return detail_response(request, course)


class ManageCurriculumView(APIView):
    """GET the full curriculum / PUT it as a whole (the course builder's step 2), atomically."""

    permission_classes = MANAGERS

    @extend_schema(responses=ModuleManageSerializer(many=True))
    def get(self, request, pk):
        return Response(ModuleManageSerializer(get_course(request, pk).modules.all(), many=True).data)

    @extend_schema(request=CurriculumInput, responses=ManageCourseDetailSerializer)
    def put(self, request, pk):
        course = get_course(request, pk)
        workflow.assert_editable(course, request.user)
        body = CurriculumInput(data=request.data)
        body.is_valid(raise_exception=True)
        if revisions.needs_review(course, request.user):
            revisions.propose_curriculum(course, body.validated_data["modules"], request.user, request=request)
        else:
            workflow.replace_curriculum(course, body.validated_data["modules"], request.user, request=request)
        return detail_response(request, course)


# --- Modules -------------------------------------------------------------------------------------------------------

class ManageModuleCreateView(APIView):
    permission_classes = MANAGERS

    @extend_schema(request=ModuleManageSerializer, responses={201: ModuleManageSerializer})
    def post(self, request, pk):
        course = get_course(request, pk)
        workflow.assert_editable(course, request.user)
        block_structure(course, request.user)
        serializer = ModuleManageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if course.modules.count() >= workflow.MAX_MODULES:
            raise serializers.ValidationError({"title": [f"At most {workflow.MAX_MODULES} modules."]})
        module = serializer.save(course=course, order=workflow.next_order(course.modules.all()))
        curriculum_changed(request, course, "module_created", module_id=module.pk)
        return Response(ModuleManageSerializer(module).data, status=status.HTTP_201_CREATED)


class ManageModuleReorderView(APIView):
    permission_classes = MANAGERS

    @extend_schema(request=ReorderInput, responses=ModuleManageSerializer(many=True))
    def post(self, request, pk):
        course = get_course(request, pk)
        workflow.assert_editable(course, request.user)
        block_structure(course, request.user)
        body = ReorderInput(data=request.data)
        body.is_valid(raise_exception=True)
        workflow.reorder(course.modules.all(), body.validated_data["ids"], "ids")
        curriculum_changed(request, course, "modules_reordered")
        return Response(ModuleManageSerializer(course.modules.order_by("order"), many=True).data)


class ManageModuleDetailView(APIView):
    permission_classes = MANAGERS

    def get_module(self, request, pk):
        module = get_object_or_404(workflow.managed_modules(request.user).select_related("course"), pk=pk)
        return module

    @extend_schema(request=ModuleManageSerializer, responses=ModuleManageSerializer)
    def patch(self, request, pk):
        module = self.get_module(request, pk)
        workflow.assert_editable(module.course, request.user)
        serializer = ModuleManageSerializer(module, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if revisions.needs_review(module.course, request.user):
            if "title" not in serializer.validated_data:
                return Response(ModuleManageSerializer(module).data)
            result = revisions.propose_module_title(module.course, module, serializer.validated_data["title"],
                                                    request.user, request=request)
            module.refresh_from_db()
            return review_answer(result, ModuleManageSerializer(module).data)
        serializer.save()
        curriculum_changed(request, module.course, "module_updated", module_id=module.pk)
        return Response(ModuleManageSerializer(module).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        module = self.get_module(request, pk)
        course = module.course
        workflow.assert_editable(course, request.user)
        block_structure(course, request.user)
        with transaction.atomic():
            module.delete()
            remaining = list(course.modules.order_by("order").values_list("pk", flat=True))
            if remaining:
                workflow.reorder(course.modules.all(), remaining, "ids")
        curriculum_changed(request, course, "module_deleted", module_id=pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Lessons ------------------------------------------------------------------------------------------------------------

class ManageLessonCreateView(APIView):
    permission_classes = MANAGERS

    @extend_schema(request=LessonManageSerializer, responses={201: LessonManageSerializer})
    def post(self, request, pk):
        module = get_object_or_404(workflow.managed_modules(request.user).select_related("course"), pk=pk)
        workflow.assert_editable(module.course, request.user)
        block_structure(module.course, request.user)
        serializer = LessonManageSerializer(data=request.data)
        serializer.fields["module"].queryset = Module.objects.filter(pk=module.pk)
        serializer.is_valid(raise_exception=True)
        if module.lessons.count() >= workflow.MAX_LESSONS_PER_MODULE:
            raise serializers.ValidationError({"title": [f"At most {workflow.MAX_LESSONS_PER_MODULE} lessons per module."]})
        serializer.validated_data.pop("module", None)
        lesson = serializer.save(module=module, order=workflow.next_order(module.lessons.all()), duration_seconds=0)
        curriculum_changed(request, module.course, "lesson_created", lesson_id=lesson.pk)
        return Response(LessonManageSerializer(lesson).data, status=status.HTTP_201_CREATED)


class ManageLessonReorderView(APIView):
    permission_classes = MANAGERS

    @extend_schema(request=ReorderInput, responses=LessonManageSerializer(many=True))
    def post(self, request, pk):
        module = get_object_or_404(workflow.managed_modules(request.user).select_related("course"), pk=pk)
        workflow.assert_editable(module.course, request.user)
        block_structure(module.course, request.user)
        body = ReorderInput(data=request.data)
        body.is_valid(raise_exception=True)
        workflow.reorder(module.lessons.all(), body.validated_data["ids"], "ids")
        curriculum_changed(request, module.course, "lessons_reordered", module_id=module.pk)
        return Response(LessonManageSerializer(module.lessons.order_by("order"), many=True).data)


class ManageLessonDetailView(APIView):
    permission_classes = MANAGERS

    def get_lesson(self, request, pk):
        return get_object_or_404(workflow.managed_lessons(request.user).select_related("module__course"), pk=pk)

    @extend_schema(responses=LessonManageSerializer)
    def get(self, request, pk):
        return Response(LessonManageSerializer(self.get_lesson(request, pk)).data)

    @extend_schema(request=LessonManageSerializer, responses=LessonManageSerializer)
    def patch(self, request, pk):
        lesson = self.get_lesson(request, pk)
        course = lesson.module.course
        workflow.assert_editable(course, request.user)
        serializer = LessonManageSerializer(lesson, data=request.data, partial=True)
        # A lesson may only move between modules of ITS OWN course.
        serializer.fields["module"].queryset = Module.objects.filter(course=course)
        serializer.is_valid(raise_exception=True)
        if revisions.needs_review(course, request.user):
            data = dict(serializer.validated_data)
            target = data.pop("module", lesson.module)
            if target.pk != lesson.module_id:
                block_structure(course, request.user)
            result = revisions.propose_lesson(course, lesson, data, request.user, request=request)
            lesson.refresh_from_db()
            return review_answer(result, LessonManageSerializer(lesson).data)
        with transaction.atomic():
            target = serializer.validated_data.pop("module", lesson.module)
            if target.pk != lesson.module_id:
                lesson.module, lesson.order = target, workflow.next_order(target.lessons.all())
            if "duration_label" in serializer.validated_data:
                lesson.duration_seconds = 0  # re-derived from the new label
            serializer.save()
        curriculum_changed(request, course, "lesson_updated", lesson_id=lesson.pk)
        return Response(LessonManageSerializer(lesson).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        lesson = self.get_lesson(request, pk)
        module, course = lesson.module, lesson.module.course
        workflow.assert_editable(course, request.user)
        block_structure(course, request.user)
        with transaction.atomic():
            lesson.delete()
            remaining = list(module.lessons.order_by("order").values_list("pk", flat=True))
            if remaining:
                workflow.reorder(module.lessons.all(), remaining, "ids")
        curriculum_changed(request, course, "lesson_deleted", lesson_id=pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Learning materials (private files or links) -----------------------------------------------------------------------

class ManageResourceCreateView(APIView):
    """POST multipart {file, title?} for a private file, or JSON {title, url} for an https link."""

    permission_classes = MANAGERS
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(request=ResourceLinkInput, responses={201: ResourceSerializer})
    def post(self, request, pk):
        lesson = get_object_or_404(workflow.managed_lessons(request.user).select_related("module__course"), pk=pk)
        course = lesson.module.course
        workflow.assert_editable(course, request.user)
        if revisions.needs_review(course, request.user):  # Phase 14 (U44): staged in the course's open changes
            upload = request.FILES.get("file")
            if upload is not None:
                content, meta = process_resource(upload)
                entry = revisions.propose_material_add(
                    course, lesson, request.user, title=(request.data.get("title") or meta["original_name"]).strip()[:150],
                    kind=meta["kind"], content=content, meta=meta, limit=RESOURCES_PER_LESSON, request=request)
            else:
                body = ResourceLinkInput(data=request.data)
                body.is_valid(raise_exception=True)
                entry = revisions.propose_material_add(course, lesson, request.user, kind=LessonResource.Kind.LINK,
                                                       limit=RESOURCES_PER_LESSON, request=request, **body.validated_data)
            return Response({"detail": MATERIAL_PROPOSED, "review": True, "key": entry["key"]}, status=status.HTTP_202_ACCEPTED)
        if lesson.resources.count() >= RESOURCES_PER_LESSON:
            raise serializers.ValidationError({"file": [f"At most {RESOURCES_PER_LESSON} materials per lesson."]})
        order = workflow.next_order(lesson.resources.all())
        upload = request.FILES.get("file")
        if upload is not None:
            content, meta = process_resource(upload)
            title = (request.data.get("title") or meta["original_name"]).strip()[:150]
            if lesson.resources.filter(title=title).exists():
                raise serializers.ValidationError({"title": ["This lesson already has a material with this title."]})
            resource = LessonResource(lesson=lesson, title=title, order=order, kind=meta["kind"],
                                      original_name=meta["original_name"], size_bytes=meta["size_bytes"])
            with transaction.atomic():
                resource.file.save(content.name, content, save=True)
        else:
            body = ResourceLinkInput(data=request.data)
            body.is_valid(raise_exception=True)
            if lesson.resources.filter(title=body.validated_data["title"]).exists():
                raise serializers.ValidationError({"title": ["This lesson already has a material with this title."]})
            resource = LessonResource.objects.create(lesson=lesson, kind=LessonResource.Kind.LINK, order=order,
                                                     **body.validated_data)
        curriculum_changed(request, course, "resource_added", lesson_id=lesson.pk, resource_id=resource.pk, kind=resource.kind)
        return Response(ResourceSerializer(resource).data, status=status.HTTP_201_CREATED)


class ManageResourceDetailView(APIView):
    permission_classes = MANAGERS

    def get_resource(self, request, pk):
        return get_object_or_404(workflow.managed_resources(request.user).select_related("lesson__module__course"), pk=pk)

    @extend_schema(request=ResourceSerializer, responses=ResourceSerializer)
    def patch(self, request, pk):
        resource = self.get_resource(request, pk)
        course = resource.lesson.module.course
        workflow.assert_editable(course, request.user)
        allowed = {k: v for k, v in request.data.items() if k in ("title", "order")}
        if "url" in request.data:
            block_structure(course, request.user, MATERIALS_LOCKED)
        if "url" in request.data and resource.kind == LessonResource.Kind.LINK:
            allowed["url"] = request.data["url"]
        serializer = ResourceSerializer(resource, data=allowed, partial=True)
        serializer.is_valid(raise_exception=True)
        if "url" in serializer.validated_data:
            ResourceLinkInput(data={"title": resource.title, "url": serializer.validated_data["url"]}).is_valid(raise_exception=True)
        serializer.save()
        curriculum_changed(request, course, "resource_updated", resource_id=resource.pk)
        return Response(ResourceSerializer(resource).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        resource = self.get_resource(request, pk)
        course = resource.lesson.module.course
        workflow.assert_editable(course, request.user)
        if revisions.needs_review(course, request.user):  # Phase 14 (U44): removal waits for approval
            revisions.propose_material_remove(course, resource, request.user, request=request)
            return Response({"detail": MATERIAL_PROPOSED, "review": True}, status=status.HTTP_202_ACCEPTED)
        resource.delete()  # the stored file is removed after commit (signals)
        curriculum_changed(request, course, "resource_deleted", resource_id=pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PendingMaterialView(APIView):
    """DELETE: take back one proposed material change of a published course (Phase 14, U44).
    ?key=<hex> for a staged addition, ?resource=<id> for a proposed removal."""

    permission_classes = MANAGERS

    @extend_schema(operation_id="manage_courses_pending_material_withdraw", responses={204: None})
    def delete(self, request, pk):
        course = get_course(request, pk)
        key, resource = request.query_params.get("key", ""), request.query_params.get("resource", "")
        if re.fullmatch(r"[0-9a-f]{32}", key):
            revisions.withdraw_material_change(course, request.user, key=key, request=request)
        elif resource.isdigit():
            revisions.withdraw_material_change(course, request.user, resource_id=int(resource), request=request)
        else:
            raise serializers.ValidationError({"key": ["Give the key of a proposed material or a resource id."]})
        return Response(status=status.HTTP_204_NO_CONTENT)


class RevisionThumbnailView(APIView):
    """GET the proposed (not yet approved) thumbnail of a published course: its owner and administrators only.
    It is kept in private storage, so it is never public before approval."""

    permission_classes = MANAGERS

    @extend_schema(responses={200: None})
    def get(self, request, pk):
        course = get_course(request, pk)
        rev = CourseRevision.objects.filter(course=course, status__in=CourseRevision.OPEN).first()
        name = ((rev.changes.get("thumbnail") or {}).get("file") if rev else None)
        storage = private_storage()
        if not name or not storage.exists(name):
            return Response({"detail": "Not found.", "errors": {}}, status=404)
        response = FileResponse(storage.open(name, "rb"), content_type="image/png" if name.endswith(".png") else "image/jpeg")
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response
