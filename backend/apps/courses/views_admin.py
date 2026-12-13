"""Course administration API (Phase 11), mounted at /api/v1/admin/. Active LMS administrators only.

  GET    courses/queue/                     submitted courses + submitted changes to published courses (U43)
  GET    courses/queue/summary/             {count} for the sidebar badge
  GET    courses/<id>/review/               what the reviewer looks at (outline, or the field/lesson diff)
  POST   revisions/<id>/approve/            {force}  apply the changes (409 + conflicts when live changed meanwhile)
  POST   revisions/<id>/reject/             {reason, message}
  GET    categories/                        all categories with course counts (every status)
  POST   categories/                        {name, nameSo, icon}
  PATCH  categories/<slug>/                 {name, nameSo, icon}
  DELETE categories/<slug>/                 409 while courses use it (PROTECT)

New courses are approved/rejected with the Phase 6 actions (POST manage/courses/<id>/approve|reject/);
featuring and archiving also use those actions (feature / unfeature / archive).
"""
from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from drf_spectacular.utils import extend_schema
from drf_spectacular.types import OpenApiTypes
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.permissions import IsPlatformAdmin

from . import revisions
from .models import Category, Course, CourseRevision
from .serializers_manage import ICON_RE, RejectInput

A = AuditLog.Action
ADMIN_ONLY = [IsAuthenticated, IsPlatformAdmin]


def _person(user):
    return {"id": user.pk, "name": user.full_name, "color": user.avatar_color} if user else None


def _category(c):
    return {"id": c.slug, "name": c.name, "icon": c.icon, "color": c.color}


def queue_items():
    pending = (Course.objects.filter(status=Course.Status.PENDING)
               .select_related("category", "instructor").order_by("submitted_at", "id"))
    items = [{"kind": "course", "course_id": c.pk, "revision_id": None, "title": c.title, "instructor": _person(c.instructor),
              "category": _category(c.category), "lessons": c.lessons_count, "submitted_at": c.submitted_at,
              "changes": [], "thumbnail_url": c.thumbnail.url if c.thumbnail else None, "color": c.color, "icon": c.icon}
             for c in pending]
    for rev in revisions.pending_revisions().order_by("submitted_at", "id"):
        c = rev.course
        items.append({"kind": "revision", "course_id": c.pk, "revision_id": rev.pk, "title": c.title,
                      "instructor": _person(c.instructor), "category": _category(c.category), "lessons": c.lessons_count,
                      "submitted_at": rev.submitted_at, "changes": revisions.changed_labels(rev),
                      "thumbnail_url": c.thumbnail.url if c.thumbnail else None, "color": c.color, "icon": c.icon})
    items.sort(key=lambda i: (i["submitted_at"] is None, i["submitted_at"]))
    return items


class QueueView(APIView):
    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_course_queue", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(queue_items())


class QueueSummaryView(APIView):
    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_course_queue_summary", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        count = Course.objects.filter(status=Course.Status.PENDING).count() + revisions.pending_revisions().count()
        return Response({"count": count})


class ReviewView(APIView):
    """The outline of a submitted course, or the differences proposed for a published course."""

    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_course_review", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        course = get_object_or_404(Course.objects.select_related("category", "instructor"), pk=pk)
        outline = {
            "course_id": course.pk, "title": course.title, "subtitle": course.subtitle, "description": course.description,
            "status": course.status, "category": _category(course.category), "level": course.level,
            "language": course.language, "price": float(course.price), "instructor": _person(course.instructor),
            "objectives": course.objectives, "requirements": course.requirements,
            "thumbnail_url": course.thumbnail.url if course.thumbnail else None, "color": course.color, "icon": course.icon,
            "curriculum": [{"title": m["title"], "lessons": [{"title": les["title"], "type": les["type"],
                                                             "duration": les["duration_label"], "is_preview": les["is_preview"]}
                                                            for les in m["lessons"]]}
                           for m in revisions.live_curriculum(course)],
        }
        rev = CourseRevision.objects.filter(course=course, status=CourseRevision.Status.PENDING).first()
        if rev is None:
            return Response({"kind": "course", **outline})
        return Response({"kind": "revision", "revision_id": rev.pk, "submitted_at": rev.submitted_at, **outline,
                         **revisions.review_diff(course, rev), "conflicts": revisions.conflicts(course, rev)})


class ApproveInput(serializers.Serializer):
    force = serializers.BooleanField(default=False, help_text="Approve even if the live course changed meanwhile")


