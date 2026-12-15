"""Changes to published courses (U43, Phase 11). BACKEND_PROGRESS.md §6 Phase 11.

When an instructor edits a PUBLISHED course (and "Courses need admin approval" is on):

* minor corrections go live at once and are audited with before/after values (an admin can revert them);
* significant changes are stored in the course's open CourseRevision; the live rows are not touched, so
  students and visitors keep the last approved version until an administrator approves.

Significant: title, short description, category, level, language, thumbnail; adding, removing,
reordering or moving modules/lessons; a lesson's type, video link or free-preview flag; and any text edit
that rewrites more than ~20 % of a field (difflib similarity < 0.8). Minor: smaller text corrections to
the long description, objectives, requirements, module/lesson titles, lesson text and takeaways; duration
labels; card colour and icon. Adding/removing materials is not possible on a published course yet (no
materials editor until Phase 14, U44); material renames go live as corrections.

Administrators edit live (they are the reviewers). Approval applies a revision in one transaction through
workflow.replace_curriculum, so existing lesson ids are kept: progress, notes and bookmarks survive.
"""
import difflib
import hashlib
import json
import uuid

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.permissions import is_platform_admin
from apps.core.services import get_platform_settings
from apps.core.storage import private_storage

from .models import Category, Course, CourseReviewDecision, CourseRevision, Lesson, LessonResource, Module

A = AuditLog.Action
R = CourseRevision.Status
SIMILARITY = 0.8

ALWAYS_SIGNIFICANT = ("title", "subtitle", "category", "level", "language")  # no price: all courses are free (U137)
TEXT_FIELDS = ("description", "objectives", "requirements")
ALWAYS_MINOR = ("color", "icon")
COURSE_FIELDS = ALWAYS_SIGNIFICANT + TEXT_FIELDS + ALWAYS_MINOR
LABELS = {"title": "Title", "subtitle": "Short description", "category": "Category", "level": "Level",
          "language": "Language", "description": "Description", "objectives": "Learning objectives",
          "requirements": "Requirements", "color": "Colour", "icon": "Icon", "thumbnail": "Thumbnail"}
LESSON_FIELDS = ("title", "type", "duration_label", "is_preview", "video_url", "body", "key_takeaways")
LESSON_SIGNIFICANT = ("type", "video_url", "is_preview")
LESSON_TEXT = ("title", "body", "key_takeaways")


class Conflict(APIException):
    status_code = 409
    default_detail = "This action is not possible in the course's current state."
    default_code = "conflict"


# --- Classification ----------------------------------------------------------------------------------------------------

def _text(value):
    if isinstance(value, (list, tuple)):
        return "\n".join(str(v) for v in value)
    return "" if value is None else str(value)


def similar(old, new):
    """True when `new` keeps at least 80 % of `old` (a correction, not a rewrite)."""
    a, b = _text(old), _text(new)
    if a == b:
        return True
    if not a or not b:
        return False
    if len(a) + len(b) > 20000:  # very long lesson texts: compare line by line (fast, same idea)
        matcher = difflib.SequenceMatcher(None, a.splitlines(), b.splitlines(), autojunk=False)
    else:
        matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return matcher.quick_ratio() >= SIMILARITY and matcher.ratio() >= SIMILARITY


def classify(field, old, new):
    """"same", "minor" or "significant" for one course field."""
    if old == new:
        return "same"
    if field in ALWAYS_MINOR:
        return "minor"
    if field in TEXT_FIELDS:
        return "minor" if similar(old, new) else "significant"
    return "significant"


def to_json(field, value):
    """A course field value as stored in a revision (JSON)."""
    if field == "category":
        return value.slug if isinstance(value, Category) else value
    if isinstance(value, tuple):
        return list(value)
    return value


def live_value(course, field):
    if field == "category":
        return course.category.slug
    return to_json(field, getattr(course, field))


def live_curriculum(course):
    """The live modules/lessons in the proposal format (ids kept)."""
    modules = []
    for module in course.modules.order_by("order").prefetch_related("lessons"):
        modules.append({"id": module.pk, "title": module.title, "lessons": [
            {"id": lesson.pk, **{f: to_json(f, getattr(lesson, f)) for f in LESSON_FIELDS}}
            for lesson in module.lessons.order_by("order")]})
    return modules


