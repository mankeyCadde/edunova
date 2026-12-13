"""Course management rules (Phase 6) — who may manage what, the status workflow, curriculum edits.

Status workflow (BACKEND_PROGRESS.md §4.4):

    draft --submit--> pending --approve (admin)--> published --unpublish--> draft
      ^                  |  \\--reject (admin)--> rejected --submit--> pending
      |                  +--withdraw--> draft
    archived <--archive-- any non-archived status;  archived --restore--> draft

* submit publishes immediately when PlatformSettings.course_approval_required is off.
* Instructors cannot edit a course while it is pending review (withdraw first); admins can.
* Archived courses are read-only for everyone until restored.
* Only drafts and rejected courses can be deleted (others: unpublish or archive).
* Ownership is enforced by managed_courses(): every lookup of a course, module, lesson or material
  goes through it, so another instructor's objects are simply "not found" (404), including ids
  smuggled inside a request body.
"""
from django.db import transaction
from django.db.models import F
from django.dispatch import Signal
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.permissions import is_platform_admin
from apps.core.services import get_platform_settings

from .models import Course, CourseReviewDecision, CourseRevision, Lesson, LessonResource, Module
from .services import recompute_course_stats, unique_course_slug

A = AuditLog.Action
S = Course.Status

# Cross-app events (Phase 10 notifications subscribe to these; courses never imports later apps).
course_submitted = Signal()     # sender=Course, course, by, revision (U43: changes to a published course) or absent
course_approved = Signal()      # sender=Course, course, by, decision (None when approval is switched off)
course_rejected = Signal()      # sender=Course, course, by, decision
course_unpublished = Signal()   # sender=Course, course, by
course_archived = Signal()      # sender=Course, course, by, previous_status (Phase 11: enrolled students are told)
# Sent synchronously inside duplicate()'s transaction so later apps copy their own content (Phase 8: quizzes).
course_duplicated = Signal()    # sender=Course, source, clone, by

MAX_MODULES = 50
MAX_LESSONS_PER_MODULE = 100
MAX_LESSONS = 500


class Conflict(APIException):
    """The action is not allowed in the course's current state (HTTP 409)."""

    status_code = 409
    default_detail = "This action is not possible in the course's current state."
    default_code = "conflict"


# --- Who may manage what -----------------------------------------------------------------------------------

def is_active_instructor(user):
    return bool(getattr(user, "is_authenticated", False) and getattr(user, "role", None) == "instructor"
                and getattr(user, "status", None) == "active")


def can_use_course_management(user):
    return is_active_instructor(user) or is_platform_admin(user)


def managed_courses(user):
    """Courses this user may manage: all for active LMS admins, their own for active instructors, none otherwise."""
    if is_platform_admin(user):
        return Course.objects.all()
    if is_active_instructor(user):
        return Course.objects.filter(instructor=user)
    return Course.objects.none()


def managed_modules(user):
    return Module.objects.filter(course__in=managed_courses(user))


def managed_lessons(user):
    return Lesson.objects.filter(module__course__in=managed_courses(user))


def managed_resources(user):
    return LessonResource.objects.filter(lesson__module__course__in=managed_courses(user))


def assert_editable(course, user):
    if course.status == S.ARCHIVED:
        raise Conflict("This course is archived. Restore it to draft before editing.")
    if course.status == S.PENDING and not is_platform_admin(user):
        raise Conflict("This course is waiting for review. Withdraw it from review before editing.")
    if course.status == S.PUBLISHED and not is_platform_admin(user) and \
            course.revisions.filter(status=CourseRevision.Status.PENDING).exists():
        raise Conflict("Your changes are waiting for review. Withdraw them from review before editing.")


def touch(course):
    """Record that the content changed (the public "Updated <month year>")."""
    Course.objects.filter(pk=course.pk).update(content_updated_on=timezone.localdate())


# --- Status transitions ------------------------------------------------------------------------------------------

