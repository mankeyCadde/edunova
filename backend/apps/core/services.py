"""Reading platform settings (Phase 3).

get_platform_settings() is called on hot paths (every request while checking maintenance
mode, every login), so the single row is cached. Saving the row clears the cache
(apps.core.signals). The cache is per process (LocMemCache, U17): other processes see a
change within CACHE_SECONDS.
"""
from django.core.cache import cache
from django.db import DatabaseError

from .models import AuditLog, PlatformSettings

CACHE_KEY = "core:platform_settings:v1"
CACHE_SECONDS = 30


def get_platform_settings() -> PlatformSettings:
    obj = cache.get(CACHE_KEY)
    if obj is None:
        try:
            obj = PlatformSettings.load()
        except DatabaseError:
            # Table not migrated yet (e.g. during `migrate`): fall back to the secure defaults.
            return PlatformSettings()
        cache.set(CACHE_KEY, obj, CACHE_SECONDS)
    return obj


def clear_platform_settings_cache():
    cache.delete(CACHE_KEY)


def clear_data_caches() -> list[str]:
    """"Clear cache" on the settings page (Phase 14): drop cached application data only. The same cache also
    holds rate-limit counters and lockouts for unknown emails; those are security state and are kept.
    LocMemCache is per process (U17): other server processes refresh within CACHE_SECONDS anyway."""
    clear_platform_settings_cache()
    return ["platform settings"]


# Fields that only exist as switches until their feature is built (never claim unenforced protection).
NOT_YET_AVAILABLE = {
    "require_two_factor_for_staff": "Two-factor authentication is not available yet (deferred, decision D6).",
}


def settings_diff(before: PlatformSettings, after: PlatformSettings) -> list[dict]:
    """[{"field", "from", "to"}] for every changed field. A list (field names as *values*) so the
    audit redaction of key names such as "min_password_length" does not hide harmless changes;
    this model holds no secrets (the SMTP password lives only in .env)."""
    changes = []
    for field in PlatformSettings._meta.concrete_fields:
        if field.name in ("id", "created_at", "updated_at"):
            continue
        old, new = getattr(before, field.attname), getattr(after, field.attname)
        if field.name == "logo":
            old, new = str(old or ""), str(new or "")
        if old != new:
            changes.append({"field": field.name, "from": old, "to": new})
    return changes


def record_settings_change(request, before, after, source):
    """Audit a settings save: one SETTINGS_UPDATED row (+ a maintenance on/off row when it flips)."""
    from .audit import audit  # local import: audit -> models only

    changes = settings_diff(before, after)
    if not changes:
        return
    audit(AuditLog.Action.SETTINGS_UPDATED, request=request, target=after,
          metadata={"changes": changes, "source": source})
    if before.maintenance_mode != after.maintenance_mode:
        action = AuditLog.Action.MAINTENANCE_ENABLED if after.maintenance_mode else AuditLog.Action.MAINTENANCE_DISABLED
        audit(action, request=request, target=after, metadata={"source": source})
