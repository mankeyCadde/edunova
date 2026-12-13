"""Course catalog models (Phase 4) — BACKEND_PROGRESS.md §4.4.

Category -> Course -> Module -> Lesson -> LessonResource.

Cached counters on Course (students_count, rating_avg, rating_count, lessons_count,
total_duration_seconds) are recomputed by services from real rows, never typed in. Until
enrollments (Phase 7) and reviews (Phase 12) exist they are 0 / null, and the API reports that
honestly (rating null = "no ratings yet").
"""
import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from apps.core.storage import private_storage

from .video import validate_video_url

ICON_VALIDATOR = RegexValidator(r"^bi-[a-z0-9-]{1,40}$", "Use a Bootstrap Icons class, e.g. bi-code-slash.")
# The thumbnail colour classes defined in css/style.css (and offered by the course builder).
COLOR_CHOICES = [(c, c[2:].title()) for c in (
    "c-blue", "c-indigo", "c-teal", "c-emerald", "c-amber", "c-rose", "c-violet", "c-slate", "c-sky", "c-orange")]
COLOR_VALUES = [c for c, _ in COLOR_CHOICES]


def validate_text_list(value, *, max_items=20, max_length=200):
    if not isinstance(value, list):
        raise ValidationError("Enter a list of short texts.")
    if len(value) > max_items:
        raise ValidationError(f"At most {max_items} items are allowed.")
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item) > max_length:
            raise ValidationError(f"Each item must be a non-empty text of at most {max_length} characters.")


def validate_objectives(value):
    validate_text_list(value, max_items=20, max_length=200)


def validate_takeaways(value):
    validate_text_list(value, max_items=10, max_length=300)


def thumbnail_upload_to(instance, filename):
    ext = Path(filename).suffix.lower()[:5] or ".img"
    return f"course-thumbnails/{uuid.uuid4().hex}{ext}"


def resource_upload_to(instance, filename):
    ext = Path(filename).suffix.lower()[:8]
    return f"lesson-resources/{uuid.uuid4().hex}{ext}"


class Category(TimeStampedModel):
    slug = models.SlugField(max_length=40, unique=True, help_text="Public id used in URLs, e.g. web")
    name = models.CharField(max_length=80, unique=True)
    name_so = models.CharField("name (Somali)", max_length=80, blank=True)
    icon = models.CharField(max_length=50, validators=[ICON_VALIDATOR], default="bi-collection")
    color = models.CharField(max_length=10, choices=COLOR_CHOICES, default="c-blue")
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("order", "name")
        verbose_name_plural = "categories"
        constraints = [models.CheckConstraint(condition=Q(color__in=COLOR_VALUES), name="category_color_valid")]

    def __str__(self):
        return self.name


class CourseQuerySet(models.QuerySet):
    def published(self):
        return self.filter(status=Course.Status.PUBLISHED)

    def visible_to(self, user):
        """Published courses for everyone; plus their own courses for instructors; all for LMS admins."""
        from apps.core.permissions import is_platform_admin

        if is_platform_admin(user):
            return self
        if getattr(user, "is_authenticated", False) and getattr(user, "role", None) == "instructor" \
                and getattr(user, "status", None) == "active":
            return self.filter(Q(status=Course.Status.PUBLISHED) | Q(instructor=user))
        return self.published()


