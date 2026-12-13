"""Production settings. Refuses to start with an insecure configuration."""
from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import SECRET_KEY, env, env_bool, env_list, logging_config

DEBUG = False
# API docs in production need their own switch (U120): the development flag API_DOCS_ENABLED (often True in a
# copied development .env) is ignored here. The Swagger page loads its code from a CDN; keep it off.
API_DOCS_ENABLED = env_bool("DJANGO_PROD_API_DOCS", False)
SERVE_PUBLIC_MEDIA = env_bool("DJANGO_SERVE_PUBLIC_MEDIA", False)  # the web server serves backend/media/public

if env_bool("DJANGO_DEBUG", False):
    raise ImproperlyConfigured("DJANGO_DEBUG must be False in production.")
if len(SECRET_KEY) < 50 or SECRET_KEY.startswith("django-insecure") or "change-me" in SECRET_KEY:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY is missing or insecure (need 50+ random characters).")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must be set in production.")

# HTTPS everywhere.
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", "31536000"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = env_bool("DJANGO_HSTS_PRELOAD", False)
# Browser HSTS preloading is a hard-to-reverse commitment for the whole domain, so it is
# opt-in (DJANGO_HSTS_PRELOAD=True). While it is off, its reminder warning is silenced
# deliberately; every other deployment check stays active.
SILENCED_SYSTEM_CHECKS = [] if SECURE_HSTS_PRELOAD else ["security.W021"]

# One server worker process may keep the per-process cache (see core.W001 / U17).
SINGLE_PROCESS_SERVER = env_bool("DJANGO_SINGLE_PROCESS", False)

# Production: Django and libraries at WARNING (errors with tracebacks, security events such as
# DisallowedHost), our own code at INFO. DJANGO_LOG_FILE adds a rotating file.
LOGGING = logging_config(env("DJANGO_LOG_LEVEL", "WARNING"), env("DJANGO_APP_LOG_LEVEL", "INFO"), env("DJANGO_LOG_FILE", ""))
