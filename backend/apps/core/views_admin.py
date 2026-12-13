"""Administrator API (Phase 3): platform settings and the audit log. Mounted at /api/v1/admin/."""
import django_filters
from django.conf import settings
from django.db import connection, transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.generics import ListAPIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import mail, services_backup
from .audit import audit
from .images import process_image
from .models import AuditLog, PlatformSettings
from .permissions import IsPlatformAdmin
from .serializers import AuditLogSerializer, PlatformSettingsSerializer
from .services import clear_data_caches, record_settings_change

A = AuditLog.Action
LOGO_MAX_BYTES = 2 * 1024 * 1024
LOGO_MIN_SIZE = (32, 32)
LOGO_OUTPUT_WIDTH = 512

ADMIN_ONLY = [IsAuthenticated, IsPlatformAdmin]


class PlatformSettingsView(APIView):
    """GET / PATCH the platform settings. LMS administrators only; every change is audited."""

    permission_classes = ADMIN_ONLY

    @extend_schema(responses=PlatformSettingsSerializer)
    def get(self, request):
        return Response(PlatformSettingsSerializer(PlatformSettings.load()).data)

    @extend_schema(request=PlatformSettingsSerializer, responses=PlatformSettingsSerializer)
    def patch(self, request):
        before = PlatformSettings.load()
        instance = PlatformSettings.load()
        serializer = PlatformSettingsSerializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record_settings_change(request, before, instance, source="api")
        return Response(PlatformSettingsSerializer(instance).data)


class AuditLogFilter(django_filters.FilterSet):
    """Query parameters use camelCase like the JSON (query strings are not auto-converted)."""

    action = django_filters.MultipleChoiceFilter(choices=AuditLog.Action.choices)
    outcome = django_filters.ChoiceFilter(choices=AuditLog.Outcome.choices)
    actorId = django_filters.NumberFilter(field_name="actor_id")
    actorEmail = django_filters.CharFilter(field_name="actor_email", lookup_expr="iexact")
    actorRole = django_filters.CharFilter(field_name="actor_role")
    targetType = django_filters.CharFilter(field_name="target_type")
    targetId = django_filters.CharFilter(field_name="target_id")
    createdAfter = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")
    createdBefore = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="lte")

    class Meta:
        model = AuditLog
        fields = []


class AuditLogListView(ListAPIView):
    """Read-only, newest first, filterable. LMS administrators only (no create/update/delete exists)."""

    permission_classes = ADMIN_ONLY
    serializer_class = AuditLogSerializer
    queryset = AuditLog.objects.all()
    filterset_class = AuditLogFilter
    search_fields = ("actor_email", "target_repr", "ip_address")
    ordering_fields = ("created_at",)
    ordering = ("-created_at", "-id")


# --- Phase 14: logo, test email, cache, backups -------------------------------------------------------------------

class LogoView(APIView):
    """POST multipart {file}: validated, re-encoded logo (JPEG/PNG/WebP, never SVG) / DELETE. Audited as a settings change."""

    permission_classes = ADMIN_ONLY
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "profile_upload"

    def get_throttles(self):
        return super().get_throttles() if self.request.method == "POST" else []

    @extend_schema(operation_id="admin_settings_logo_upload",
                   request={"multipart/form-data": {"type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}},
                   responses=PlatformSettingsSerializer)
    def post(self, request):
        upload = request.FILES.get("file")
        if upload is None:
            raise serializers.ValidationError({"file": ["Choose an image to upload."]})
        image = process_image(upload, max_bytes=LOGO_MAX_BYTES, min_size=LOGO_MIN_SIZE, output_width=LOGO_OUTPUT_WIDTH, name="logo")
        with transaction.atomic():
            before = PlatformSettings.load()
            instance = PlatformSettings.load()
            old = instance.logo.name if instance.logo else None
            instance.logo.save(image.name, image, save=True)
            if old:
                storage = instance.logo.storage
                transaction.on_commit(lambda: storage.delete(old))
            record_settings_change(request, before, instance, source="api")
        return Response(PlatformSettingsSerializer(instance).data)

    @extend_schema(operation_id="admin_settings_logo_remove", responses=PlatformSettingsSerializer)
    def delete(self, request):
        with transaction.atomic():
            before = PlatformSettings.load()
            instance = PlatformSettings.load()
            if instance.logo:
                old, storage = instance.logo.name, instance.logo.storage
                instance.logo = ""
                instance.save()
                transaction.on_commit(lambda: storage.delete(old))
                record_settings_change(request, before, instance, source="api")
        return Response(PlatformSettingsSerializer(instance).data)


class TestEmailView(APIView):
    """POST: send a test email to the signed-in administrator (synchronously, so failures are reported)."""

    permission_classes = ADMIN_ONLY
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_email"

    @extend_schema(operation_id="admin_settings_test_email", request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        try:
            mode = mail.send_test_email(request.user)
        except mail.DeliveryFailed as exc:
            audit(A.TEST_EMAIL_SENT, request=request, target=request.user, outcome=AuditLog.Outcome.FAILURE,
                  metadata={"error": str(exc)})
            return Response({"detail": f"The test email could not be sent ({exc}). Check the SMTP host, port, "
                                       "username and the password in backend/.env.", "errors": {}}, status=502)
        audit(A.TEST_EMAIL_SENT, request=request, target=request.user, metadata={"mode": mode})
        detail = (f"Test email sent to {request.user.email}." if mode == "smtp" else
                  f"Development mode: the test email to {request.user.email} was written to the server log, not delivered.")
        return Response({"detail": detail, "mode": mode, "recipient": request.user.email})


class ClearCacheView(APIView):
    """POST: drop cached application data (platform settings). Rate limits and sign-in lockouts are kept."""

    permission_classes = ADMIN_ONLY
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_maintenance"

    @extend_schema(operation_id="admin_maintenance_clear_cache", request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        cleared = clear_data_caches()
        audit(A.CACHE_CLEARED, request=request, metadata={"cleared": cleared})
        return Response({"detail": "Cached settings were reloaded. Rate limits and sign-in lockouts are kept.",
                         "cleared": cleared})


class BackupView(APIView):
    """GET: the newest backups (name, size, time) / POST: create one now. Files are never downloadable."""

    permission_classes = ADMIN_ONLY
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_maintenance"

    def get_throttles(self):
        return super().get_throttles() if self.request.method == "POST" else []

    @extend_schema(operation_id="admin_maintenance_backups", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        backups = services_backup.list_backups()
        return Response({"available": connection.vendor == "sqlite", "keep": settings.BACKUP_KEEP,
                         "backups": backups[:5], "last": backups[0] if backups else None})

    @extend_schema(operation_id="admin_maintenance_backup_create", request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        try:
            backup = services_backup.create_backup()
        except services_backup.BackupUnavailable as exc:
            audit(A.BACKUP_CREATED, request=request, outcome=AuditLog.Outcome.FAILURE, metadata={"error": str(exc)})
            return Response({"detail": str(exc), "errors": {}}, status=409)
        audit(A.BACKUP_CREATED, request=request, metadata={"name": backup["name"], "size": backup["size"]})
        return Response({"detail": "Backup created.", "backup": backup}, status=201)
