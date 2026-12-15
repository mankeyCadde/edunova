"""
Accounts (Phase 1) — BACKEND_PROGRESS.md §4.2.

User logs in with email (no username).

Three separate privilege levels (U12, BACKEND_PROGRESS.md §2.4 "Privilege model"):

  * LMS administrator  = role "admin" (+ status "active"). Grants the LMS admin pages/API only.
  * Django staff       = is_staff. Grants login to /django-admin/. Never automatic: granted
                         explicitly (createsuperuser, or a superuser in Django admin).
  * Django superuser   = is_superuser. All Django model permissions. Never automatic.

DB check constraints enforce: is_superuser -> is_staff -> role "admin"
(so a student or instructor can never hold Django privileges), and
is_active == (status == "active"); email is stored lower-case.

`session_version` is mixed into the session auth hash. Bumping it logs the user
out of every session immediately (used on suspension, password reset, role change,
account deletion — wired up in Phases 2, 11, 14).
"""
import uuid
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.core.models import TimeStampedModel

from .managers import UserManager

# Same palette and hash as LMS.colorFor() in js/main.js, so avatars keep their colours.
AVATAR_PALETTE = ["#2563EB", "#4F46E5", "#0D9488", "#E11D48", "#D97706",
                  "#7C3AED", "#0284C7", "#334155", "#059669", "#EA580C"]

phone_validator = RegexValidator(r"^\+?[0-9\s]{7,16}$", "Enter a valid phone number, e.g. +252 61 234 5678.")
hex_color_validator = RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Enter a colour like #2563EB.")


def color_for(name: str) -> str:
    h = 0
    for ch in name:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return AVATAR_PALETTE[h % len(AVATAR_PALETTE)]


def avatar_upload_to(instance, filename):
    """Random file name: never trust or expose the uploaded name."""
    ext = Path(filename).suffix.lower()[:5] or ".img"
    return f"avatars/{uuid.uuid4().hex}{ext}"


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "student", "Student"
        INSTRUCTOR = "instructor", "Instructor"
        ADMIN = "admin", "Admin"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        PENDING = "pending", "Pending"
        SUSPENDED = "suspended", "Suspended"

    username = None
    email = models.EmailField("email address", unique=True)

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT, db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE, db_index=True)

    phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    avatar = models.ImageField(upload_to=avatar_upload_to, blank=True)
    avatar_color = models.CharField(max_length=7, blank=True, validators=[hex_color_validator])
    bio = models.CharField(max_length=300, blank=True)
    university = models.CharField(max_length=150, blank=True)
    program = models.CharField(max_length=150, blank=True)

    email_verified = models.BooleanField(default=False)
    # When email_verified last changed (either way). Confirmation links issued before this moment are void (U134),
    # so an old link can't re-confirm an address that an administrator has un-confirmed. Set by save().
    email_verified_changed_at = models.DateTimeField(null=True, blank=True, editable=False)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    # Brute-force protection (used from Phase 2)
    failed_login_count = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    # Session invalidation (see module docstring)
    session_version = models.PositiveIntegerField(default=0)

    # Anonymised accounts (§4.12, Phase 14)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]  # asked by `createsuperuser`

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"
        constraints = [
            models.CheckConstraint(condition=Q(role__in=["student", "instructor", "admin"]), name="user_role_valid"),
            models.CheckConstraint(condition=Q(status__in=["active", "pending", "suspended"]), name="user_status_valid"),
            models.CheckConstraint(condition=Q(email=Lower("email")), name="user_email_lowercase"),
            # Django privileges are never implied by the LMS role, but require it (U12).
            models.CheckConstraint(condition=Q(is_staff=False) | Q(role="admin"), name="user_staff_requires_admin_role"),
            models.CheckConstraint(condition=Q(is_superuser=False) | Q(is_staff=True), name="user_superuser_requires_staff"),
            models.CheckConstraint(
                condition=(Q(status="active", is_active=True) | (~Q(status="active") & Q(is_active=False))),
                name="user_active_iff_status_active",
            ),
        ]

    def __str__(self):
        return self.email

    # --- Derived state ------------------------------------------------------------------
    SYNCED_FIELDS = ("email", "is_staff", "is_superuser", "is_active", "avatar_color")

    def _sync_derived_fields(self):
        self.email = type(self).objects.normalize_email(self.email)
        # Privileges can only be *removed* automatically, never granted (U12).
        if self.role != self.Role.ADMIN:
            self.is_staff = False
        if not self.is_staff:
            self.is_superuser = False
        self.is_active = self.status == self.Status.ACTIVE
        if not self.avatar_color:
            self.avatar_color = color_for(self.get_full_name() or self.email)

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        instance._loaded_email_verified = instance.__dict__.get("email_verified")  # None when deferred
        return instance

    def _track_email_verified(self, update_fields):
        """Stamp email_verified_changed_at when a save changes email_verified (U134). Queryset .update() bypasses
        this; application code never changes email_verified that way."""
        if update_fields is not None and "email_verified" not in update_fields:
            return update_fields
        loaded = getattr(self, "_loaded_email_verified", None)
        if self._state.adding or loaded is None or loaded == self.email_verified:
            return update_fields
        self.email_verified_changed_at = timezone.now()
        self._loaded_email_verified = self.email_verified
        return None if update_fields is None else set(update_fields) | {"email_verified_changed_at"}

    def save(self, *args, **kwargs):
        self._sync_derived_fields()
        update_fields = self._track_email_verified(kwargs.get("update_fields"))
        if update_fields is not None:
            # Keep derived columns consistent even on partial saves.
            kwargs["update_fields"] = set(update_fields) | set(self.SYNCED_FIELDS)
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        self.email = type(self).objects.normalize_email(self.email)

    # --- Convenience ----------------------------------------------------------------------
    @property
    def full_name(self):
        return self.get_full_name() or self.email

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    @property
    def is_instructor(self):
        return self.role == self.Role.INSTRUCTOR

    @property
    def is_platform_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def is_locked(self):
        return bool(self.locked_until and self.locked_until > timezone.now())

    # --- Session invalidation (U11) ------------------------------------------------------------
    # django.contrib.auth (login(), get_user(), update_session_auth_hash()) only calls the two
    # PUBLIC methods below, looked up by name on the user model. We override both and use our
    # own helper, instead of overriding Django's private _get_session_auth_hash().
    SESSION_HASH_SALT = "edunova.accounts.User.session_auth_hash"

    def _session_hash(self, secret=None):
        """HMAC over password hash + session_version: changing either invalidates sessions."""
        value = f"{self.password}:{self.session_version}"
        return salted_hmac(self.SESSION_HASH_SALT, value, secret=secret, algorithm="sha256").hexdigest()

    def get_session_auth_hash(self):
        return self._session_hash()

    def get_session_auth_fallback_hash(self):
        # Keeps sessions valid during SECRET_KEY rotation (settings.SECRET_KEY_FALLBACKS).
        for fallback_secret in settings.SECRET_KEY_FALLBACKS:
            yield self._session_hash(secret=fallback_secret)

    def bump_session_version(self):
        """Log this user out everywhere (atomic increment)."""
        type(self).objects.filter(pk=self.pk).update(session_version=F("session_version") + 1)
        self.refresh_from_db(fields=["session_version"])


