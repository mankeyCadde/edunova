"""Core models.

* TimeStampedModel (Phase 0): abstract base.
* PlatformSettings (Phase 3): one row (pk=1) holding everything on admin/settings.html.
* AuditLog (Phase 3): append-only record of security and administrative actions.
"""
import re

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

# --- Base ------------------------------------------------------------------------------------------------


class TimeStampedModel(models.Model):
    """Abstract base: adds created_at / updated_at to every model that extends it."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


# --- Platform settings --------------------------------------------------------------------------------------

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$")
HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")


def validate_email_domains(value):
    if not isinstance(value, list):
        raise ValidationError("Enter a list of domains.")
    if len(value) > 20:
        raise ValidationError("At most 20 domains are allowed.")
    for domain in value:
        if not isinstance(domain, str) or not DOMAIN_RE.match(domain):
            raise ValidationError(f"“{domain}” is not a valid domain (e.g. simad.edu.so).")


def validate_hostname(value):
    if value and not HOSTNAME_RE.match(value):
        raise ValidationError("Enter a valid host name, e.g. smtp.example.com.")


class PlatformSettings(TimeStampedModel):
    """Singleton (pk is always 1). Read it through apps.core.services.get_platform_settings().

    Secure defaults: approvals on, lockout on, 8-character passwords, 2-hour idle timeout,
    maintenance off. Features that do not exist yet (2FA) default to off
    and cannot be switched on until they are built, so the setting never claims a protection
    that is not enforced. The SMTP password is NEVER stored here (it lives in backend/.env).
    """

    class Language(models.TextChoices):
        ENGLISH = "en", "English"
        SOMALI = "so", "Somali"

    class TimeZone(models.TextChoices):
        MOGADISHU = "Africa/Mogadishu", "Africa/Mogadishu (EAT, UTC+3)"
        NAIROBI = "Africa/Nairobi", "Africa/Nairobi (EAT, UTC+3)"
        UTC = "UTC", "UTC"

    class Currency(models.TextChoices):
        USD = "USD", "USD ($)"
        SOS = "SOS", "SOS (Sh.So.)"
        KES = "KES", "KES (KSh)"

    class SessionTimeout(models.IntegerChoices):
        MIN_30 = 30, "30 minutes"
        HOURS_2 = 120, "2 hours"
        HOURS_8 = 480, "8 hours"
        DAYS_30 = 43200, "30 days"

    # General
    site_name = models.CharField(max_length=60, default="EduNova")
    support_email = models.EmailField(default="support@edunova.so")
    default_language = models.CharField(max_length=2, choices=Language.choices, default=Language.ENGLISH)
    timezone = models.CharField(max_length=40, choices=TimeZone.choices, default=TimeZone.MOGADISHU)
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.USD)
    logo = models.ImageField(upload_to="branding/", blank=True)  # uploaded from the settings page (Phase 14)
    seo_description = models.CharField(
        max_length=160, blank=True,
        default="EduNova is a modern e-learning platform with expert-led courses, quizzes, assignments and certificates.",
    )

    # Registration & roles
    allow_student_signups = models.BooleanField(default=True)
    require_email_verification = models.BooleanField(
        default=False, help_text="Students and instructors must confirm their email before signing in (Phase 14).")
    instructor_approval_required = models.BooleanField(default=True)
    allowed_email_domains = models.JSONField(default=list, blank=True, validators=[validate_email_domains],
                                             help_text="Empty = any domain.")

    # Learning (used from Phases 8–12)
    course_approval_required = models.BooleanField(default=True)
    auto_issue_certificates = models.BooleanField(default=True)
    default_pass_mark = models.PositiveSmallIntegerField(default=70, validators=[MinValueValidator(1), MaxValueValidator(100)])
    late_penalty_percent = models.PositiveSmallIntegerField(default=10, validators=[MaxValueValidator(100)])
    qa_enabled = models.BooleanField(default=True)

    # Email (the password is read from DJANGO_EMAIL_HOST_PASSWORD in backend/.env, never stored here)
    smtp_host = models.CharField(max_length=253, blank=True, default="", validators=[validate_hostname])
    smtp_port = models.PositiveIntegerField(default=587, validators=[MinValueValidator(1), MaxValueValidator(65535)])
    smtp_username = models.CharField(max_length=254, blank=True, default="")
    smtp_from_name = models.CharField(max_length=60, blank=True, default="EduNova")

    # Security
    require_two_factor_for_staff = models.BooleanField(default=False, help_text="Not available yet (decision D6).")
    min_password_length = models.PositiveSmallIntegerField(default=8, validators=[MinValueValidator(8), MaxValueValidator(32)])
    session_timeout_minutes = models.PositiveIntegerField(choices=SessionTimeout.choices, default=SessionTimeout.HOURS_2)
    login_lockout_enabled = models.BooleanField(default=True)

    # Maintenance
    maintenance_mode = models.BooleanField(default=False)

    class Meta:
        verbose_name = "platform settings"
        verbose_name_plural = "platform settings"
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="platform_settings_singleton"),
            models.CheckConstraint(condition=Q(min_password_length__gte=8, min_password_length__lte=32),
                                   name="platform_settings_min_password_length_range"),
            models.CheckConstraint(condition=Q(default_pass_mark__gte=1, default_pass_mark__lte=100),
                                   name="platform_settings_pass_mark_range"),
            models.CheckConstraint(condition=Q(late_penalty_percent__lte=100), name="platform_settings_late_penalty_range"),
            models.CheckConstraint(condition=Q(smtp_port__gte=1, smtp_port__lte=65535), name="platform_settings_smtp_port_range"),
            models.CheckConstraint(condition=Q(session_timeout_minutes__in=[30, 120, 480, 43200]),
                                   name="platform_settings_session_timeout_valid"),
            models.CheckConstraint(condition=Q(require_two_factor_for_staff=False), name="platform_settings_two_factor_not_available"),
        ]

    def __str__(self):
        return "Platform settings"

    def save(self, *args, **kwargs):
        self.pk = 1  # always the single row
        if self._state.adding:
            # A fresh PlatformSettings() object saved while the row exists updates that row:
            # keep its creation time instead of writing NULL.
            existing = type(self).objects.filter(pk=1).values_list("created_at", flat=True).first()
            if existing is not None:
                self.created_at = existing
                self._state.adding = False
        self.allowed_email_domains = sorted({d.strip().lower() for d in (self.allowed_email_domains or []) if str(d).strip()})
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Platform settings cannot be deleted.")

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# --- Audit log ------------------------------------------------------------------------------------------------


class AppendOnlyError(Exception):
    """Raised when code tries to change or delete audit records."""


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnlyError("Audit records cannot be modified.")

    def delete(self):
        raise AppendOnlyError("Audit records cannot be deleted.")


class AuditLog(models.Model):
    """Append-only security/administration log (who, what, when, target, from where).

    Protection layers: no update/delete through the model or queryset; Django admin is
    read-only for everyone; the API is read-only and admin-only; and database triggers
    (migration core.0002) reject UPDATE and DELETE statements.

    The actor is stored as a snapshot (id/email/role), not a foreign key, so deleting or
    anonymising a user never has to modify audit rows. Write rows through apps.core.audit.audit(),
    which removes secrets from metadata.
    """

    class Action(models.TextChoices):
        LOGIN_SUCCEEDED = "auth.login_succeeded", "Login succeeded"
        LOGIN_FAILED = "auth.login_failed", "Login failed"
        LOGIN_BLOCKED = "auth.login_blocked", "Login blocked (locked, pending, suspended or maintenance)"
        ACCOUNT_LOCKED = "auth.account_locked", "Account locked after failed logins"
        LOGOUT = "auth.logout", "Logout"
        SESSION_EXPIRED = "auth.session_expired", "Session ended after inactivity"
        REGISTERED = "auth.registered", "Account registered"
        REGISTRATION_REFUSED = "auth.registration_refused", "Registration refused by platform settings"
        PASSWORD_CHANGED = "auth.password_changed", "Password changed"
        PASSWORD_RESET_REQUESTED = "auth.password_reset_requested", "Password reset code issued"
        PASSWORD_RESET_FAILED = "auth.password_reset_failed", "Password reset code rejected"
        PASSWORD_RESET_COMPLETED = "auth.password_reset_completed", "Password reset completed"
        SETTINGS_UPDATED = "settings.updated", "Platform settings updated"
        MAINTENANCE_ENABLED = "settings.maintenance_enabled", "Maintenance mode enabled"
        MAINTENANCE_DISABLED = "settings.maintenance_disabled", "Maintenance mode disabled"
        USER_CREATED = "admin.user_created", "User created by an administrator"
        USER_UPDATED = "admin.user_updated", "User updated by an administrator"
        USER_DELETED = "admin.user_deleted", "User deleted by an administrator"
        PRIVILEGES_CHANGED = "admin.privileges_changed", "Django staff/superuser privileges changed"
        USER_PASSWORD_SET = "admin.user_password_set", "Password set by an administrator"
        # Course management (Phase 6)
        COURSE_CREATED = "course.created", "Course created"
        COURSE_UPDATED = "course.updated", "Course details updated"
        COURSE_DELETED = "course.deleted", "Course deleted"
        COURSE_DUPLICATED = "course.duplicated", "Course duplicated"
        COURSE_SUBMITTED = "course.submitted", "Course submitted for review"
        COURSE_WITHDRAWN = "course.withdrawn", "Course withdrawn from review"
        COURSE_APPROVED = "course.approved", "Course approved and published"
        COURSE_REJECTED = "course.rejected", "Course changes requested"
        COURSE_UNPUBLISHED = "course.unpublished", "Course unpublished"
        COURSE_ARCHIVED = "course.archived", "Course archived"
        COURSE_RESTORED = "course.restored", "Course restored to draft"
        COURSE_THUMBNAIL_CHANGED = "course.thumbnail_changed", "Course thumbnail changed"
        CURRICULUM_CHANGED = "course.curriculum_changed", "Modules, lessons or materials changed"
        # Phase 7: enrollment (simulated purchases are recorded, never revenue)
        ENROLLMENT_CREATED = "learning.enrolled", "Student enrolled in a course"
        COURSE_COMPLETED = "learning.course_completed", "Student completed a course"
        # Phase 8: quiz authoring (attempts and results live in their own tables)
        QUIZ_CREATED = "quiz.created", "Quiz created"
        QUIZ_UPDATED = "quiz.updated", "Quiz settings or questions changed"
        QUIZ_DELETED = "quiz.deleted", "Quiz deleted"
        ASSIGNMENT_CREATED = "assignment.created", "Assignment created"
        ASSIGNMENT_UPDATED = "assignment.updated", "Assignment settings or rubric changed"
        ASSIGNMENT_DELETED = "assignment.deleted", "Assignment deleted"
        SUBMISSION_GRADED = "submission.graded", "Submission graded"
        SUBMISSION_RESUBMISSION_REQUESTED = "submission.resubmission_requested", "Resubmission requested"
        ANNOUNCEMENT_CREATED = "announcement.created", "Announcement published or scheduled"
        ANNOUNCEMENT_DELETED = "announcement.deleted", "Announcement deleted"
        QA_REMOVED = "qa.removed", "Q&A post removed by a moderator"
        # Phase 11: admin management
        USER_ANONYMISED = "admin.user_anonymised", "User anonymised by an administrator (has history)"
        USER_RESET_SENT = "admin.password_reset_sent", "Password reset code sent by an administrator"
        INSTRUCTOR_APPROVED = "admin.instructor_approved", "Instructor application approved"
        INSTRUCTOR_DECLINED = "admin.instructor_declined", "Instructor application declined"
        COURSE_FEATURED = "course.featured", "Course featured on / removed from the home page"
        CATEGORY_CREATED = "category.created", "Category created"
        CATEGORY_UPDATED = "category.updated", "Category updated"
        CATEGORY_DELETED = "category.deleted", "Category deleted"
        COURSE_MINOR_EDIT = "course.minor_edit", "Minor correction to a published course applied live"
        REVISION_SUBMITTED = "course.revision_submitted", "Changes to a published course submitted for review"
        REVISION_WITHDRAWN = "course.revision_withdrawn", "Changes to a published course withdrawn from review"
        REVISION_DISCARDED = "course.revision_discarded", "Changes to a published course discarded"
        REVISION_APPROVED = "course.revision_approved", "Changes to a published course approved and applied"
        REVISION_REJECTED = "course.revision_rejected", "Changes to a published course not approved"
        # Phase 12
        CERTIFICATE_ISSUED = "certificate.issued", "Certificate issued"
        CERTIFICATE_REVOKED = "certificate.revoked", "Certificate revoked"
        REVIEW_CREATED = "review.created", "Course review posted"
        REVIEW_UPDATED = "review.updated", "Course review edited"
        REVIEW_DELETED = "review.deleted", "Course review deleted"
        GRADE_OVERRIDE_SET = "gradebook.override_set", "Gradebook score overridden"
        GRADE_OVERRIDE_CLEARED = "gradebook.override_cleared", "Gradebook override cleared"
        REPORT_EXPORTED = "report.exported", "Report exported (CSV)"
        # Phase 14: self-service account actions and admin maintenance actions
        PROFILE_UPDATED = "account.profile_updated", "Profile details updated"
        AVATAR_CHANGED = "account.avatar_changed", "Profile photo changed"
        EMAIL_VERIFICATION_SENT = "auth.email_verification_sent", "Email confirmation link sent"
        EMAIL_VERIFIED = "auth.email_verified", "Email address confirmed"
        EMAIL_CHANGE_REQUESTED = "auth.email_change_requested", "Email change requested"
        EMAIL_CHANGED = "auth.email_changed", "Email address changed"
        ACCOUNT_DELETED = "auth.account_deleted", "Account deleted by its owner"
        TEST_EMAIL_SENT = "settings.test_email_sent", "Test email sent"
        CACHE_CLEARED = "settings.cache_cleared", "Cache cleared"
        BACKUP_CREATED = "settings.backup_created", "Database backup created"

    class Outcome(models.TextChoices):
        SUCCESS = "success", "Success"
        FAILURE = "failure", "Failure"

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    action = models.CharField(max_length=64, choices=Action.choices, db_index=True)
    outcome = models.CharField(max_length=10, choices=Outcome.choices, default=Outcome.SUCCESS)

    actor_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    actor_email = models.CharField(max_length=254, blank=True)
    actor_role = models.CharField(max_length=20, blank=True)

    target_type = models.CharField(max_length=50, blank=True)
    target_id = models.CharField(max_length=64, blank=True, db_index=True)
    target_repr = models.CharField(max_length=200, blank=True)

    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        ordering = ("-created_at", "-id")
        verbose_name = "audit record"
        verbose_name_plural = "audit log"
        indexes = [models.Index(fields=["target_type", "target_id"], name="audit_target_idx")]

    def __str__(self):
        who = self.actor_email or "anonymous"
        return f"{self.created_at:%Y-%m-%d %H:%M:%S} {self.action} by {who}"

    def save(self, *args, **kwargs):
        if self.pk is not None or kwargs.get("update_fields"):
            raise AppendOnlyError("Audit records cannot be modified.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError("Audit records cannot be deleted.")


# --- Site content -----------------------------------------------------------------------------------------------


class Testimonial(TimeStampedModel):
    """Home-page testimonials (Phase 4). Managed in Django admin; only published ones are public."""

    name = models.CharField(max_length=100)
    role_text = models.CharField(max_length=150, help_text="e.g. Computer Science Student, SIMAD University")
    text = models.TextField(max_length=600)
    rating = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(5)])
    is_published = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("order", "id")
        constraints = [
            models.CheckConstraint(condition=Q(rating__gte=1, rating__lte=5), name="testimonial_rating_range"),
            models.UniqueConstraint(fields=["name", "role_text"], name="testimonial_unique_author"),
        ]

    def __str__(self):
        return f"{self.name} ({self.rating}★)"