def submission_problems(course) -> list[str]:
    """The course builder's review checklist (quiz/assignment checks arrive in Phases 8/9)."""
    problems = []
    if len(course.title.strip()) < 10 or len(course.subtitle.strip()) < 30 or not course.category_id or not course.level:
        problems.append("Complete the course information (title, short description, category and level).")
    if not [o for o in course.objectives if str(o).strip()]:
        problems.append("Add at least one learning objective.")
    modules = list(course.modules.prefetch_related("lessons"))
    if not modules:
        problems.append("Add at least one module.")
    for i, module in enumerate(modules, 1):
        if not module.title.strip() or not module.lessons.all():
            problems.append(f"Module {i} needs a title and at least one lesson.")
    return problems


def _require(course, allowed, action):
    if course.status not in allowed:
        raise Conflict(f"A course that is {course.get_status_display().lower()} cannot be {action}.")


@transaction.atomic
def submit(course, user, request=None):
    _require(course, {S.DRAFT, S.REJECTED}, "submitted for review")
    problems = submission_problems(course)
    if problems:
        raise ValidationError({"non_field_errors": ["This course is not ready for review."], "checklist": problems})
    course.submitted_at = timezone.now()
    if get_platform_settings().course_approval_required:
        course.status = S.PENDING
        course.save(update_fields=["status", "submitted_at", "updated_at"])
        audit(A.COURSE_SUBMITTED, request=request, actor=user, target=course)
        transaction.on_commit(lambda: course_submitted.send(sender=Course, course=course, by=user))
    else:  # PlatformSettings: "Courses need admin approval" switched off
        _publish(course)
        audit(A.COURSE_APPROVED, request=request, actor=user, target=course, metadata={"approval_required": False})
        transaction.on_commit(lambda: course_approved.send(sender=Course, course=course, by=user))
    return course


def _publish(course):
    course.status = S.PUBLISHED
    course.published_at = course.published_at or timezone.now()
    course.content_updated_on = timezone.localdate()
    course.save(update_fields=["status", "published_at", "submitted_at", "content_updated_on", "updated_at"])


@transaction.atomic
def withdraw(course, user, request=None):
    _require(course, {S.PENDING}, "withdrawn")
    course.status = S.DRAFT
    course.save(update_fields=["status", "updated_at"])
    audit(A.COURSE_WITHDRAWN, request=request, actor=user, target=course)
    return course


@transaction.atomic
def approve(course, admin, request=None):
    _require(course, {S.PENDING}, "approved")
    _publish(course)
    decision = CourseReviewDecision.objects.create(course=course, reviewer=admin,
                                                   decision=CourseReviewDecision.Decision.APPROVED)
    audit(A.COURSE_APPROVED, request=request, actor=admin, target=course)
    transaction.on_commit(lambda: course_approved.send(sender=Course, course=course, by=admin, decision=decision))
    return course


@transaction.atomic
def reject(course, admin, reason, message, request=None):
    _require(course, {S.PENDING}, "rejected")
    course.status = S.REJECTED
    course.save(update_fields=["status", "updated_at"])
    decision = CourseReviewDecision.objects.create(course=course, reviewer=admin, reason=reason, message=message,
                                                   decision=CourseReviewDecision.Decision.REJECTED)
    audit(A.COURSE_REJECTED, request=request, actor=admin, target=course, metadata={"reason": reason})
    transaction.on_commit(lambda: course_rejected.send(sender=Course, course=course, by=admin, decision=decision))
    return course


@transaction.atomic
def unpublish(course, user, request=None):
    _require(course, {S.PUBLISHED}, "unpublished")
    from . import revisions

    revisions.on_unpublish(course, user, request=request)  # open changes become the draft's content (U43)
    course.status, course.is_featured = S.DRAFT, False
    course.save(update_fields=["status", "is_featured", "updated_at"])
    audit(A.COURSE_UNPUBLISHED, request=request, actor=user, target=course)
    transaction.on_commit(lambda: course_unpublished.send(sender=Course, course=course, by=user))
    return course


@transaction.atomic
def archive(course, user, request=None):
    _require(course, {S.DRAFT, S.PENDING, S.PUBLISHED, S.REJECTED}, "archived")
    previous = course.status
    from . import revisions

    revisions.on_archive(course, user, request=request)
    course.status, course.is_featured = S.ARCHIVED, False
    course.save(update_fields=["status", "is_featured", "updated_at"])
    audit(A.COURSE_ARCHIVED, request=request, actor=user, target=course, metadata={"previous_status": previous})
    transaction.on_commit(lambda: course_archived.send(sender=Course, course=course, by=user, previous_status=previous))
    return course