def curriculum_hash(modules):
    return hashlib.sha256(json.dumps(modules, sort_keys=True, default=str).encode()).hexdigest()


def classify_curriculum(live, proposal):
    """Returns (significant: bool, minor_updates: [(kind, id, {field: value})], reasons: [str])."""
    reasons, minor = [], []
    live_shape = [(m["id"], [les["id"] for les in m["lessons"]]) for m in live]
    shape = [(m.get("id"), [les.get("id") for les in m.get("lessons", [])]) for m in proposal]
    if shape != live_shape:
        reasons.append("modules or lessons added, removed or reordered")
    live_modules = {m["id"]: m for m in live}
    live_lessons = {les["id"]: les for m in live for les in m["lessons"]}
    for m in proposal:
        old_module = live_modules.get(m.get("id"))
        if old_module is not None and m["title"] != old_module["title"]:
            if similar(old_module["title"], m["title"]):
                minor.append(("module", m["id"], {"title": m["title"]}))
            else:
                reasons.append(f"module renamed: {old_module['title']}")
        for les in m.get("lessons", []):
            old = live_lessons.get(les.get("id"))
            if old is None:
                continue
            updates = {}
            for f in LESSON_FIELDS:
                if f not in les or les[f] == old[f]:
                    continue
                if f in LESSON_SIGNIFICANT or (f in LESSON_TEXT and not similar(old[f], les[f])):
                    reasons.append(f"lesson changed: {old['title']} ({f.replace('_', ' ')})")
                else:
                    updates[f] = les[f]
            if updates:
                minor.append(("lesson", les["id"], updates))
    return bool(reasons), minor, reasons


# --- Who needs review ----------------------------------------------------------------------------------------------------

def needs_review(course, user):
    return (course.status == Course.Status.PUBLISHED and not is_platform_admin(user)
            and get_platform_settings().course_approval_required)


def open_revision(course, lock=False):
    qs = CourseRevision.objects.filter(course=course, status__in=CourseRevision.OPEN)
    return (qs.select_for_update() if lock else qs).first()


def _revision_for_edit(course, user):
    rev = open_revision(course, lock=True)
    if rev is None:
        rev = CourseRevision(course=course, created_by=user, base_version=course.content_version, changes={}, base={})
    if rev.status == R.PENDING:
        raise Conflict("Your changes are waiting for review. Withdraw them from review before editing.")
    return rev


def _store(rev):
    """Save the revision, or remove it when nothing differs from the live course any more."""
    if rev.changes:
        rev.save()
        return rev
    if rev.pk:
        if rev.status == R.DRAFT and not rev.decisions.exists():
            rev.delete()
        else:
            rev.status = R.DISCARDED
            rev.save(update_fields=["status", "updated_at"])
    return None


def _minor_audit(course, user, request, changes, item=""):
    if changes:
        short = {k: [_text(v[0])[:300], _text(v[1])[:300]] for k, v in changes.items()}
        audit(A.COURSE_MINOR_EDIT, request=request, actor=user, target=course,
              metadata={"item": item or "course", "changes": short})


# --- Proposing changes (the builder's saves on a published course) -------------------------------------------------------------

@transaction.atomic
def propose_basics(course, data, user, request=None):
    """data: validated CourseWriteSerializer fields. Returns {"live": [...], "review": [...]}."""
    course = Course.objects.select_for_update().select_related("category").get(pk=course.pk)
    rev = _revision_for_edit(course, user)
    stored = rev.changes.setdefault("course", {})
    base = rev.base.setdefault("course", {})
    live_changes, live_fields, review_fields = {}, [], []
    for field, value in data.items():
        if field not in COURSE_FIELDS:
            continue
        old, new = live_value(course, field), to_json(field, value)
        kind = classify(field, old, new)
        if kind == "significant":
            stored[field] = new
            base.setdefault(field, old)
            review_fields.append(field)
            continue
        stored.pop(field, None)
        base.pop(field, None)
        if kind == "minor":
            live_changes[field] = (old, new)
            setattr(course, field, value)
            live_fields.append(field)
    if live_fields:
        course.save(update_fields=live_fields + ["updated_at"])
        Course.objects.filter(pk=course.pk).update(content_updated_on=timezone.localdate())
        _minor_audit(course, user, request, live_changes)
    if not stored:
        rev.changes.pop("course", None)
        rev.base.pop("course", None)
    _store(rev)
    return {"live": live_fields, "review": review_fields}


