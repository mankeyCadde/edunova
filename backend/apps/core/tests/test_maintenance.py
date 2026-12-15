"""Phase 14: logo upload, test email, clear cache, SQLite backups (+ command), settings taking effect."""
import importlib
import io
import os
import sqlite3
import stat
from pathlib import Path

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase, override_settings
from PIL import Image

from apps.accounts.tests.test_auth_api import PASSWORD, AuthTestCase, BrowserClient, User
from apps.core import mail as core_mail
from apps.core import services_backup
from apps.core.models import AuditLog, PlatformSettings
from apps.core.services import CACHE_KEY, get_platform_settings

A = AuditLog.Action
ADMIN = "/api/v1/admin"


def png(size=(200, 80), mode="RGBA"):
    buf = io.BytesIO()
    Image.new(mode, size, (37, 99, 235, 255)).save(buf, format="PNG")
    return SimpleUploadedFile("logo.png", buf.getvalue(), content_type="image/png")


class MaintenanceMixin:
    def setUp(self):
        AuthTestCase.setUp(self)  # same accounts as the auth tests
        self.admin_client = BrowserClient()
        self.admin_client.login_api(self.lms_admin.email)
        for p in services_backup.backup_dir().glob("*"):
            p.unlink()

    def call(self, client, method, path, data=None, **kw):
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
        if "files" in kw:
            return getattr(client, method)(f"{ADMIN}{path}", kw["files"], headers=headers)
        return getattr(client, method)(f"{ADMIN}{path}", data, content_type="application/json", headers=headers)

    def student_client(self):
        client = BrowserClient()
        client.login_api(self.student.email)
        return client


class MaintenanceTestCase(MaintenanceMixin, AuthTestCase):
    pass


class BackupTests(MaintenanceMixin, TransactionTestCase):
    """TransactionTestCase: a backup runs in autocommit like a real request (inside a test transaction it can't).
    Its end-of-test flush must empty the append-only audit log, so only that cleanup lifts the triggers
    (and puts them back); the migration-created settings row is restored for each test."""

    serialized_rollback = True

    def _fixture_teardown(self):
        triggers = importlib.import_module("apps.core.migrations.0002_settings_row_and_audit_protection")
        with connection.cursor() as cursor:
            for sql in triggers.SQLITE_DOWN:
                cursor.execute(sql)
        try:
            super()._fixture_teardown()
        finally:
            with connection.cursor() as cursor:
                for sql in triggers.SQLITE_UP:
                    cursor.execute(sql)

    def test_backup_is_restorable_with_the_same_row_counts(self):
        response = self.call(self.admin_client, "post", "/maintenance/backups/")
        self.assertEqual(response.status_code, 201, response.content)
        name = response.json()["backup"]["name"]
        path = services_backup.backup_dir() / name
        self.assertRegex(name, r"^edunova-\d{8}-\d{6}\.sqlite3$")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(path.parent).st_mode), 0o700)
        restored = sqlite3.connect(path)
        try:
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            counts = {t: restored.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                      for t in ("accounts_user", "core_platformsettings", "core_auditlog")}
        finally:
            restored.close()
        self.assertEqual(counts["accounts_user"], User.objects.count())
        self.assertEqual(counts["core_platformsettings"], 1)
        self.assertGreater(counts["core_auditlog"], 0)
        listing = self.admin_client.get(f"{ADMIN}/maintenance/backups/").json()
        self.assertEqual((listing["available"], listing["last"]["name"]), (True, name))
        self.assertEqual(AuditLog.objects.filter(action=A.BACKUP_CREATED).count(), 1)
        self.assertFalse(list(path.parent.glob("*.part")))

    @override_settings(BACKUP_KEEP=2)
    def test_only_the_newest_backups_are_kept(self):
        for _ in range(3):
            self.assertEqual(self.call(self.admin_client, "post", "/maintenance/backups/").status_code, 201)
        self.assertEqual(len(services_backup.list_backups()), 2)

    def test_command(self):
        out = io.StringIO()
        call_command("backup_database", stdout=out)
        self.assertIn("Backup created", out.getvalue())
        self.assertEqual(len(services_backup.list_backups()), 1)

    def test_backups_are_never_served_and_need_an_admin(self):
        self.call(self.admin_client, "post", "/maintenance/backups/")
        name = services_backup.list_backups()[0]["name"]
        for url in (f"/backups/{name}", f"/media/../backups/{name}", f"/media/{name}"):
            self.assertIn(self.client.get(url).status_code, (400, 404), url)  # never served
        student = self.student_client()
        self.assertEqual(self.call(student, "post", "/maintenance/backups/").status_code, 403)
        self.assertEqual(student.get(f"{ADMIN}/maintenance/backups/").status_code, 403)


