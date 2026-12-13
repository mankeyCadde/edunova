from django.conf import settings as django_settings
from rest_framework import serializers

from .models import DOMAIN_RE, AuditLog, PlatformSettings
from .services import NOT_YET_AVAILABLE


class PlatformSettingsSerializer(serializers.ModelSerializer):
    allowed_email_domains = serializers.ListField(
        child=serializers.CharField(max_length=253, allow_blank=True), allow_empty=True, max_length=20, required=False,
    )
    logo_url = serializers.SerializerMethodField()
    smtp_password_configured = serializers.SerializerMethodField()

    class Meta:
        model = PlatformSettings
        exclude = ("id", "logo")
        read_only_fields = ("created_at", "updated_at")

    def get_logo_url(self, obj) -> str | None:
        return obj.logo.url if obj.logo else None

    def get_smtp_password_configured(self, obj) -> bool:
        # Only *whether* a password exists in backend/.env; the value is never exposed.
        return bool(django_settings.EMAIL_HOST_PASSWORD)

    def validate_allowed_email_domains(self, value):
        domains = sorted({d.strip().lower().lstrip("@") for d in value if d and d.strip()})
        bad = [d for d in domains if not DOMAIN_RE.match(d)]
        if bad:
            raise serializers.ValidationError(f"Not a valid domain: {', '.join(bad)} (e.g. simad.edu.so).")
        return domains

    def to_internal_value(self, data):
        # Unknown fields are an error, not a silent no-op (a typo must never look like a saved change).
        if hasattr(data, "keys"):
            unknown = sorted(set(data.keys()) - set(self.fields))
            if unknown:
                raise serializers.ValidationError({
                    name: ["The SMTP password is set in backend/.env on the server and cannot be changed here."]
                    if "password" in name else ["Unknown setting."] for name in unknown
                })
        return super().to_internal_value(data)

    def validate(self, attrs):
        errors = {field: message for field, message in NOT_YET_AVAILABLE.items() if attrs.get(field) is True}
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = ("id", "created_at", "action", "outcome", "actor_id", "actor_email", "actor_role",
                  "target_type", "target_id", "target_repr", "ip_address", "user_agent", "metadata")
        read_only_fields = fields