def _carry_lesson_text(previous, modules):
    """A builder save has no lesson text: keep text already proposed for the same lessons."""
    old = {les["id"]: les for m in previous or [] for les in m.get("lessons", []) if les.get("id")}
    for m in modules:
        for les in m.get("lessons", []):
            prev = old.get(les.get("id"))
            if prev:
                for f in ("body", "key_takeaways"):
                    if f not in les and f in prev:
                        les[f] = prev[f]
    return modules


def _apply_minor(course, minor, user, request):
    for kind, pk, fields in minor:
        model = Module if kind == "module" else Lesson
        obj = model.objects.get(pk=pk)
        before = {f: getattr(obj, f) for f in fields}
        for f, v in fields.items():
            setattr(obj, f, v)
        if kind == "lesson" and "duration_label" in fields:
            obj.duration_seconds = 0  # re-derived from the label by the pre_save signal
        obj.save()
        _minor_audit(course, user, request, {f: (before[f], v) for f, v in fields.items()}, item=f"{kind} {pk}")


@transaction.atomic
def propose_curriculum(course, modules, user, request=None):
    """modules: validated CurriculumInput data. Returns {"review": bool, "reasons": [...]}."""
    from . import workflow

    course = Course.objects.select_for_update().get(pk=course.pk)
    workflow.check_curriculum(course, modules)
    rev = _revision_for_edit(course, user)
    modules = _carry_lesson_text(rev.changes.get("curriculum"), [dict(m, lessons=[dict(les) for les in m.get("lessons", [])])
                                                                for m in modules])
    significant, minor, reasons = classify_curriculum(live_curriculum(course), modules)
    if not significant:
        workflow.replace_curriculum(course, modules, user, request=request)
        rev.changes.pop("curriculum", None)
        rev.base.pop("curriculum", None)
        _store(rev)
        return {"review": False, "reasons": []}
    _apply_minor(course, minor, user, request)
    if minor:
        workflow.recompute_course_stats(course)
        workflow.touch(course)
    rev.changes["curriculum"] = json.loads(json.dumps(modules, default=str))
    rev.base["curriculum"] = curriculum_hash(live_curriculum(course))
    _store(rev)
    return {"review": True, "reasons": reasons}


@transaction.atomic
def propose_lesson(course, lesson, data, user, request=None):
    """A single lesson PATCH on a published course: built on the current proposal (or the live curriculum)."""
    course = Course.objects.select_for_update().get(pk=course.pk)
    rev = open_revision(course)
    modules = json.loads(json.dumps(rev.changes["curriculum"])) if rev and "curriculum" in rev.changes \
        else live_curriculum(course)
    found = False
    for m in modules:
        for les in m["lessons"]:
            if les.get("id") == lesson.pk:
                les.update({f: to_json(f, v) for f, v in data.items() if f in LESSON_FIELDS})
                found = True
    if not found:  # the lesson is removed in the proposal
        raise Conflict("This lesson is removed in your proposed changes. Edit it in the course builder.")
    return propose_curriculum(course, modules, user, request=request)


@transaction.atomic
def propose_module_title(course, module, title, user, request=None):
    course = Course.objects.select_for_update().get(pk=course.pk)
    rev = open_revision(course)
    modules = json.loads(json.dumps(rev.changes["curriculum"])) if rev and "curriculum" in rev.changes \
        else live_curriculum(course)
    target = next((m for m in modules if m.get("id") == module.pk), None)
    if target is None:
        raise Conflict("This module is removed in your proposed changes. Edit it in the course builder.")
    target["title"] = title
    return propose_curriculum(course, modules, user, request=request)