class Course(TimeStampedModel):
    class Level(models.TextChoices):
        BEGINNER = "Beginner", "Beginner"
        INTERMEDIATE = "Intermediate", "Intermediate"
        ADVANCED = "Advanced", "Advanced"

    class Language(models.TextChoices):
        ENGLISH = "English", "English"
        SOMALI = "Somali", "Somali"
        BILINGUAL = "English & Somali", "English & Somali"
        ARABIC = "Arabic", "Arabic"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING = "pending", "In review"
        PUBLISHED = "published", "Published"
        REJECTED = "rejected", "Changes requested"
        ARCHIVED = "archived", "Archived"

    instructor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="courses_taught",
                                   limit_choices_to={"role": "instructor"})
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="courses")
    title = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    subtitle = models.CharField("short description", max_length=300)
    description = models.TextField("long description", blank=True, max_length=10000)
    level = models.CharField(max_length=20, choices=Level.choices, default=Level.BEGINNER)
    language = models.CharField(max_length=20, choices=Language.choices, default=Language.ENGLISH)
    price = models.DecimalField(max_digits=6, decimal_places=2, default=0,
                                validators=[MinValueValidator(0), MaxValueValidator(500)])
    color = models.CharField(max_length=10, choices=COLOR_CHOICES, default="c-blue")
    icon = models.CharField(max_length=50, validators=[ICON_VALIDATOR], default="bi-code-slash")
    thumbnail = models.ImageField(upload_to=thumbnail_upload_to, blank=True)
    objectives = models.JSONField(default=list, blank=True, validators=[validate_objectives])
    requirements = models.JSONField(default=list, blank=True, validators=[validate_objectives])
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    is_featured = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    content_updated_on = models.DateField(null=True, blank=True, help_text='Shown as "Updated <month year>"')
    # +1 each time an approved revision (U43, Phase 11) is applied to a published course.
    content_version = models.PositiveIntegerField(default=0)

    # Cached counters (recomputed from real rows; see module docstring)
    students_count = models.PositiveIntegerField(default=0)
    rating_avg = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    rating_count = models.PositiveIntegerField(default=0)
    lessons_count = models.PositiveIntegerField(default=0)
    total_duration_seconds = models.PositiveIntegerField(default=0)

    objects = CourseQuerySet.as_manager()

    class Meta:
        ordering = ("-published_at", "-id")
        indexes = [models.Index(fields=["status", "category"], name="course_status_category_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0, price__lte=500), name="course_price_range"),
            models.CheckConstraint(condition=Q(status__in=["draft", "pending", "published", "rejected", "archived"]),
                                   name="course_status_valid"),
            models.CheckConstraint(condition=Q(level__in=["Beginner", "Intermediate", "Advanced"]), name="course_level_valid"),
            models.CheckConstraint(condition=Q(color__in=COLOR_VALUES), name="course_color_valid"),
            models.CheckConstraint(condition=~Q(status="published") | Q(published_at__isnull=False),
                                   name="course_published_has_date"),
            models.CheckConstraint(condition=Q(is_featured=False) | Q(status="published"),
                                   name="course_featured_only_when_published"),
            models.CheckConstraint(condition=Q(rating_avg__isnull=True) | Q(rating_avg__gte=1, rating_avg__lte=5),
                                   name="course_rating_range"),
        ]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.instructor_id and getattr(self.instructor, "role", None) != "instructor":
            raise ValidationError({"instructor": "The course owner must be an instructor."})
        if self.is_featured and self.status != self.Status.PUBLISHED:
            raise ValidationError({"is_featured": "Only published courses can be featured."})

    @property
    def hours(self):
        return round(self.total_duration_seconds / 3600, 1)

    @property
    def is_free(self):
        return self.price == 0


class Module(TimeStampedModel):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="modules")
    title = models.CharField(max_length=120)
    order = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("course", "order")
        constraints = [models.UniqueConstraint(fields=["course", "order"], name="module_unique_order")]

    def __str__(self):
        return f"{self.course}: {self.order}. {self.title}"


class Lesson(TimeStampedModel):
    class Type(models.TextChoices):
        VIDEO = "video", "Video"
        READING = "reading", "Reading"
        QUIZ = "quiz", "Quiz"
        ASSIGNMENT = "assignment", "Assignment"

    module = models.ForeignKey(Module, on_delete=models.CASCADE, related_name="lessons")
    title = models.CharField(max_length=150)
    type = models.CharField(max_length=12, choices=Type.choices, default=Type.VIDEO)
    duration_label = models.CharField(max_length=20, blank=True, help_text='As shown: "12:30", "8 min", "10 Qs", "Project"')
    duration_seconds = models.PositiveIntegerField(default=0)
    # Content below is NEVER part of public catalog responses (served to enrolled students from Phase 7).
    # Approved providers only (YouTube/Vimeo, https), U33: see courses/video.py. No uploaded video files.
    video_url = models.URLField(blank=True, max_length=500, validators=[validate_video_url])
    body = models.TextField(blank=True, max_length=50000)
    key_takeaways = models.JSONField(default=list, blank=True, validators=[validate_takeaways])
    is_preview = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("module", "order")
        constraints = [
            models.UniqueConstraint(fields=["module", "order"], name="lesson_unique_order"),
            models.CheckConstraint(condition=Q(type__in=["video", "reading", "quiz", "assignment"]), name="lesson_type_valid"),
        ]

    def __str__(self):
        return self.title

    @property
    def course_id(self):
        return self.module.course_id


class LessonResource(TimeStampedModel):
    """A downloadable file (private storage) or an external link — exactly one of the two."""

    class Kind(models.TextChoices):
        PDF = "pdf", "PDF"
        ZIP = "zip", "ZIP"
        HTML = "html", "HTML"
        LINK = "link", "External link"
        OTHER = "other", "Other"

    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="resources")
    title = models.CharField(max_length=150)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.OTHER)
    file = models.FileField(upload_to=resource_upload_to, storage=private_storage, blank=True)
    original_name = models.CharField(max_length=150, blank=True, help_text="Uploaded file name (display only)")
    url = models.URLField(blank=True)
    size_bytes = models.PositiveIntegerField(default=0)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("lesson", "order", "id")
        constraints = [
            models.CheckConstraint(condition=(Q(file="") & ~Q(url="")) | (~Q(file="") & Q(url="")),
                                   name="lesson_resource_file_xor_url"),
            models.UniqueConstraint(fields=["lesson", "title"], name="lesson_resource_unique_title"),
        ]

    def __str__(self):
        return self.title


