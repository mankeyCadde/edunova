"""Phase 0: settings safety. Production settings must refuse insecure configuration
and pass Django's deployment checklist; secrets come from the environment."""
import os
import secrets
import subprocess
import sys
import tempfile

from django.conf import settings
from django.test import SimpleTestCase

BACKEND = str(settings.BASE_DIR)


def run_manage(args, **env_overrides):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "API_DOCS"))}
    env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "manage.py", *args], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120
    )


GOOD_PROD_ENV = {
    "DJANGO_SETTINGS_MODULE": "config.settings.prod",
    "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
    "DJANGO_DEBUG": "False",
    "DJANGO_ALLOWED_HOSTS": "lms.example.com",
    # Phase 15: production with several workers needs a shared cache (deploy check core.W001 otherwise).
    "DJANGO_CACHE_BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
    "DJANGO_CACHE_LOCATION": os.path.join(tempfile.gettempdir(), "edunova-test-cache"),
}


class ProductionSettingsTests(SimpleTestCase):
    def test_prod_passes_deploy_checklist(self):
        result = run_manage(["check", "--deploy", "--fail-level", "WARNING"], **GOOD_PROD_ENV)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("no issues", result.stdout)

    def test_prod_with_hsts_preload_opt_in_also_passes_without_silencing(self):
        result = run_manage(
            ["shell", "-c", "from django.conf import settings; print(settings.SILENCED_SYSTEM_CHECKS, settings.SECURE_HSTS_PRELOAD)"],
            **GOOD_PROD_ENV, DJANGO_HSTS_PRELOAD="True",
        )
        # `shell` may print an auto-import banner first; the value is on the last line.
        self.assertEqual(result.stdout.strip().splitlines()[-1], "[] True", result.stdout + result.stderr)
        result = run_manage(["check", "--deploy", "--fail-level", "WARNING"], **GOOD_PROD_ENV, DJANGO_HSTS_PRELOAD="True")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_prod_refuses_insecure_secret_key(self):
        for key in ("change-me", "short", "django-insecure-" + "x" * 60):
            with self.subTest(key=key[:20]):
                result = run_manage(["check"], **{**GOOD_PROD_ENV, "DJANGO_SECRET_KEY": key})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("DJANGO_SECRET_KEY", result.stderr)

    def test_prod_refuses_debug(self):
        result = run_manage(["check"], **{**GOOD_PROD_ENV, "DJANGO_DEBUG": "True"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_DEBUG", result.stderr)

    def test_prod_requires_allowed_hosts(self):
        result = run_manage(["check"], **{**GOOD_PROD_ENV, "DJANGO_ALLOWED_HOSTS": ""})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_ALLOWED_HOSTS", result.stderr)


class BaseSettingsTests(SimpleTestCase):
    def test_argon2_is_the_primary_hasher_outside_tests(self):
        from config.settings import base

        self.assertEqual(base.PASSWORD_HASHERS[0], "django.contrib.auth.hashers.Argon2PasswordHasher")

    def test_secure_defaults(self):
        self.assertIn("rest_framework.permissions.IsAuthenticated", settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"])
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertEqual(settings.X_FRAME_OPTIONS, "DENY")
        self.assertTrue(settings.SECURE_CONTENT_TYPE_NOSNIFF)

    def test_private_storage_is_outside_the_frontend_and_public_media(self):
        from config.settings import base

        frontend = base.FRONTEND_DIR.resolve()
        for folder in (base.PRIVATE_MEDIA_ROOT, base.BACKUP_DIR, base.MEDIA_ROOT):
            # all real storage lives under backend/, which the frontend server never serves
            self.assertTrue(folder.resolve().is_relative_to(base.BASE_DIR.resolve()))
        self.assertFalse(base.PRIVATE_MEDIA_ROOT.resolve().is_relative_to(base.MEDIA_ROOT.resolve()))
        self.assertNotEqual(base.BASE_DIR.resolve(), frontend)

    def test_tests_never_write_into_the_real_file_folders(self):
        from config.settings import base

        for active, real in ((settings.MEDIA_ROOT, base.MEDIA_ROOT), (settings.PRIVATE_MEDIA_ROOT, base.PRIVATE_MEDIA_ROOT)):
            self.assertNotEqual(active.resolve(), real.resolve())
            self.assertFalse(active.resolve().is_relative_to(base.BASE_DIR.resolve()))

    def test_custom_user_model_is_configured(self):
        # Phase 1 rule: the custom User model is the one and only user model (set before the first migration).
        self.assertEqual(settings.AUTH_USER_MODEL, "accounts.User")
        # Phase 3: core's first migration depends on nothing from accounts (core never imports later apps).
        migration = (settings.BASE_DIR / "apps" / "core" / "migrations" / "0001_initial.py").read_text()
        self.assertNotIn("accounts", migration)