@transaction.atomic
def propose_thumbnail(course, image, user, request=None):
    """Store a new thumbnail privately until approval (it must not be public before)."""
    course = Course.objects.select_for_update().get(pk=course.pk)
    rev = _revision_for_edit(course, user)
    name = private_storage().save(f"revision-thumbnails/{uuid.uuid4().hex}{_ext(image.name)}", image)
    _drop_thumbnail_file(rev)
    rev.changes["thumbnail"] = {"file": name}
    rev.base.setdefault("thumbnail", course.thumbnail.name or "")
    _store(rev)
    audit(A.COURSE_THUMBNAIL_CHANGED, request=request, actor=user, target=course, metadata={"op": "proposed"})


@transaction.atomic
def propose_thumbnail_removal(course, user, request=None):
    course = Course.objects.select_for_update().get(pk=course.pk)
    rev = _revision_for_edit(course, user)
    _drop_thumbnail_file(rev)
    if course.thumbnail:
        rev.changes["thumbnail"] = {"remove": True}
        rev.base.setdefault("thumbnail", course.thumbnail.name)
    else:
        rev.changes.pop("thumbnail", None)
        rev.base.pop("thumbnail", None)
    _store(rev)


def _ext(name):
    return ".png" if name.lower().endswith(".png") else ".jpg"


def _drop_thumbnail_file(rev):
    name = (rev.changes.get("thumbnail") or {}).get("file")
    if name:
        transaction.on_commit(lambda: private_storage().delete(name))


# --- Learning materials of a published course (Phase 14, U44) ------------------------------------------------------------
# changes["materials"] = {"add": [{key, lesson, title, kind, url, original_name, size_bytes, file}], "remove": [resource ids]}
# Added files wait in private storage ("revision-materials/") until approval, like proposed thumbnails.
# Renaming and reordering materials stay live (minor); a link's address can't be changed (remove + add instead).

def _materials(rev):
    return rev.changes.setdefault("materials", {"add": [], "remove": []})


def _tidy_materials(rev):
    m = rev.changes.get("materials")
    if m is not None and not m["add"] and not m["remove"]:
        rev.changes.pop("materials")


def _drop_material_files(rev, entries=None):
    names = [a["file"] for a in (entries if entries is not None else (rev.changes.get("materials") or {}).get("add", [])) if a.get("file")]
    if names:
        storage = private_storage()
        transaction.on_commit(lambda: [storage.delete(n) for n in names])


@transaction.atomic
def propose_material_add(course, lesson, user, *, title, kind, url="", content=None, meta=None, limit=20, request=None):
    from rest_framework.exceptions import ValidationError

    course = Course.objects.select_for_update().get(pk=course.pk)
    rev = _revision_for_edit(course, user)
    m = _materials(rev)
    live = list(lesson.resources.exclude(pk__in=m["remove"]).values_list("title", flat=True))
    staged = [a["title"] for a in m["add"] if a["lesson"] == lesson.pk]
    if len(live) + len(staged) >= limit:
        raise ValidationError({"file": [f"At most {limit} materials per lesson."]})
    if title in live or title in staged:
        raise ValidationError({"title": ["This lesson already has a material with this title."]})
    entry = {"key": uuid.uuid4().hex, "lesson": lesson.pk, "title": title, "kind": kind, "url": url,
             "original_name": (meta or {}).get("original_name", ""), "size_bytes": (meta or {}).get("size_bytes", 0), "file": ""}
    if content is not None:
        suffix = (meta or {}).get("original_name", "").rpartition(".")[2][:8].lower()
        entry["file"] = private_storage().save(f"revision-materials/{entry['key']}.{suffix or 'bin'}", content)
    m["add"].append(entry)
    _store(rev)
    audit(A.CURRICULUM_CHANGED, request=request, actor=user, target=course,
          metadata={"op": "resource_proposed", "lesson_id": lesson.pk, "kind": kind})
    return entry


@transaction.atomic
def propose_material_remove(course, resource, user, request=None):
    course = Course.objects.select_for_update().get(pk=course.pk)
    rev = _revision_for_edit(course, user)
    m = _materials(rev)
    if resource.pk not in m["remove"]:
        m["remove"].append(resource.pk)
    _store(rev)
    audit(A.CURRICULUM_CHANGED, request=request, actor=user, target=course,
          metadata={"op": "resource_removal_proposed", "resource_id": resource.pk})


