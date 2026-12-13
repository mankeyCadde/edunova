"""Deployment checks (Phase 15), shown by `manage.py check --deploy`."""
from django.conf import settings
from django.core.checks import Tags, Warning, register

LOCMEM = "django.core.cache.backends.locmem.LocMemCache"


@register(Tags.security, deploy=True)
def shared_cache(app_configs, **kwargs):
    """Rate limits and login lockouts of unknown emails live in the cache. A per-process cache lets each
    server worker count separately, so N workers allow N times the limit (U17)."""
    if settings.CACHES["default"]["BACKEND"] == LOCMEM and not getattr(settings, "SINGLE_PROCESS_SERVER", False):
        return [Warning(
            "The cache is per process (LocMemCache): rate limits and lockouts are counted per server worker.",
            hint="Set DJANGO_CACHE_BACKEND to a shared cache (e.g. django.core.cache.backends.filebased.FileBasedCache "
                 "with DJANGO_CACHE_LOCATION=/var/tmp/edunova-cache), or DJANGO_SINGLE_PROCESS=True if the server runs "
                 "one worker process.",
            id="core.W001",
        )]
    return []


@register(Tags.security, deploy=True)
def content_security_policy(app_configs, **kwargs):
    if not getattr(settings, "CSP_ENABLED", True) or getattr(settings, "CSP_REPORT_ONLY", False):
        return [Warning("The Content-Security-Policy is off or report-only.",
                        hint="Unset DJANGO_CSP_ENABLED / DJANGO_CSP_REPORT_ONLY in production.", id="core.W002")]
    return []
