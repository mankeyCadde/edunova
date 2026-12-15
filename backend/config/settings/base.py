"""
Base settings shared by every environment (dev, test, prod).

Environment-specific files (dev.py, prod.py, test.py) import everything from
here and override only what differs. Secrets and host configuration come from
environment variables, loaded from backend/.env by python-dotenv.
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# backend/            <- BASE_DIR (manage.py lives here)
# backend/config/settings/base.py
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# The existing HTML/CSS/JS frontend is the repository root, one level above backend/.
FRONTEND_DIR = BASE_DIR.parent

load_dotenv(BASE_DIR / ".env")


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if required and not value:
        raise ImproperlyConfigured(f"Environment variable {name} is required (see backend/.env.example).")
    return value


def env_bool(name, default=False):
    return str(os.environ.get(name, str(default))).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


# --- Core ------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third party
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    # Project apps
    "apps.core",
    "apps.accounts",
    "apps.courses",
    "apps.learning",
    "apps.quizzes",
    "apps.assignments",
    "apps.communication",
    "apps.gradebook",
    "apps.analytics",
]

# Custom user model (email login, roles). Set before the first migration (Phase 1).
AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.core.security.SecurityHeadersMiddleware",  # CSP + Permissions-Policy (Phase 15)
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.accounts.middleware.ActiveAccountMiddleware",
    "apps.accounts.middleware.SessionIdleTimeoutMiddleware",
    "apps.core.middleware.MaintenanceModeMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# --- Database ----------------------------------------------------------------
# The first migration (Phase 1) was created only after AUTH_USER_MODEL was configured.
# SQLite under concurrent requests (Phase 7: the learning page writes progress while another request
# writes too): IMMEDIATE transactions take the write lock up front and *wait* (busy timeout) instead of
# failing with "database is locked" when a read transaction tries to upgrade to a write.
SQLITE_OPTIONS = {"transaction_mode": "IMMEDIATE", "timeout": 20}
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": env("DJANGO_DB_PATH", str(BASE_DIR / "db.sqlite3")),
        "OPTIONS": SQLITE_OPTIONS,
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Passwords -----------------------------------------------------------------
# Argon2id first; PBKDF2 kept so any older hashes can still be verified (and upgraded).
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    # Minimum length comes from PlatformSettings (8-32, default 8) since Phase 3.
    {"NAME": "apps.accounts.validators.PlatformMinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Internationalisation ----------------------------------------------------------
LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("so", "Somali")]
TIME_ZONE = env("DJANGO_TIME_ZONE", "Africa/Mogadishu")  # matches the admin settings default
USE_I18N = True
USE_TZ = True

# --- Static & media files -----------------------------------------------------------
# /static/ is only for Django admin and Swagger assets. The LMS frontend is served by
# apps.core.frontend (allowlist), never by the static or media machinery.
STATIC_URL = "/static/"
STATIC_ROOT = Path(env("DJANGO_STATIC_ROOT", str(BASE_DIR / "staticfiles")))
# Phase 15: `manage.py collect_frontend` copies only the allowlisted pages, CSS and JS here, for the web server.
FRONTEND_BUILD_DIR = Path(env("DJANGO_FRONTEND_BUILD_DIR", str(BASE_DIR / "frontend_build")))

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("DJANGO_MEDIA_ROOT", str(BASE_DIR / "media" / "public")))  # avatars, thumbnails, logo (public)
PRIVATE_MEDIA_ROOT = Path(env("DJANGO_PRIVATE_MEDIA_ROOT", str(BASE_DIR / "private_media")))  # submissions etc. Never URL-mapped
SERVE_PUBLIC_MEDIA = env_bool("DJANGO_SERVE_PUBLIC_MEDIA", True)  # prod.py turns this off (web server serves it)
BACKUP_DIR = Path(env("DJANGO_BACKUP_DIR", str(BASE_DIR / "backups")))  # never served
BACKUP_KEEP = int(env("DJANGO_BACKUP_KEEP", "10"))   # newest backups kept (Phase 14)
# Email confirmation links (Phase 14): signed, single-purpose, expire after this many hours.
EMAIL_CONFIRM_HOURS = 48

# Upload limits (per-request). Per-assignment limits are enforced in Phase 9.
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
FILE_UPLOAD_PERMISSIONS = 0o640

# --- Security headers (all environments) ----------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# Content-Security-Policy (Phase 15, apps/core/security.py). Report-only lets an operator trial a
# change without blocking anything; it is never the default.
CSP_ENABLED = env_bool("DJANGO_CSP_ENABLED", True)
CSP_REPORT_ONLY = env_bool("DJANGO_CSP_REPORT_ONLY", False)

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30  # "Remember me for 30 days" (login.html); unticked -> browser session
CSRF_COOKIE_HTTPONLY = False  # the frontend JS must read it to send X-CSRFToken
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "")
CSRF_FAILURE_VIEW = "apps.core.views.csrf_failure"  # JSON 403 for /api/ requests

# --- Authentication policy (Phase 2; PlatformSettings may override these from Phase 3) ---------
AUTH_LOCKOUT_THRESHOLD = 5   # failed logins in a row ...
AUTH_LOCKOUT_MINUTES = 15    # ... lock the account (or unknown email) for this long

# Throttle/lockout counters live in the cache. LocMemCache is per-process: fine for development
# and a single server process. With several workers use a shared cache, e.g. on one machine
# DJANGO_CACHE_BACKEND=django.core.cache.backends.filebased.FileBasedCache with
# DJANGO_CACHE_LOCATION=/var/tmp/edunova-cache (U17; checked by `check --deploy`).
CACHES = {"default": {
    "BACKEND": env("DJANGO_CACHE_BACKEND", "django.core.cache.backends.locmem.LocMemCache"),
    "LOCATION": env("DJANGO_CACHE_LOCATION", "edunova"),
}}

# --- Django REST Framework ---------------------------------------------------------------
REST_FRAMEWORK = {
    # JSON in camelCase (matches js/data.js); Python stays snake_case.
    "DEFAULT_RENDERER_CLASSES": [
        "djangorestframework_camel_case.render.CamelCaseJSONRenderer",
    ],
    "DEFAULT_PARSER_CLASSES": [
        "djangorestframework_camel_case.parser.CamelCaseJSONParser",
        "djangorestframework_camel_case.parser.CamelCaseFormParser",
        "djangorestframework_camel_case.parser.CamelCaseMultiPartParser",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.core.authentication.SessionAuthentication401",
    ],
    # Secure by default: every endpoint requires login unless it opts in to AllowAny.
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # Phase 15: every endpoint without its own (stricter) throttle gets a generous general limit:
    # per IP for visitors, per account for signed-in users. Views with throttle_classes replace these.
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    # Client IP for throttles and the audit log. 0 = use the connection address and IGNORE
    # X-Forwarded-For (a client can send any value). Behind N trusted reverse proxies set
    # DJANGO_NUM_PROXIES=N (U17, U118).
    "NUM_PROXIES": int(env("DJANGO_NUM_PROXIES", "0")),
    "DEFAULT_THROTTLE_RATES": {
        # Visitors share an IP behind campus/office NAT, so the general limits are generous (U119).
        "anon": env("DJANGO_THROTTLE_ANON", "600/min"),
        "user": env("DJANGO_THROTTLE_USER", "1200/min"),
        "login": "10/min",                 # per IP
        "login_email": "20/hour",          # per email (on top of the 5-failure lockout)
        "register": "5/hour",              # per IP
        "enroll": "30/hour",               # per user (Phase 7)
        "progress": "20/min",              # per user: learning-page heartbeats (every ~30 s)
        "quiz_start": "60/hour",           # per user: start/resume a quiz attempt (Phase 8)
        "quiz_answers": "120/min",         # per user: answer autosave while taking a quiz
        "assignment_upload": "120/hour",   # per user: files added to assignment drafts (Phase 9)
        "assignment_submit": "30/hour",    # per user: assignment submissions
        "announcement_create": "20/hour",  # per user: announcements published or scheduled (Phase 10)
        "qa_post": "30/hour",              # per user: Q&A questions and replies
        "message_send": "30/hour",         # per user: private messages
        "admin_email": "60/hour",          # per admin: users created with an invitation + reset codes sent (Phase 11)
        "reviews": "20/hour",              # per student: reviews posted (Phase 12)
        "certificate_verify": "30/minute",  # per IP: public certificate checks (Phase 12, no enumeration)
        "account_email": "5/hour",         # per user: email-change and confirmation links (Phase 14)
        "email_confirm": "30/hour",        # per IP: email confirmation links opened (Phase 14)
        "verify_resend": "10/hour",        # per IP: "send me a new confirmation link" without signing in (U127)
        "verify_resend_email": "5/hour",   # per email, on top of the one-email-per-2-minutes cooldown per account
        "profile_upload": "30/hour",       # per user: profile photos; per admin: logo uploads (Phase 14)
        "admin_maintenance": "20/hour",    # per admin: backups and cache clears (Phase 14)
        "password_reset": "20/hour",       # per IP, forgot + reset together
        "forgot_email_burst": "1/min",     # per email
        "forgot_email_sustained": "5/hour",  # per email
    },
    "JSON_UNDERSCOREIZE": {"no_underscore_before_number": True},
    # Decimals such as ratings are JSON numbers (the frontend does rating >= 4.5), not strings.
    "COERCE_DECIMAL_TO_STRING": False,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "EduNova LMS API",
    "DESCRIPTION": "REST API for the EduNova learning management system.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "CAMELIZE_NAMES": True,
    # Distinct names for choice sets that share a field name across models.
    "ENUM_NAME_OVERRIDES": {
        "CourseStatusEnum": "apps.courses.models.Course.Status",
        "AccountStatusEnum": "apps.accounts.models.User.Status",
        "AccountRoleEnum": "apps.accounts.models.User.Role",
        "CourseColorEnum": "apps.courses.models.COLOR_CHOICES",
        "QuestionTypeEnum": "apps.quizzes.models.Question.Type",
        "LessonTypeEnum": "apps.courses.models.Lesson.Type",
        "SubmissionTypeEnum": "apps.assignments.models.Assignment.SubmissionType",
        "NotificationTypeEnum": "apps.communication.models.Notification.Type",
        "AnnouncementPriorityEnum": "apps.communication.models.Announcement.Priority",
        "InterfaceLanguageEnum": "apps.accounts.models.UserPreferences.Language",  # same set as PlatformSettings
        "CourseLanguageEnum": "apps.courses.models.Course.Language",
    },
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.contrib.djangorestframework_camel_case.camelize_serializer_fields",
        "drf_spectacular.hooks.postprocess_schema_enums",
    ],
}

# Swagger UI / OpenAPI schema. Enabled in dev only by default.
API_DOCS_ENABLED = env_bool("API_DOCS_ENABLED", False)

# --- Demo data ---------------------------------------------------------------------------------------------
# True ONLY in config.settings.demo (and the throwaway test database). `seed_demo` refuses to run
# anywhere else, so demo users/courses can never be written into the real database.
IS_DEMO_DATABASE = False
REAL_DATABASE_PATH = BASE_DIR / "db.sqlite3"

# --- Email -----------------------------------------------------------------------------------
EMAIL_BACKEND = env("DJANGO_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
if EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend":
    # Phase 14: host/port/username/"From" name come from the settings page (password + TLS stay in .env).
    EMAIL_BACKEND = "apps.core.mail.SMTPBackend"
EMAIL_HOST = env("DJANGO_EMAIL_HOST", "localhost")
EMAIL_PORT = int(env("DJANGO_EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("DJANGO_EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("DJANGO_EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("DJANGO_EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = env("DJANGO_DEFAULT_FROM_EMAIL", "EduNova <no-reply@localhost>")
# U128: emails are sent inside the request by default. Background threads are opt-in (DJANGO_EMAIL_ASYNC=True)
# because some hosts (PythonAnywhere) never run them in web apps, which would silently drop reset codes and links.
EMAIL_ASYNC = env_bool("DJANGO_EMAIL_ASYNC", False)
EMAIL_TIMEOUT = int(env("DJANGO_EMAIL_TIMEOUT", "15"))  # seconds; an unreachable SMTP server must not hang a request
# Public address of the site, used for links in emails sent outside a request (announcements, reminders).
# Empty = emails contain no link. Example: https://lms.example.so
SITE_URL = env("DJANGO_SITE_URL", "")

# --- Logging -----------------------------------------------------------------------------------
def logging_config(root_level="INFO", app_level="INFO", log_file=""):
    """Console always; with DJANGO_LOG_FILE also a rotating file (10 MB × 5). Request bodies, cookies,
    passwords and tokens are never logged (Django's request logger records the path and the traceback
    only; email failures are logged without details, U76). The audit log (database) records who did what."""
    handlers = {"console": {"class": "logging.StreamHandler", "formatter": "simple"}}
    if log_file:
        handlers["file"] = {"class": "logging.handlers.RotatingFileHandler", "filename": log_file, "formatter": "simple",
                            "maxBytes": 10 * 1024 * 1024, "backupCount": 5, "encoding": "utf-8"}
    names = list(handlers)
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"simple": {"format": "{levelname} {asctime} {name}: {message}", "style": "{"}},
        "handlers": handlers,
        "root": {"handlers": names, "level": root_level},
        # Our own code (email failures, audit-write failures, backups) at INFO even when the root is quieter.
        "loggers": {
            "apps": {"handlers": names, "level": app_level, "propagate": False},
            # Django's own default config sets "django" to INFO; follow the chosen root level instead.
            "django": {"level": root_level, "propagate": True},
        },
    }


LOGGING = logging_config(env("DJANGO_LOG_LEVEL", "INFO"), env("DJANGO_APP_LOG_LEVEL", "INFO"), env("DJANGO_LOG_FILE", ""))

# Gradebook (Phase 13, §4.10): final grade = quiz weight × quiz mean + assignment weight × assignment mean
# (matches final() in instructor.js). Only used when both categories have scores.
GRADEBOOK_QUIZ_WEIGHT = 0.4
GRADEBOOK_ASSIGNMENT_WEIGHT = 0.6