@transaction.atomic
def withdraw_material_change(course, user, *, key=None, resource_id=None, request=None):
    """Take back one proposed material change: a staged addition (key) or a proposed removal (resource_id)."""
    course = Course.objects.select_for_update().get(pk=course.pk)
    rev = _revision_for_edit(course, user)
    m = (rev.changes.get("materials") or {"add": [], "remove": []})
    if key is not None:
        dropped = [a for a in m["add"] if a["key"] == key]
        if not dropped:
            raise Conflict("This material is not part of your unpublished changes.")
        _drop_material_files(rev, dropped)
        m["add"] = [a for a in m["add"] if a["key"] != key]
    elif resource_id in m["remove"]:
        m["remove"].remove(resource_id)
    else:
        raise Conflict("This material is not part of your unpublished changes.")
    _tidy_materials(rev)
    _store(rev)


def _apply_materials(course, mats):
    from . import workflow

    LessonResource.objects.filter(pk__in=mats.get("remove", []), lesson__module__course=course).delete()  # files: signals
    storage = private_storage()
    for a in mats.get("add", []):
        lesson = Lesson.objects.filter(pk=a["lesson"], module__course=course).first()
        if lesson is None:
            raise Conflict("A lesson with proposed materials was deleted from the live course meanwhile. "
                           "Reject the changes so the instructor can redo them.")
        resource = LessonResource(lesson=lesson, title=a["title"], kind=a["kind"], url=a.get("url", ""),
                                  original_name=a.get("original_name", ""), size_bytes=a.get("size_bytes", 0),
                                  order=workflow.next_order(lesson.resources.all()))
        if a.get("file"):
            with storage.open(a["file"], "rb") as fh:
                resource.file.save(a["original_name"] or "material", workflow._content(fh.read()), save=True)
            name = a["file"]
            transaction.on_commit(lambda name=name: storage.delete(name))
        else:
            resource.save()


# --- Instructor actions ----------------------------------------------------------------------------------------------------

def _require_open(course, statuses, message):
    rev = open_revision(course, lock=True)
    if rev is None or rev.status not in statuses:
        raise Conflict(message)
    return rev


@transaction.atomic
def submit(course, user, request=None):
    from .workflow import course_submitted

    rev = open_revision(course, lock=True)
    if rev is not None and rev.status == R.PENDING:
        raise Conflict("Your changes are already waiting for review.")
    if rev is None or not rev.changes:
        raise Conflict("There are no changes waiting for review. Small corrections are already live.")
    rev.status, rev.submitted_at = R.PENDING, timezone.now()
    rev.save(update_fields=["status", "submitted_at", "updated_at"])
    audit(A.REVISION_SUBMITTED, request=request, actor=user, target=course,
          metadata={"revision": rev.pk, "fields": changed_labels(rev)})
    transaction.on_commit(lambda: course_submitted.send(sender=Course, course=course, by=user, revision=rev))
    return rev


@transaction.atomic
def withdraw(course, user, request=None):
    rev = _require_open(course, {R.PENDING}, "There are no changes waiting for review.")
    rev.status = R.DRAFT
    rev.save(update_fields=["status", "updated_at"])
    audit(A.REVISION_WITHDRAWN, request=request, actor=user, target=course, metadata={"revision": rev.pk})
    return rev


@transaction.atomic
def discard(course, user, request=None, reason="discarded"):
    rev = open_revision(course, lock=True)
    if rev is None:
        raise Conflict("There are no unpublished changes to discard.")
    _drop_thumbnail_file(rev)
    _drop_material_files(rev)
    rev.status = R.DISCARDED
    rev.save(update_fields=["status", "updated_at"])
    audit(A.REVISION_DISCARDED, request=request, actor=user, target=course,
          metadata={"revision": rev.pk, "reason": reason})
    return rev


# --- Review (administrators) ------------------------------------------------------------------------------------------------

def pending_revisions():
    return (CourseRevision.objects.filter(status=R.PENDING, course__status=Course.Status.PUBLISHED)
            .select_related("course", "course__category", "course__instructor"))