class InstructorProfile(TimeStampedModel):
    """Extra data for instructors (created automatically when a user becomes an instructor)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="instructor_profile")
    headline = models.CharField(max_length=120, blank=True, help_text="e.g. Senior Software Engineer")
    expertise = models.CharField(max_length=200, blank=True)
    years_experience = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(70)])
    application_note = models.TextField(blank=True, max_length=2000)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="approved_instructors"
    )

    def __str__(self):
        return f"Instructor profile: {self.user}"


class UserPreferences(TimeStampedModel):
    """Per-user settings from student/profile.html (created automatically for every user)."""

    class Language(models.TextChoices):
        ENGLISH = "en", "English"
        SOMALI = "so", "Somali"

    class Theme(models.TextChoices):
        LIGHT = "light", "Light"
        DARK = "dark", "Dark"

    class VideoQuality(models.TextChoices):
        AUTO = "auto", "Auto"
        P1080 = "1080p", "1080p"
        P720 = "720p", "720p"
        P480 = "480p", "480p (data saver)"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="preferences")
    language = models.CharField(max_length=2, choices=Language.choices, default=Language.ENGLISH)
    theme = models.CharField(max_length=5, choices=Theme.choices, default=Theme.LIGHT)
    autoplay = models.BooleanField(default=True)
    video_quality = models.CharField(max_length=5, choices=VideoQuality.choices, default=VideoQuality.AUTO)
    weekly_goal_hours = models.PositiveSmallIntegerField(
        default=10, validators=[MinValueValidator(1), MaxValueValidator(60)]
    )
    # Notification toggles (defaults match the switches in student/profile.html)
    notify_deadlines = models.BooleanField(default=True)
    notify_grades = models.BooleanField(default=True)
    notify_announcements = models.BooleanField(default=True)
    notify_qa_replies = models.BooleanField(default=False)
    notify_recommendations = models.BooleanField(default=False)

    class Meta:
        verbose_name = "user preferences"
        verbose_name_plural = "user preferences"
        constraints = [
            models.CheckConstraint(
                condition=Q(weekly_goal_hours__gte=1, weekly_goal_hours__lte=60), name="prefs_weekly_goal_range"
            ),
            models.CheckConstraint(condition=Q(language__in=["en", "so"]), name="prefs_language_valid"),
            models.CheckConstraint(condition=Q(theme__in=["light", "dark"]), name="prefs_theme_valid"),
            models.CheckConstraint(
                condition=Q(video_quality__in=["auto", "1080p", "720p", "480p"]), name="prefs_video_quality_valid"
            ),
        ]

    def __str__(self):
        return f"Preferences: {self.user}"


class PasswordResetCode(models.Model):
    """A 6-digit reset code, stored only as an HMAC (§2.4). Issuing/verification logic: Phase 2."""

    MAX_ATTEMPTS = 5
    LIFETIME_MINUTES = 15

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reset_codes")
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "used_at", "invalidated_at"], name="reset_code_lookup_idx")]
        constraints = [
            # A code ends exactly one way: used OR invalidated, never both.
            models.CheckConstraint(
                condition=Q(used_at__isnull=True) | Q(invalidated_at__isnull=True), name="reset_code_single_outcome"
            ),
            models.CheckConstraint(condition=Q(expires_at__gt=F("created_at")), name="reset_code_expires_after_creation"),
        ]

    def __str__(self):
        return f"Reset code for {self.user} (created {self.created_at:%Y-%m-%d %H:%M})"

    @staticmethod
    def hash_code(user_id: int, code: str) -> str:
        return salted_hmac("edunova.accounts.PasswordResetCode", f"{user_id}:{code}", algorithm="sha256").hexdigest()

    def matches(self, code: str) -> bool:
        return constant_time_compare(self.code_hash, self.hash_code(self.user_id, code))

    @property
    def is_usable(self) -> bool:
        return (
            self.used_at is None
            and self.invalidated_at is None
            and self.attempts < self.MAX_ATTEMPTS
            and self.expires_at > timezone.now()
        )