class TestEmailTests(MaintenanceTestCase):
    def test_sends_to_the_admin_and_says_where_it_went(self):
        mail.outbox.clear()
        response = self.call(self.admin_client, "post", "/settings/test-email/")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["mode"], "development")  # tests use the in-memory backend
        self.assertEqual(mail.outbox[-1].to, [self.lms_admin.email])
        self.assertEqual(AuditLog.objects.filter(action=A.TEST_EMAIL_SENT, outcome="success").count(), 1)

    @override_settings(EMAIL_BACKEND="apps.core.mail.SMTPBackend")
    def test_smtp_failure_is_reported_without_secrets(self):
        PlatformSettings.objects.filter(pk=1).update(smtp_host="127.0.0.1", smtp_port=9)  # nothing listens there
        cache.delete(CACHE_KEY)
        response = self.call(self.admin_client, "post", "/settings/test-email/")
        self.assertEqual(response.status_code, 502)
        self.assertIn("could not be sent", response.json()["detail"])
        self.assertEqual(AuditLog.objects.filter(action=A.TEST_EMAIL_SENT, outcome="failure").count(), 1)

    def test_smtp_backend_uses_the_settings_page_values(self):
        PlatformSettings.objects.filter(pk=1).update(smtp_host="smtp.example.so", smtp_port=2525,
                                                     smtp_username="mailer@example.so", smtp_from_name="EduNova Team")
        cache.delete(CACHE_KEY)
        backend = core_mail.SMTPBackend()
        self.assertEqual((backend.host, backend.port, backend.username), ("smtp.example.so", 2525, "mailer@example.so"))
        self.assertEqual(backend.password, settings.EMAIL_HOST_PASSWORD)  # the password only ever comes from .env

    def test_admins_only(self):
        self.assertEqual(self.call(self.student_client(), "post", "/settings/test-email/").status_code, 403)


class CacheTests(MaintenanceTestCase):
    def test_clears_cached_settings_but_keeps_rate_limits(self):
        get_platform_settings()
        cache.set("throttle_login_1.2.3.4", [1, 2, 3])
        response = self.call(self.admin_client, "post", "/maintenance/clear-cache/")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(cache.get(CACHE_KEY))
        self.assertEqual(cache.get("throttle_login_1.2.3.4"), [1, 2, 3])
        self.assertEqual(AuditLog.objects.filter(action=A.CACHE_CLEARED).count(), 1)
        self.assertEqual(self.call(self.student_client(), "post", "/maintenance/clear-cache/").status_code, 403)


class LogoAndBrandingTests(MaintenanceTestCase):
    def test_logo_upload_shows_in_the_session_branding_and_can_be_removed(self):
        response = self.call(self.admin_client, "post", "/settings/logo/", files={"file": png()})
        self.assertEqual(response.status_code, 200, response.content)
        url = response.json()["logoUrl"]
        self.assertRegex(url, r"^/media/branding/logo.*\.png$")
        self.assertEqual(BrowserClient().get("/api/v1/auth/session/").json()["site"]["logoUrl"], url)
        change = AuditLog.objects.filter(action=A.SETTINGS_UPDATED).latest("id").metadata["changes"]
        self.assertEqual([c["field"] for c in change], ["logo"])
        path = Path(PlatformSettings.load().logo.path)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(self.admin_client, "delete", "/settings/logo/")
        self.assertIsNone(response.json()["logoUrl"])
        self.assertFalse(path.exists())

    def test_svg_and_non_images_are_refused_and_admins_only(self):
        svg = SimpleUploadedFile("logo.svg", b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', content_type="image/svg+xml")
        self.assertEqual(self.call(self.admin_client, "post", "/settings/logo/", files={"file": svg}).status_code, 400)
        self.assertEqual(self.call(self.student_client(), "post", "/settings/logo/", files={"file": png()}).status_code, 403)
        self.assertFalse(PlatformSettings.load().logo)

    def test_name_and_default_language_take_effect_for_visitors(self):
        self.call(self.admin_client, "patch", "/settings/", {"siteName": "EduNova Somalia", "defaultLanguage": "so"})
        site = BrowserClient().get("/api/v1/auth/session/").json()["site"]
        self.assertEqual((site["name"], site["defaultLanguage"]), ("EduNova Somalia", "so"))

    def test_email_verification_can_now_be_switched_on_and_takes_effect(self):
        User.objects.filter(pk=self.student.pk).update(email_verified=False)
        response = self.call(self.admin_client, "patch", "/settings/", {"requireEmailVerification": False})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(BrowserClient().login_api(self.student.email, PASSWORD).status_code, 200)  # off: not blocked
        response = self.call(self.admin_client, "patch", "/settings/", {"requireEmailVerification": True})
        self.assertEqual(response.status_code, 200, response.content)
        blocked = BrowserClient().login_api(self.student.email, PASSWORD)
        self.assertEqual(blocked.status_code, 403)