@transaction.atomic
def set_featured(course, admin, featured, request=None):
    """Home page "featured" flag: published courses only (also a DB constraint). Administrators only."""
    course = Course.objects.select_for_update().get(pk=course.pk)
    if featured and course.status != S.PUBLISHED:
        raise Conflict("Only published courses can be featured.")
    if course.is_featured != featured:
        course.is_featured = featured
        course.save(update_fields=["is_featured", "updated_at"])
        audit(A.COURSE_FEATURED, request=request, actor=admin, target=course, metadata={"featured": featured})
    return course


@transaction.atomic
def restore(course, user, request=None):
    _require(course, {S.ARCHIVED}, "restored")
    course.status = S.DRAFT
    course.save(update_fields=["status", "updated_at"])
    audit(A.COURSE_RESTORED, request=request, actor=user, target=course)
    return course


@transaction.atomic
def delete(course, user, request=None):
    """Only drafts and rejected courses (never live or in review). Files are removed by signals."""
    _require(course, {S.DRAFT, S.REJECTED}, "deleted (unpublish or archive it instead)")
    if course.students_count or course.enrollments.exists():  # real rows since Phase 7 (FK is PROTECT too)
        raise Conflict("Students are enrolled in this course. Archive it instead.")
    snapshot = {"target_type": "courses.course", "target_id": str(course.pk), "target_repr": course.title[:200]}
    course.delete()
    audit(A.COURSE_DELETED, request=request, actor=user, **snapshot)


@transaction.atomic
def duplicate(course, user, request=None):
    """Deep copy (modules, lessons, materials with their files) as a new draft of the same instructor."""
    copy_title = f"{course.title} (Copy)"[:120]
    clone = Course.objects.create(
        instructor=course.instructor, category=course.category, title=copy_title, slug=unique_course_slug(copy_title),
        subtitle=course.subtitle, description=course.description, level=course.level, language=course.language,
        price=course.price, color=course.color, icon=course.icon, objectives=list(course.objectives),
        requirements=list(course.requirements), status=S.DRAFT, content_updated_on=timezone.localdate(),
    )
    if course.thumbnail:
        with course.thumbnail.open("rb") as fh:
            clone.thumbnail.save(f"copy{course.thumbnail.name[-4:]}", _content(fh.read()), save=True)
    for module in course.modules.prefetch_related("lessons__resources"):
        new_module = Module.objects.create(course=clone, title=module.title, order=module.order)
        for lesson in module.lessons.all():
            new_lesson = Lesson.objects.create(
                module=new_module, title=lesson.title, type=lesson.type, duration_label=lesson.duration_label,
                duration_seconds=lesson.duration_seconds, video_url=lesson.video_url, body=lesson.body,
                key_takeaways=list(lesson.key_takeaways), is_preview=lesson.is_preview, order=lesson.order)
            for res in lesson.resources.all():
                copy = LessonResource(lesson=new_lesson, title=res.title, kind=res.kind, url=res.url,
                                      original_name=res.original_name, size_bytes=res.size_bytes, order=res.order)
                if res.file:
                    with res.file.open("rb") as fh:
                        copy.file.save(f"copy{res.file.name[res.file.name.rfind('.'):]}", _content(fh.read()), save=False)
                copy.save()
    recompute_course_stats(clone)
    course_duplicated.send(sender=Course, source=course, clone=clone, by=user)
    audit(A.COURSE_DUPLICATED, request=request, actor=user, target=clone, metadata={"source_course_id": course.pk})
    return clone


def _content(data):
    from django.core.files.base import ContentFile

    return ContentFile(data)


# --- Curriculum ---------------------------------------------------------------------------------------------------------

