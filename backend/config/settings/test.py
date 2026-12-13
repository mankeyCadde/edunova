"""Settings used by `python manage.py test` (selected automatically by manage.py)."""
from .base import *  # noqa: F401,F403

DEBUG = False
API_DOCS_ENABLED = True  # individual tests switch it off with override_settings

# Fast hashing in tests only; real environments use Argon2 (see base.py).
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
EMAIL_ASYNC = False  # so tests can read mail.outbox
IS_DEMO_DATABASE = True  # the test database is throwaway; seed_demo may run against it

# Uploaded/seeded files written during tests go to a fresh temporary folder, never to the real
# backend/media or backend/private_media.
import tempfile as _tempfile  # noqa: E402
from pathlib import Path as _Path  # noqa: E402

_TEST_FILES = _Path(_tempfile.mkdtemp(prefix="edunova-test-files-"))
MEDIA_ROOT = _TEST_FILES / "media" / "public"
PRIVATE_MEDIA_ROOT = _TEST_FILES / "private_media"
BACKUP_DIR = _TEST_FILES / "backups"
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

# Expected 404/405 responses in tests would otherwise flood the output.
LOGGING = {
    **LOGGING,  # noqa: F405
    # Expected 404/405 responses and deliberately rejected CSRF requests (auth tests).
    "loggers": {**LOGGING["loggers"], "django.request": {"level": "ERROR"}, "django.security.csrf": {"level": "ERROR"}},  # noqa: F405
}

# The whole suite runs from one address within minutes: the general per-IP/per-user limits (Phase 15)
# are raised here; apps/core/tests/test_security_headers.py checks them with the real rates.
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {  # noqa: F405
    **REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "anon": "100000/min", "user": "100000/min"}}  # noqa: F405