class RevisionDecisionView(APIView):
    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_revision_decision", request=RejectInput, responses=OpenApiTypes.OBJECT)
    def post(self, request, pk, decision):
        if decision == "approve":
            body = ApproveInput(data=request.data)
            body.is_valid(raise_exception=True)
            try:
                rev = revisions.approve(pk, request.user, force=body.validated_data["force"], request=request)
            except revisions.ConflictWithDetails as exc:
                return Response({"detail": str(exc.detail), "errors": {}, "conflicts": exc.conflicts},
                                status=status.HTTP_409_CONFLICT)
        elif decision == "reject":
            body = RejectInput(data=request.data)
            body.is_valid(raise_exception=True)
            rev = revisions.reject(pk, request.user, body.validated_data["reason"], body.validated_data["message"],
                                   request=request)
        else:
            return Response({"detail": "Not found.", "errors": {}}, status=404)
        return Response({"revision_id": rev.pk, "status": rev.status, "course_id": rev.course_id})


# --- Categories ----------------------------------------------------------------------------------------------------------

class CategoryInput(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=80, trim_whitespace=True)
    name_so = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    icon = serializers.CharField(max_length=50)

    def validate_icon(self, value):
        if not ICON_RE.match(value):
            raise serializers.ValidationError("Use a Bootstrap Icons class, e.g. bi-code-slash.")
        return value

    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            unknown = sorted(set(data.keys()) - set(self.fields))
            if unknown:
                raise serializers.ValidationError({name: ["Unknown field."] for name in unknown})
        return super().to_internal_value(data)


def category_row(c):
    return {"id": c.slug, "name": c.name, "name_so": c.name_so, "icon": c.icon, "color": c.color,
            "courses": getattr(c, "course_total", 0), "published": getattr(c, "course_published", 0)}


def categories_qs():
    from django.db.models import Q

    return Category.objects.annotate(course_total=Count("courses", distinct=True),
                                     course_published=Count("courses", filter=Q(courses__status="published"), distinct=True))


DUPLICATE_NAME = "A category with this name already exists."


class CategoryListView(APIView):
    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_categories_list", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response([category_row(c) for c in categories_qs()])

    @extend_schema(operation_id="admin_categories_create", request=CategoryInput, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        body = CategoryInput(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        if Category.objects.filter(name__iexact=data["name"]).exists():
            raise serializers.ValidationError({"name": [DUPLICATE_NAME]})
        base = slugify(data["name"])[:36] or "category"
        slug, n = base, 2
        while Category.objects.filter(slug=slug).exists():
            slug, n = f"{base}-{n}", n + 1
        last = Category.objects.order_by("-order").values_list("order", flat=True).first() or 0
        try:
            with transaction.atomic():
                category = Category.objects.create(slug=slug, name=data["name"], name_so=data["name_so"],
                                                   icon=data["icon"], order=last + 1)
        except IntegrityError:
            raise serializers.ValidationError({"name": [DUPLICATE_NAME]})
        audit(A.CATEGORY_CREATED, request=request, target=category, metadata={"slug": slug})
        return Response(category_row(categories_qs().get(pk=category.pk)), status=status.HTTP_201_CREATED)


class CategoryDetailView(APIView):
    permission_classes = ADMIN_ONLY

    @extend_schema(operation_id="admin_category_update", request=CategoryInput, responses=OpenApiTypes.OBJECT)
    def patch(self, request, slug):
        category = get_object_or_404(Category, slug=slug)
        body = CategoryInput(data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        if "name" in data and Category.objects.filter(name__iexact=data["name"]).exclude(pk=category.pk).exists():
            raise serializers.ValidationError({"name": [DUPLICATE_NAME]})
        changes = {k: [getattr(category, k), v] for k, v in data.items() if getattr(category, k) != v}
        for key, value in data.items():
            setattr(category, key, value)  # the slug (public id in links) never changes
        try:
            with transaction.atomic():
                category.save()
        except IntegrityError:
            raise serializers.ValidationError({"name": [DUPLICATE_NAME]})
        if changes:
            audit(A.CATEGORY_UPDATED, request=request, target=category, metadata={"changes": changes})
        return Response(category_row(categories_qs().get(pk=category.pk)))

    @extend_schema(operation_id="admin_category_delete", responses={204: None})
    def delete(self, request, slug):
        category = get_object_or_404(categories_qs(), slug=slug)
        if category.course_total:
            return Response({"detail": f"“{category.name}” still has {category.course_total} course(s). "
                                       "Move them to another category first.", "errors": {}}, status=409)
        snapshot = {"target_type": "courses.category", "target_id": str(category.pk), "target_repr": category.name}
        try:
            category.delete()
        except ProtectedError:  # a course was added meanwhile
            return Response({"detail": "Courses still use this category.", "errors": {}}, status=409)
        audit(A.CATEGORY_DELETED, request=request, metadata={"slug": slug}, **snapshot)
        return Response(status=status.HTTP_204_NO_CONTENT)
