from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.core import frontend
from apps.core.services import get_platform_settings

from .models import InstructorProfile, User, UserPreferences, phone_validator
from .validators import FLOOR as PASSWORD_FLOOR

ROLE_LABELS = {"student": "Student", "instructor": "Instructor", "admin": "Administrator"}  # as in js/data.js


def normalized_email(value):
    return User.objects.normalize_email(value)


class UserSerializer(serializers.ModelSerializer):
    """The signed-in user. Field names mirror LMS.data.currentUser in js/data.js
    (name, email, role, color) plus what the dashboards and profile page need."""

    name = serializers.CharField(source="full_name", read_only=True)
    role_label = serializers.SerializerMethodField()
    color = serializers.CharField(source="avatar_color", read_only=True)
    avatar_url = serializers.SerializerMethodField()
    dashboard_url = serializers.SerializerMethodField()
    preferences = serializers.SerializerMethodField()
    instructor = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id", "email", "first_name", "last_name", "name", "role", "role_label", "status",
            "color", "avatar_url", "phone", "university", "program", "bio", "dashboard_url", "date_joined",
            "email_verified", "preferences", "instructor",
        )
        read_only_fields = ("id", "email", "role", "status", "date_joined", "email_verified")

    def get_preferences(self, user) -> dict | None:
        """Theme and language follow the account across devices (Phase 14); the rest: auth/me/preferences/."""
        prefs = UserPreferences.objects.filter(user=user).only("language", "theme").first()
        return {"language": prefs.language, "theme": prefs.theme} if prefs else None

    def get_instructor(self, user) -> dict | None:
        if user.role != User.Role.INSTRUCTOR:
            return None
        profile = InstructorProfile.objects.filter(user=user).first()
        return {f: getattr(profile, f) if profile else ("" if f != "years_experience" else None)
                for f in ("headline", "expertise", "years_experience")}

    def get_role_label(self, user) -> str:
        return ROLE_LABELS.get(user.role, user.role)

    def get_avatar_url(self, user) -> str | None:
        return user.avatar.url if user.avatar else None

    def get_dashboard_url(self, user) -> str:
        return frontend.ROLE_DASHBOARDS.get(user.role)


class StrictMixin:
    """Unknown fields are an error, not a silent no-op (a typo must never look like a saved change)."""

    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            unknown = sorted(set(data.keys()) - set(self.fields))
            if unknown:
                raise serializers.ValidationError({name: ["Unknown field."] for name in unknown})
        return super().to_internal_value(data)


class ProfileUpdateSerializer(StrictMixin, serializers.ModelSerializer):
    """PATCH auth/me/ — profile fields. Email changes go through auth/email/change/ (confirmation link);
    role and status are never editable by the user. Instructors may also send headline/expertise/yearsExperience."""

    headline = serializers.CharField(max_length=120, allow_blank=True, required=False)
    expertise = serializers.CharField(max_length=200, allow_blank=True, required=False)
    years_experience = serializers.IntegerField(min_value=0, max_value=70, allow_null=True, required=False)

    class Meta:
        model = User
        fields = ("first_name", "last_name", "phone", "university", "program", "bio", "headline", "expertise", "years_experience")
        extra_kwargs = {"first_name": {"min_length": 2}, "last_name": {"min_length": 2}}

    def validate(self, attrs):
        if self.instance.role != User.Role.INSTRUCTOR:
            extra = [f for f in ("headline", "expertise", "years_experience") if f in attrs]
            if extra:
                raise serializers.ValidationError({f: ["Only instructors have this field."] for f in extra})
        return attrs


class PreferencesSerializer(StrictMixin, serializers.ModelSerializer):
    """GET/PATCH auth/me/preferences/ (the Preferences and Notifications tabs of the profile page)."""

    class Meta:
        model = UserPreferences
        fields = ("language", "theme", "autoplay", "video_quality", "weekly_goal_hours", "notify_deadlines",
                  "notify_grades", "notify_announcements", "notify_qa_replies", "notify_recommendations")


class EmailChangeSerializer(StrictMixin, serializers.Serializer):
    new_email = serializers.EmailField(max_length=254)
    current_password = serializers.CharField(max_length=128, trim_whitespace=False)


class EmailConfirmSerializer(StrictMixin, serializers.Serializer):
    token = serializers.CharField(max_length=500)


class VerificationResendSerializer(StrictMixin, serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return normalized_email(value)


class DeleteAccountSerializer(StrictMixin, serializers.Serializer):
    current_password = serializers.CharField(max_length=128, trim_whitespace=False)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    # Same floor as every password the platform accepts (validators.FLOOR, U135): no account can have a shorter one.
    password = serializers.CharField(min_length=PASSWORD_FLOOR, max_length=128, trim_whitespace=False)
    remember = serializers.BooleanField(required=False, default=True)
    # Over-long values are not an error: safe_redirect_path() ignores them (falls back to the dashboard).
    next = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    # No role field (U129): the account's own role decides where a sign-in goes. Any "role" a client sends is ignored.

    def validate_email(self, value):
        return normalized_email(value)


class RegisterSerializer(serializers.Serializer):
    first_name = serializers.CharField(min_length=2, max_length=150)
    last_name = serializers.CharField(min_length=2, max_length=150)
    email = serializers.EmailField(max_length=254)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=20, validators=[phone_validator])
    password = serializers.CharField(max_length=128, trim_whitespace=False)
    password_confirm = serializers.CharField(max_length=128, trim_whitespace=False)
    role = serializers.ChoiceField(choices=[("student", "Student"), ("instructor", "Instructor")], default="student")
    accept_terms = serializers.BooleanField()

    def validate_email(self, value):
        value = normalized_email(value)
        # U127: while email verification is required (the default) a taken address gets the same answer as a new
        # one (services.register_user); only without verification would that be impossible, so say it plainly.
        if not get_platform_settings().require_email_verification and User.objects.filter(email=value).exists():
            raise serializers.ValidationError("An account with this email already exists. Try logging in instead.")
        return value

    def validate_accept_terms(self, value):
        if value is not True:
            raise serializers.ValidationError("You must accept the terms to continue.")
        return value

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        candidate = User(email=attrs["email"], first_name=attrs["first_name"], last_name=attrs["last_name"])
        validate_new_password(attrs["password"], candidate, field="password")
        return attrs


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(max_length=128, trim_whitespace=False)
    new_password = serializers.CharField(max_length=128, trim_whitespace=False)
    new_password_confirm = serializers.CharField(max_length=128, trim_whitespace=False)

    def validate_current_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Your current password is incorrect.")
        return value

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})
        if attrs["new_password"] == attrs["current_password"]:
            raise serializers.ValidationError({"new_password": "Choose a password you have not used here before."})
        validate_new_password(attrs["new_password"], self.context["request"].user, field="new_password")
        return attrs


class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return normalized_email(value)


class ResetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    code = serializers.RegexField(r"^\d{6}$", error_messages={"invalid": "Enter the 6-digit code from your email."})
    new_password = serializers.CharField(max_length=128, trim_whitespace=False)
    new_password_confirm = serializers.CharField(max_length=128, trim_whitespace=False)

    def validate_email(self, value):
        return normalized_email(value)

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})
        return attrs


def validate_new_password(password, user, field="password"):
    """Run Django's AUTH_PASSWORD_VALIDATORS and report failures as a DRF field error."""
    try:
        password_validation.validate_password(password, user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({field: list(exc.messages)})