class CourseReviewDecision(models.Model):
    """Approval history (Phase 6): one row per administrator decision on a submitted course."""

    class Decision(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Changes requested"

    class Reason(models.TextChoices):  # the options of the reject modal in admin/courses.html
        INCOMPLETE = "Incomplete curriculum", "Incomplete curriculum"
        QUALITY = "Low video/audio quality", "Low video/audio quality"
        ASSESSMENTS = "Missing assessments", "Missing assessments"
        POLICY = "Content policy issue", "Content policy issue"
        OTHER = "Other", "Other"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="review_decisions")
    # Set when the decision was about proposed changes to a published course (U43), not the course itself.
    revision = models.ForeignKey("CourseRevision", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="decisions")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="course_decisions")
    decision = models.CharField(max_length=10, choices=Decision.choices)
    reason = models.CharField(max_length=40, choices=Reason.choices, blank=True)
    message = models.TextField(blank=True, max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [
            models.CheckConstraint(condition=Q(decision__in=["approved", "rejected"]), name="course_decision_valid"),
            # A rejection always says why (reason + a message the instructor can act on).
            models.CheckConstraint(condition=Q(decision="approved") | (~Q(reason="") & ~Q(message="")),
                                   name="course_rejection_has_reason"),
        ]

    def __str__(self):
        return f"{self.course}: {self.get_decision_display()}"


class CourseRevision(models.Model):
    """Proposed changes to a PUBLISHED course (U43, Phase 11). BACKEND_PROGRESS.md §6 Phase 11.

    Significant edits by the instructor are stored here instead of the live rows, so students and visitors
    keep the last approved version until an administrator approves. Minor corrections go live at once and
    never appear here. `changes` holds only what differs from the live course:

        {"course": {field: value}, "thumbnail": {"file": "<private name>"} | {"remove": true},
         "curriculum": [<module as in the builder, ids of existing items kept, no id = new>]}

    `base` holds the live values the proposal was made against, so approval can show what changed live
    in the meantime (a conflict) and let the administrator decide.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Changes not submitted"
        PENDING = "pending", "Changes in review"
        REJECTED = "rejected", "Changes not approved"
        APPROVED = "approved", "Changes approved"
        DISCARDED = "discarded", "Changes discarded"

    OPEN = (Status.DRAFT, Status.PENDING, Status.REJECTED)

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="revisions")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    base_version = models.PositiveIntegerField(default=0, help_text="Course.content_version when the revision began")
    changes = models.JSONField(default=dict, blank=True)
    base = models.JSONField(default=dict, blank=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+")
    reason = models.CharField(max_length=40, blank=True)
    message = models.TextField(blank=True, max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [
            models.CheckConstraint(condition=Q(status__in=["draft", "pending", "rejected", "approved", "discarded"]),
                                   name="revision_status_valid"),
            # At most one open revision per course (the builder always edits that one).
            models.UniqueConstraint(fields=["course"], condition=Q(status__in=["draft", "pending", "rejected"]),
                                    name="revision_one_open_per_course"),
            models.CheckConstraint(condition=~Q(status="pending") | Q(submitted_at__isnull=False),
                                   name="revision_pending_has_submitted_at"),
            models.CheckConstraint(condition=~Q(status__in=["approved", "rejected"]) | Q(decided_at__isnull=False),
                                   name="revision_decided_has_date"),
            models.CheckConstraint(condition=~Q(status="rejected") | (~Q(reason="") & ~Q(message="")),
                                   name="revision_rejection_has_reason"),
        ]

    def __str__(self):
        return f"Changes to {self.course} ({self.get_status_display().lower()})"

    @property
    def is_open(self):
        return self.status in self.OPEN


class CourseReview(models.Model):
    """A student's rating (1–5) and optional comment (Phase 12). One per student and course; the service
    (apps.learning.services_reviews) requires an enrollment. Course.rating_avg / rating_count are
    recomputed from these rows (courses.services.recompute_rating) on every save and delete."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="reviews")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="course_reviews")
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(max_length=2000, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [
            models.UniqueConstraint(fields=("course", "student"), name="review_one_per_student"),
            models.CheckConstraint(condition=Q(rating__gte=1, rating__lte=5), name="review_rating_range"),
        ]

    def __str__(self):
        return f"{self.rating}★ {self.course} by {self.student}"