def changed_labels(rev):
    labels = [LABELS.get(f, f) for f in rev.changes.get("course", {}) if f in COURSE_FIELDS]
    if "thumbnail" in rev.changes:
        labels.append("Thumbnail")
    if "curriculum" in rev.changes:
        labels.append("Curriculum")
    if "materials" in rev.changes:
        labels.append("Materials")
    return labels


def conflicts(course, rev):
    """Live values that changed after the proposal was made (minor edits by an admin, Django admin...)."""
    found = []
    for field, before in rev.base.get("course", {}).items():
        if field not in COURSE_FIELDS:  # legacy "price" (U137)
            continue
        now = live_value(course, field)
        if now != before and field in rev.changes.get("course", {}):
            found.append({"field": field, "label": LABELS.get(field, field), "proposedAgainst": before, "live": now})
    if "curriculum" in rev.changes and rev.base.get("curriculum") != curriculum_hash(live_curriculum(course)):
        found.append({"field": "curriculum", "label": "Curriculum",
                      "proposedAgainst": "the curriculum when the changes were made", "live": "changed since"})
    if "thumbnail" in rev.changes and rev.base.get("thumbnail", "") != (course.thumbnail.name or ""):
        found.append({"field": "thumbnail", "label": "Thumbnail", "proposedAgainst": "earlier image", "live": "changed since"})
    return found


def _apply(course, rev, user, request):
    """Make the live course equal to the proposal (one transaction, lesson ids kept)."""
    from . import workflow

    fields = []
    for field, value in rev.changes.get("course", {}).items():
        if field not in COURSE_FIELDS:  # e.g. a "price" proposed before U137: courses have no price any more
            continue
        if field == "category":
            category = Category.objects.filter(slug=value).first()
            if category is None:
                raise Conflict("The proposed category no longer exists. Reject the changes or ask for another category.")
            course.category = category
        else:
            setattr(course, field, value)
        fields.append(field)
    if fields:
        course.save(update_fields=fields + ["updated_at"])
    thumb = rev.changes.get("thumbnail")
    if thumb:
        old = course.thumbnail.name if course.thumbnail else None
        old_storage = course.thumbnail.storage if course.thumbnail else None
        if thumb.get("file"):
            storage = private_storage()
            with storage.open(thumb["file"], "rb") as fh:
                course.thumbnail.save(f"approved{_ext(thumb['file'])}", workflow._content(fh.read()), save=True)
            name = thumb["file"]
            transaction.on_commit(lambda: storage.delete(name))
        else:
            course.thumbnail = ""
            course.save(update_fields=["thumbnail", "updated_at"])
        if old:
            transaction.on_commit(lambda: old_storage.delete(old))
    if "curriculum" in rev.changes:
        try:
            workflow.replace_curriculum(course, rev.changes["curriculum"], user, request=request)
        except workflow.NotFoundInCourse:
            raise Conflict("A module or lesson in these changes was deleted from the live course meanwhile. "
                           "Reject the changes so the instructor can redo them.")
    if "materials" in rev.changes:
        _apply_materials(course, rev.changes["materials"])
    Course.objects.filter(pk=course.pk).update(content_version=F("content_version") + 1,
                                               content_updated_on=timezone.localdate())


@transaction.atomic
def approve(revision_id, admin, force=False, request=None):
    from .workflow import course_approved

    rev = CourseRevision.objects.select_for_update().filter(pk=revision_id).select_related("course").first()
    if rev is None or rev.status != R.PENDING or rev.course.status != Course.Status.PUBLISHED:
        raise Conflict("These changes are not waiting for review.")
    course = Course.objects.select_for_update().get(pk=rev.course_id)
    found = conflicts(course, rev)
    if found and not force:
        raise ConflictWithDetails(found)
    labels = changed_labels(rev)
    _apply(course, rev, admin, request)
    rev.status, rev.reviewer, rev.decided_at = R.APPROVED, admin, timezone.now()
    rev.save(update_fields=["status", "reviewer", "decided_at", "updated_at"])
    decision = CourseReviewDecision.objects.create(course=course, reviewer=admin, revision=rev,
                                                   decision=CourseReviewDecision.Decision.APPROVED)
    audit(A.REVISION_APPROVED, request=request, actor=admin, target=course,
          metadata={"revision": rev.pk, "fields": labels, "conflicts_overridden": [c["field"] for c in found]})
    transaction.on_commit(lambda: course_approved.send(sender=Course, course=course, by=admin, decision=decision))
    return rev


