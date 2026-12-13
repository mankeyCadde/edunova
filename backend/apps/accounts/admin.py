from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm
from django.contrib.auth.forms import UserChangeForm as DjangoUserChangeForm

from django.db import transaction
from django.http import HttpResponseRedirect

from apps.core.audit import audit
from apps.core.models import AuditLog

from .models import InstructorProfile, PasswordResetCode, User, UserPreferences
from .services import instructor_application_decided

# Changed fields are recorded by NAME only, never by value ("password" appears as a name when set).
AUDIT_IGNORED_FIELDS = {"last_login", "date_joined", "updated_at", "created_at"}
PASSWORD_FORM_FIELDS = {"password", "password1", "password2", "usable_password"}


class NormalizedEmailMixin:
    """Lower-case the email *before* uniqueness validation, so "A@x.so" is reported as a
    duplicate of "a@x.so" in the form instead of failing later at the database."""

    def clean_email(self):
        return User.objects.normalize_email(self.cleaned_data.get("email"))


class UserCreationForm(NormalizedEmailMixin, AdminUserCreationForm):
    class Meta:
        model = User
        fields = ("email", "first_name", "last_name", "role", "status")


class UserChangeForm(NormalizedEmailMixin, DjangoUserChangeForm):
    class Meta:
        model = User
        fields = "__all__"


class UserPreferencesInline(admin.StackedInline):
    model = UserPreferences
    can_delete = False
    extra = 0
    max_num = 1


class InstructorProfileInline(admin.StackedInline):
    model = InstructorProfile
    fk_name = "user"
    can_delete = False
    extra = 0
    max_num = 1
    autocomplete_fields = ("approved_by",)


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    inlines = (UserPreferencesInline, InstructorProfileInline)

    list_display = ("email", "full_name", "role", "status", "is_superuser", "date_joined", "last_login")
    list_filter = ("role", "status", "is_superuser", "email_verified")
    search_fields = ("email", "first_name", "last_name", "phone")
    ordering = ("-date_joined",)
    readonly_fields = ("is_active", "last_login", "date_joined", "last_seen_at", "session_version", "deleted_at")
    # Only superusers may grant or remove Django privileges (U12).
    PRIVILEGE_FIELDS = ("is_staff", "is_superuser", "groups", "user_permissions")

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("first_name", "last_name", "phone", "university", "program", "bio",
                                "avatar", "avatar_color")}),
        ("LMS role & status", {
            "fields": ("role", "status", "email_verified"),
            "description": "Role 'admin' gives access to the LMS admin pages only. "
                           "The active flag follows the status automatically.",
        }),
        ("Django back-office privileges", {
            "classes": ("collapse",),
            "fields": ("is_staff", "is_superuser", "is_active", "groups", "user_permissions"),
            "description": "Separate from the LMS role and never granted automatically. "
                           "Staff = can log in to /django-admin/ (requires role 'admin'); "
                           "superuser = every Django permission (requires staff). Only superusers can change these.",
        }),
        ("Security", {"fields": ("failed_login_count", "locked_until", "session_version", "deleted_at")}),
        ("Dates", {"fields": ("last_login", "last_seen_at", "date_joined")}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("email", "first_name", "last_name", "role", "status", "usable_password", "password1", "password2"),
        }),
    )

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            fields += [f for f in self.PRIVILEGE_FIELDS if f not in fields]
        return fields

    def get_inlines(self, request, obj):
        if obj is None:
            return ()  # related rows are created by signals after the user is saved
        if obj.role != User.Role.INSTRUCTOR:
            return (UserPreferencesInline,)
        return self.inlines

    # --- Audit (Phase 3) ---------------------------------------------------------------------------
    def save_model(self, request, obj, form, change):
        before = User.objects.filter(pk=obj.pk).values("is_staff", "is_superuser").first() if change else None
        was = User.objects.filter(pk=obj.pk).values_list("status", flat=True).first() if change else None
        super().save_model(request, obj, form, change)
        if was == User.Status.PENDING and obj.role == User.Role.INSTRUCTOR and obj.status != was:
            # Pending -> active approves the application; pending -> suspended declines it (Phase 11 adds the
            # dedicated approve/decline screens with a reason).
            approved = obj.status == User.Status.ACTIVE
            transaction.on_commit(lambda: instructor_application_decided.send(
                sender=User, user=obj, approved=approved, by=request.user, reason=""))
        changed_data = set(form.changed_data or [])
        changed = {f for f in changed_data if f not in AUDIT_IGNORED_FIELDS | PASSWORD_FORM_FIELDS}
        if changed_data & {"password", "password1"}:
            changed.add("password")  # the field name only
        audit(AuditLog.Action.USER_UPDATED if change else AuditLog.Action.USER_CREATED,
              request=request, target=obj,
              metadata={"fields": sorted(changed), "role": obj.role, "status": obj.status, "source": "django-admin"})
        after = {"is_staff": obj.is_staff, "is_superuser": obj.is_superuser}
        if (before or {"is_staff": False, "is_superuser": False}) != after:
            audit(AuditLog.Action.PRIVILEGES_CHANGED, request=request, target=obj,
                  metadata={"from": before or {"is_staff": False, "is_superuser": False}, "to": after,
                            "source": "django-admin"})

    def delete_model(self, request, obj):
        snapshot = {"target": obj, "metadata": {"role": obj.role, "status": obj.status, "source": "django-admin"}}
        super().delete_model(request, obj)
        audit(AuditLog.Action.USER_DELETED, request=request, target_type="accounts.user",
              target_id=str(snapshot["target"].pk or ""), target_repr=str(snapshot["target"]),
              metadata=snapshot["metadata"])

    def delete_queryset(self, request, queryset):
        rows = [(u.pk, str(u), u.role, u.status) for u in queryset]
        super().delete_queryset(request, queryset)
        for pk, label, role, status in rows:
            audit(AuditLog.Action.USER_DELETED, request=request, target_type="accounts.user", target_id=str(pk),
                  target_repr=label, metadata={"role": role, "status": status, "source": "django-admin bulk"})

    def user_change_password(self, request, id, form_url=""):
        response = super().user_change_password(request, id, form_url)
        if request.method == "POST" and isinstance(response, HttpResponseRedirect):  # form accepted
            target = User.objects.filter(pk=id).first()
            audit(AuditLog.Action.USER_PASSWORD_SET, request=request, target=target,
                  target_type="accounts.user", target_id=str(id),
                  metadata={"source": "django-admin", "all_sessions_ended": True})
        return response


@admin.register(PasswordResetCode)
class PasswordResetCodeAdmin(admin.ModelAdmin):
    """Read-only audit view. The code hash is never displayed."""

    list_display = ("user", "created_at", "expires_at", "attempts", "used_at", "invalidated_at")
    list_filter = ("used_at", "invalidated_at")
    search_fields = ("user__email",)
    fields = ("user", "created_at", "expires_at", "attempts", "used_at", "invalidated_at")
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