def check_curriculum(course, modules_data):
    """Limits, and every id must belong to THIS course, once (another course's lesson -> 404). Used for live
    saves and for proposed changes to a published course alike. Returns (own modules, own lessons, ids used)."""
    if len(modules_data) > MAX_MODULES:
        raise ValidationError({"modules": [f"At most {MAX_MODULES} modules."]})
    if sum(len(m.get("lessons", [])) for m in modules_data) > MAX_LESSONS:
        raise ValidationError({"modules": [f"At most {MAX_LESSONS} lessons per course."]})
    own_modules = {m.pk: m for m in course.modules.select_for_update()}
    own_lessons = {lesson.pk: lesson for lesson in Lesson.objects.filter(module__course=course)}
    seen_modules, seen_lessons = set(), set()
    for m in modules_data:
        if m.get("id") is not None:
            if m["id"] not in own_modules or m["id"] in seen_modules:
                raise NotFoundInCourse("module", m["id"])
            seen_modules.add(m["id"])
        if len(m.get("lessons", [])) > MAX_LESSONS_PER_MODULE:
            raise ValidationError({"modules": [f"At most {MAX_LESSONS_PER_MODULE} lessons per module."]})
        for les in m.get("lessons", []):
            if les.get("id") is not None:
                if les["id"] not in own_lessons or les["id"] in seen_lessons:
                    raise NotFoundInCourse("lesson", les["id"])
                seen_lessons.add(les["id"])
    return own_modules, own_lessons, seen_modules, seen_lessons


@transaction.atomic
def replace_curriculum(course, modules_data, user, request=None):
    """Make the course's modules/lessons exactly `modules_data` (order = list order).

    Items with an id update that module/lesson; items without an id are created; anything not
    listed is deleted. Every id must belong to THIS course (another course's lesson -> 404), and
    the whole change is atomic: on any error nothing changes.
    """
    own_modules, own_lessons, seen_modules, seen_lessons = check_curriculum(course, modules_data)
    total = sum(len(m.get("lessons", [])) for m in modules_data)

    # Delete what is no longer listed (resources and their files go with the lessons).
    Lesson.objects.filter(module__course=course).exclude(pk__in=seen_lessons).delete()
    Module.objects.filter(course=course).exclude(pk__in=seen_modules).delete()
    # Free the (module, order) / (course, order) unique slots before assigning the new order.
    Module.objects.filter(course=course).update(order=F("order") + 1000)
    Lesson.objects.filter(module__course=course).update(order=F("order") + 1000)

    for m_index, m in enumerate(modules_data, 1):
        if m.get("id") is not None:
            module = own_modules[m["id"]]
            module.title, module.order = m["title"], m_index
            module.save(update_fields=["title", "order", "updated_at"])
        else:
            module = Module.objects.create(course=course, title=m["title"], order=m_index)
        for l_index, les in enumerate(m.get("lessons", []), 1):
            fields = {k: les[k] for k in ("title", "type", "duration_label", "is_preview", "video_url", "body", "key_takeaways")
                      if k in les}
            fields["duration_seconds"] = 0  # re-derived from the label by the pre_save signal
            if les.get("id") is not None:
                lesson = own_lessons[les["id"]]
                for key, value in fields.items():
                    setattr(lesson, key, value)
                lesson.module, lesson.order = module, l_index
                lesson.save()
            else:
                Lesson.objects.create(module=module, order=l_index, **fields)
    recompute_course_stats(course)
    touch(course)
    audit(A.CURRICULUM_CHANGED, request=request, actor=user, target=course,
          metadata={"op": "replace", "modules": len(modules_data), "lessons": total})


class NotFoundInCourse(APIException):
    """An id in the request does not belong to this course (treated exactly like "not found")."""

    status_code = 404
    default_code = "not_found"

    def __init__(self, kind, pk):
        super().__init__(f"{kind.capitalize()} {pk} was not found in this course.")


def next_order(queryset):
    last = queryset.order_by("-order").values_list("order", flat=True).first()
    return (last or 0) + 1


@transaction.atomic
def reorder(queryset, ids, field_name):
    """Set the order of every object in `queryset` to the position of its id in `ids` (must list all)."""
    current = set(queryset.values_list("pk", flat=True))
    if len(ids) != len(set(ids)) or set(ids) != current:
        raise ValidationError({field_name: ["Send every id exactly once, in the new order."]})
    queryset.update(order=F("order") + 1000)
    for position, pk in enumerate(ids, 1):
        queryset.filter(pk=pk).update(order=position)