@transaction.atomic
def reject(revision_id, admin, reason, message, request=None):
    from .workflow import course_rejected

    rev = CourseRevision.objects.select_for_update().filter(pk=revision_id).select_related("course").first()
    if rev is None or rev.status != R.PENDING:
        raise Conflict("These changes are not waiting for review.")
    rev.status, rev.reviewer, rev.decided_at, rev.reason, rev.message = R.REJECTED, admin, timezone.now(), reason, message
    rev.save(update_fields=["status", "reviewer", "decided_at", "reason", "message", "updated_at"])
    decision = CourseReviewDecision.objects.create(course=rev.course, reviewer=admin, revision=rev, reason=reason,
                                                   message=message, decision=CourseReviewDecision.Decision.REJECTED)
    audit(A.REVISION_REJECTED, request=request, actor=admin, target=rev.course, metadata={"revision": rev.pk, "reason": reason})
    transaction.on_commit(lambda: course_rejected.send(sender=Course, course=rev.course, by=admin, decision=decision))
    return rev


class ConflictWithDetails(Conflict):
    def __init__(self, found):
        super().__init__("The live course changed after these changes were proposed. Review the conflicts, "
                         "then approve anyway (the proposed values win) or reject.")
        self.conflicts = found


# --- Course status changes ------------------------------------------------------------------------------------------------------

def on_unpublish(course, user, request=None):
    """The course becomes a draft (not public): its open changes simply become the draft's content."""
    rev = open_revision(course, lock=True)
    if rev is None:
        return
    _apply(course, rev, user, request)
    rev.status, rev.decided_at = R.APPROVED, timezone.now()
    rev.message = "Applied to the draft when the course was unpublished."
    rev.save(update_fields=["status", "decided_at", "message", "updated_at"])
    audit(A.REVISION_APPROVED, request=request, actor=user, target=course,
          metadata={"revision": rev.pk, "reason": "course unpublished"})


def on_archive(course, user, request=None):
    if open_revision(course) is not None:
        discard(course, user, request=request, reason="course archived")


# --- What the builder and the reviewer see ----------------------------------------------------------------------------------------

def working_copy(course, rev, base_data):
    """The builder's view of a published course with open changes: base_data (the live detail) with the
    proposal laid over it. Students and visitors never get this."""
    data = dict(base_data)
    for field, value in rev.changes.get("course", {}).items():
        if field not in COURSE_FIELDS:  # legacy "price" (U137)
            continue
        if field == "category":
            data["category"] = value
            category = Category.objects.filter(slug=value).first()
            data["category_name"] = category.name if category else value
        else:
            data[field] = value
    thumb = rev.changes.get("thumbnail")
    if thumb:
        data["thumbnail_url"] = f"/api/v1/manage/courses/{course.pk}/revision-thumbnail/" if thumb.get("file") else None
    if "curriculum" in rev.changes:
        live = {les["id"]: les for m in base_data.get("curriculum", []) for les in m.get("lessons", [])}
        modules = []
        for order, m in enumerate(rev.changes["curriculum"], 1):
            lessons = []
            for l_order, les in enumerate(m.get("lessons", []), 1):
                row = dict(live.get(les.get("id"), {"resources": [], "body": "", "key_takeaways": [], "duration_seconds": 0}))
                row.update({"id": les.get("id"), "module": m.get("id"), "title": les["title"], "type": les["type"],
                            "duration": les.get("duration_label", row.get("duration", "")),
                            "is_preview": les.get("is_preview", False), "order": l_order})
                for f in ("video_url", "body", "key_takeaways"):
                    if f in les:
                        row[f] = les[f]
                lessons.append(row)
            modules.append({"id": m.get("id"), "title": m["title"], "order": order, "lessons": lessons})
        data["curriculum"] = modules
    mats = rev.changes.get("materials")
    if mats:
        removed = set(mats.get("remove", []))
        for m in data.get("curriculum", []):
            for les in m.get("lessons", []):
                rows = [dict(r, pending_removal=r.get("id") in removed) for r in les.get("resources", [])]
                rows += [{"id": None, "key": a["key"], "title": a["title"], "kind": a["kind"], "original_name": a["original_name"],
                          "size_bytes": a["size_bytes"], "url": a["url"], "has_file": bool(a["file"]), "order": None,
                          "pending": True} for a in mats.get("add", []) if a["lesson"] == les.get("id")]
                les["resources"] = rows
    return data


def summary(rev):
    if rev is None:
        return None
    last = rev.decisions.order_by("-created_at").first()
    return {"id": rev.pk, "status": rev.status, "status_label": rev.get_status_display(), "fields": changed_labels(rev),
            "submitted_at": rev.submitted_at, "updated_at": rev.updated_at,
            "reason": last.reason if last and last.decision == "rejected" else "",
            "message": last.message if last and last.decision == "rejected" else ""}


def review_diff(course, rev):
    """Field-by-field and lesson-by-lesson differences for the approval queue."""
    fields = []
    for field, after in rev.changes.get("course", {}).items():
        if field not in COURSE_FIELDS:  # legacy "price" (U137)
            continue
        before = live_value(course, field)
        if field == "category":
            names = dict(Category.objects.filter(slug__in=[before, after]).values_list("slug", "name"))
            before, after = names.get(before, before), names.get(after, after)
        fields.append({"field": field, "label": LABELS.get(field, field), "before": before, "after": after})
    thumb = rev.changes.get("thumbnail")
    if thumb:
        fields.append({"field": "thumbnail", "label": "Thumbnail",
                       "before": course.thumbnail.url if course.thumbnail else None,
                       "after": f"/api/v1/manage/courses/{course.pk}/revision-thumbnail/" if thumb.get("file") else None})
    lessons = []
    if "curriculum" in rev.changes:
        live = live_curriculum(course)
        live_lessons = {les["id"]: (m["title"], les) for m in live for les in m["lessons"]}
        live_parent = {les["id"]: m["id"] for m in live for les in m["lessons"]}
        live_modules = {m["id"]: m["title"] for m in live}
        kept = set()
        for m in rev.changes["curriculum"]:
            if m.get("id") is None:
                lessons.append({"change": "added", "what": "Module", "title": m["title"]})
            elif live_modules.get(m["id"]) != m["title"]:
                lessons.append({"change": "changed", "what": "Module", "title": m["title"],
                                "detail": f"was “{live_modules.get(m['id'])}”"})
            for les in m.get("lessons", []):
                if les.get("id") is None:
                    lessons.append({"change": "added", "what": "Lesson", "title": les["title"],
                                    "detail": f"{les['type']} · {m['title']}"})
                    continue
                kept.add(les["id"])
                module_title, old = live_lessons.get(les["id"], ("", None))
                if old is None:
                    continue
                diffs = [f.replace("_", " ") for f in LESSON_FIELDS if f in les and les[f] != old[f]]
                if live_parent.get(les["id"]) != m.get("id"):
                    diffs.append(f"moved from “{module_title}”")
                if diffs:
                    lessons.append({"change": "changed", "what": "Lesson", "title": les["title"], "detail": ", ".join(diffs)})
        for pk, (module_title, old) in live_lessons.items():
            if pk not in kept:
                lessons.append({"change": "removed", "what": "Lesson", "title": old["title"], "detail": module_title})
        proposed_modules = {m.get("id") for m in rev.changes["curriculum"]}
        for pk, title in live_modules.items():
            if pk not in proposed_modules:
                lessons.append({"change": "removed", "what": "Module", "title": title})
    mats = rev.changes.get("materials")
    if mats:
        titles = dict(Lesson.objects.filter(module__course=course).values_list("pk", "title"))
        for a in mats.get("add", []):
            lessons.append({"change": "added", "what": "Material", "title": a["title"],
                            "detail": f"{'Link' if a['kind'] == 'link' else a['kind'].upper()} · {titles.get(a['lesson'], 'deleted lesson')}"})
        for r in LessonResource.objects.filter(pk__in=mats.get("remove", []), lesson__module__course=course).select_related("lesson"):
            lessons.append({"change": "removed", "what": "Material", "title": r.title, "detail": r.lesson.title})
    return {"fields": fields, "curriculum": lessons}
