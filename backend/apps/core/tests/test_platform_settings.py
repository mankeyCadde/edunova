"""Phase 3: platform settings — secure defaults, validation, permissions, auditing and effect."""
import json

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.services import SESSION_LAST_ACTIVITY
from apps.accounts.tests.test_auth_api import PASSWORD, BrowserClient
from apps.core.models import AuditLog, PlatformSettings
from apps.core.services import get_platform_settings

User = get_user_model()
SETTINGS_URL = "/api/v1/admin/settings/"


class SettingsTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.student = User.objects.create_user("student@edunova.so", PASSWORD, first_name="Abdirahman", last_name="Ali")
        self.instructor = User.objects.create_user("amina@edunova.so", PASSWORD, role=User.Role.INSTRUCTOR)
        self.admin = User.objects.create_user("khadar@edunova.so", PASSWORD, role=User.Role.ADMIN)
        User.objects.update(email_verified=True)  # fixture users are existing, confirmed accounts (U127)
        for u in (self.student, self.instructor, self.admin,):
            u.refresh_from_db()  # the in-memory objects too (a later .save() must not undo it)

    def client_for(self, user):
        client = BrowserClient()
        self.assertEqual(client.login_api(user.email).status_code, 200)
        return client

    def patch_settings(self, client, data):
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
        return client.patch(SETTINGS_URL, json.dumps(data), content_type="application/json", headers=headers)

    def set(self, **values):
        ps = PlatformSettings.load()
        for k, v in values.items():
            setattr(ps, k, v)
        ps.save()


class DefaultsAndIntegrityTests(SettingsTestCase):
    def test_migration_created_one_row_with_secure_defaults(self):
        self.assertEqual(PlatformSettings.objects.count(), 1)
        ps = PlatformSettings.objects.get()
        self.assertEqual(ps.pk, 1)
        self.assertEqual(
            (ps.instructor_approval_required, ps.course_approval_required, ps.login_lockout_enabled,
             ps.min_password_length, ps.session_timeout_minutes, ps.maintenance_mode),
            (True, True, True, 8, 120, False),
        )
        # Email verification is required by default since U127 (migration 0013); 2FA (not built) defaults to OFF.
        self.assertTrue(ps.require_email_verification)
        self.assertFalse(ps.require_two_factor_for_staff)
        self.assertEqual(ps.allowed_email_domains, [])

    def test_singleton(self):
        PlatformSettings(site_name="Other").save()  # save() always targets pk=1
        self.assertEqual(PlatformSettings.objects.count(), 1)
        self.assertEqual(PlatformSettings.objects.get().site_name, "Other")
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlatformSettings.objects.bulk_create([PlatformSettings(pk=2)])
        with self.assertRaises(ValidationError):
            PlatformSettings.load().delete()
        self.assertEqual(PlatformSettings.objects.count(), 1)

    def test_database_rejects_insecure_or_invalid_values(self):
        for values in ({"min_password_length": 6}, {"min_password_length": 33}, {"require_two_factor_for_staff": True},
                       {"session_timeout_minutes": 45},
                       {"default_pass_mark": 0}, {"late_penalty_percent": 101}, {"smtp_port": 0}):
            with self.subTest(values=values), self.assertRaises(IntegrityError), transaction.atomic():
                PlatformSettings.objects.filter(pk=1).update(**values)

    def test_cache_is_cleared_on_save(self):
        self.assertEqual(get_platform_settings().site_name, "EduNova")
        self.set(site_name="EduNova Somalia")
        self.assertEqual(get_platform_settings().site_name, "EduNova Somalia")


class SettingsApiPermissionTests(SettingsTestCase):
    def test_anonymous_gets_401(self):
        client = BrowserClient()
        client.boot()
        self.assertEqual(client.get(SETTINGS_URL).status_code, 401)
        self.assertEqual(self.patch_settings(client, {"siteName": "Hacked"}).status_code, 401)

    def test_students_and_instructors_get_403_and_change_nothing(self):
        for user in (self.student, self.instructor):
            with self.subTest(role=user.role):
                client = self.client_for(user)
                self.assertEqual(client.get(SETTINGS_URL).status_code, 403)
                self.assertEqual(self.patch_settings(client, {"maintenanceMode": True, "siteName": "Hacked"}).status_code, 403)
        ps = PlatformSettings.load()
        self.assertEqual((ps.site_name, ps.maintenance_mode), ("EduNova", False))
        self.assertFalse(AuditLog.objects.filter(action=AuditLog.Action.SETTINGS_UPDATED).exists())

    def test_django_flags_do_not_grant_lms_admin_rights(self):
        """A Django superuser is an LMS admin only because its role is admin (U12)."""
        superuser = User.objects.create_superuser("root@edunova.so", PASSWORD)
        self.assertEqual(self.client_for(superuser).get(SETTINGS_URL).status_code, 200)
        student_client = self.client_for(self.student)
        self.assertFalse(self.student.is_staff)
        self.assertEqual(student_client.get(SETTINGS_URL).status_code, 403)

    def test_lms_admin_can_read_and_update(self):
        client = self.client_for(self.admin)
        body = client.get(SETTINGS_URL).json()
        self.assertEqual(body["siteName"], "EduNova")
        self.assertIn("smtpPasswordConfigured", body)
        response = self.patch_settings(client, {"siteName": "EduNova SO", "minPasswordLength": 10})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual((response.json()["siteName"], response.json()["minPasswordLength"]), ("EduNova SO", 10))

    def test_only_get_and_patch_exist(self):
        client = self.client_for(self.admin)
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
        for method in ("post", "put", "delete"):
            with self.subTest(method=method):
                self.assertEqual(getattr(client, method)(SETTINGS_URL, "{}", content_type="application/json",
                                                         headers=headers).status_code, 405)
        self.assertEqual(PlatformSettings.objects.count(), 1)

    def test_patch_requires_csrf(self):
        client = self.client_for(self.admin)
        response = client.patch(SETTINGS_URL, json.dumps({"siteName": "X"}), content_type="application/json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(PlatformSettings.load().site_name, "EduNova")


class SettingsValidationTests(SettingsTestCase):
    def setUp(self):
        super().setUp()
        self.client = self.client_for(self.admin)

    def test_invalid_values_are_rejected_with_field_errors(self):
        cases = [
            ({"minPasswordLength": 6}, "minPasswordLength"),
            ({"minPasswordLength": 33}, "minPasswordLength"),
            ({"sessionTimeoutMinutes": 45}, "sessionTimeoutMinutes"),
            ({"defaultPassMark": 0}, "defaultPassMark"),
            ({"latePenaltyPercent": 150}, "latePenaltyPercent"),
            ({"smtpPort": 70000}, "smtpPort"),
            ({"smtpHost": "not a host!"}, "smtpHost"),
            ({"supportEmail": "nope"}, "supportEmail"),
            ({"timezone": "Mars/Base"}, "timezone"),
            ({"seoDescription": "x" * 161}, "seoDescription"),
            ({"allowedEmailDomains": ["not a domain"]}, "allowedEmailDomains"),
            ({"allowedEmailDomains": [f"d{i}.so" for i in range(21)]}, "allowedEmailDomains"),
            ({"requireTwoFactorForStaff": True}, "requireTwoFactorForStaff"),
        ]
        for data, field in cases:
            with self.subTest(field=field):
                response = self.patch_settings(self.client, data)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn(field, response.json()["errors"])
        self.assertEqual(PlatformSettings.load().min_password_length, 8)

    def test_unknown_fields_are_rejected_not_ignored(self):
        response = self.patch_settings(self.client, {"siteNmae": "Typo", "maintenanceMode": True})
        self.assertEqual(response.status_code, 400)
        self.assertIn("siteNmae", response.json()["errors"])
        self.assertFalse(PlatformSettings.load().maintenance_mode)  # nothing applied

    def test_every_field_round_trips_through_get_and_patch(self):
        """What GET returns can be PATCHed back unchanged (camelCase names convert both ways)."""
        body = self.client.get(SETTINGS_URL).json()
        writable = {k: v for k, v in body.items() if k not in ("logoUrl", "smtpPasswordConfigured", "createdAt", "updatedAt")}
        response = self.patch_settings(self.client, writable)
        self.assertEqual(response.status_code, 200, response.content)

    def test_domains_are_normalised(self):
        response = self.patch_settings(self.client, {"allowedEmailDomains": ["SIMAD.edu.so", "@mail.so", "mail.so", " "]})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["allowedEmailDomains"], ["mail.so", "simad.edu.so"])

    def test_smtp_password_is_never_accepted_or_returned(self):
        response = self.patch_settings(self.client, {"smtpPassword": "S3cret-Smtp-Pass", "siteName": "Changed"})
        self.assertEqual(response.status_code, 400)
        self.assertIn(".env", response.json()["errors"]["smtpPassword"][0])
        self.assertEqual(PlatformSettings.load().site_name, "EduNova")  # nothing saved
        dump = json.dumps(self.client.get(SETTINGS_URL).json())
        self.assertNotIn("S3cret-Smtp-Pass", dump)
        self.assertNotIn("smtpPassword\"", dump)
        self.assertFalse(any("password" in f.name and "smtp" in f.name for f in PlatformSettings._meta.fields))


class SettingsAuditTests(SettingsTestCase):
    def test_every_change_is_audited_with_old_and_new_values(self):
        client = self.client_for(self.admin)
        self.patch_settings(client, {"minPasswordLength": 12, "siteName": "EduNova SO"})
        record = AuditLog.objects.get(action=AuditLog.Action.SETTINGS_UPDATED)
        self.assertEqual((record.actor_email, record.actor_role), (self.admin.email, "admin"))
        self.assertEqual((record.target_type, record.target_id), ("core.platformsettings", "1"))
        changes = {c["field"]: (c["from"], c["to"]) for c in record.metadata["changes"]}
        self.assertEqual(changes, {"min_password_length": (8, 12), "site_name": ("EduNova", "EduNova SO")})
        self.assertEqual(record.metadata["source"], "api")

    def test_no_op_patch_writes_no_record_and_maintenance_toggle_is_flagged(self):
        client = self.client_for(self.admin)
        self.patch_settings(client, {"siteName": "EduNova"})
        self.assertFalse(AuditLog.objects.filter(action=AuditLog.Action.SETTINGS_UPDATED).exists())
        self.patch_settings(client, {"maintenanceMode": True})
        self.patch_settings(client, {"maintenanceMode": False})
        self.assertEqual(AuditLog.objects.filter(action=AuditLog.Action.MAINTENANCE_ENABLED).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action=AuditLog.Action.MAINTENANCE_DISABLED).count(), 1)

    def test_django_admin_changes_are_audited_and_settings_cannot_be_deleted(self):
        root = User.objects.create_superuser("root@edunova.so", PASSWORD)
        self.client.force_login(root)
        page = self.client.get("/django-admin/core/platformsettings/1/change/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="require_two_factor_for_staff"')  # read-only: not available yet
        ps = PlatformSettings.load()
        form = {
            "site_name": "EduNova Admin", "support_email": ps.support_email, "default_language": "en",
            "timezone": ps.timezone, "seo_description": ps.seo_description,
            "allow_student_signups": "on", "instructor_approval_required": "on", "allowed_email_domains": "[]",
            "course_approval_required": "on", "auto_issue_certificates": "on", "default_pass_mark": 70,
            "late_penalty_percent": 10, "qa_enabled": "on", "smtp_host": "", "smtp_port": 587, "smtp_username": "",
            "smtp_from_name": "EduNova", "min_password_length": 8, "session_timeout_minutes": 120,
            "login_lockout_enabled": "on",
        }
        response = self.client.post("/django-admin/core/platformsettings/1/change/", form)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["adminform"].form.errors)
        record = AuditLog.objects.get(action=AuditLog.Action.SETTINGS_UPDATED)
        self.assertEqual(record.metadata["source"], "django-admin")
        self.assertEqual(self.client.get("/django-admin/core/platformsettings/1/delete/").status_code, 403)
        self.assertEqual(self.client.get("/django-admin/core/platformsettings/add/").status_code, 403)


class SettingsEffectTests(SettingsTestCase):
    """Each setting actually changes behaviour."""

    def register(self, **overrides):
        data = {"firstName": "Fartun", "lastName": "Mohamud", "email": "fartun@mail.so", "password": PASSWORD,
                "passwordConfirm": PASSWORD, "role": "student", "acceptTerms": True}
        data.update(overrides)
        cache.clear()
        client = BrowserClient()
        client.boot()
        return client.api("post", "/register/", data)

    def test_min_password_length(self):
        self.set(min_password_length=16)
        response = self.register(password="Str0ng-Pass!xy", passwordConfirm="Str0ng-Pass!xy")  # 14 chars
        self.assertEqual(response.status_code, 400)
        self.assertIn("16", " ".join(response.json()["errors"]["password"]))
        self.assertEqual(self.register(password="Str0ng-Passw0rd!xy", passwordConfirm="Str0ng-Passw0rd!xy").status_code, 201)

    def test_student_signups_closed_is_refused_and_audited(self):
        self.set(allow_student_signups=False)
        response = self.register()
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(email="fartun@mail.so").exists())
        refused = AuditLog.objects.get(action=AuditLog.Action.REGISTRATION_REFUSED)  # committed, not rolled back
        self.assertEqual(refused.metadata, {"reason": "signups_closed", "role": "student", "email_domain": "mail.so"})
        self.assertEqual(self.register(role="instructor", email="teacher@mail.so").status_code, 201)

    def test_allowed_email_domains(self):
        self.set(allowed_email_domains=["simad.edu.so"])
        self.assertEqual(self.register(email="fartun@gmail.com").status_code, 400)
        self.assertEqual(self.register(email="fartun@SIMAD.edu.so").status_code, 201)

    def test_instructor_approval_can_be_turned_off(self):
        self.set(instructor_approval_required=False)
        response = self.register(role="instructor", email="teacher@mail.so")
        self.assertEqual(response.status_code, 201)
        # Active at once, but (U127) the email must still be confirmed before the first sign-in.
        self.assertEqual((response.json()["redirectTo"], response.json()["user"]), ("/login.html", None))
        self.assertEqual(User.objects.get(email="teacher@mail.so").status, "active")
        self.set(require_email_verification=False)
        response = self.register(role="instructor", email="teacher2@mail.so")
        self.assertEqual(response.json()["redirectTo"], "/instructor/dashboard.html")

    def test_lockout_can_be_turned_off(self):
        self.set(login_lockout_enabled=False)
        for _ in range(6):
            BrowserClient().login_api(self.student.email, "Wrong-Passw0rd!")
        cache.clear()  # IP rate limit is a separate protection
        self.assertEqual(BrowserClient().login_api(self.student.email).status_code, 200)

    def test_inactivity_timeout_applies_to_non_remembered_sessions(self):
        self.set(session_timeout_minutes=30)
        short = BrowserClient()
        short.login_api(self.student.email, remember=False)
        remembered = BrowserClient()
        remembered.login_api(self.instructor.email, remember=True)
        for client in (short, remembered):
            session = client.session
            session[SESSION_LAST_ACTIVITY] = int(timezone.now().timestamp()) - 31 * 60
            session.save()
        self.assertEqual(short.get("/api/v1/auth/me/").status_code, 401)
        self.assertEqual(remembered.get("/api/v1/auth/me/").status_code, 200)
        expired = AuditLog.objects.get(action=AuditLog.Action.SESSION_EXPIRED)
        self.assertEqual((expired.actor_email, expired.metadata["timeout_minutes"]), (self.student.email, 30))

    def test_recent_activity_keeps_session_alive(self):
        self.set(session_timeout_minutes=30)
        client = BrowserClient()
        client.login_api(self.student.email, remember=False)
        session = client.session
        session[SESSION_LAST_ACTIVITY] = int(timezone.now().timestamp()) - 29 * 60
        session.save()
        self.assertEqual(client.get("/api/v1/auth/me/").status_code, 200)


class MaintenanceModeTests(SettingsTestCase):
    def setUp(self):
        super().setUp()
        self.student_client = self.client_for(self.student)
        self.admin_client = self.client_for(self.admin)
        self.set(maintenance_mode=True)

    def test_non_admins_are_blocked_and_logged_out(self):
        api = self.student_client.get("/api/v1/auth/me/")
        self.assertEqual(api.status_code, 503)
        self.assertEqual(api["Retry-After"], "3600")
        self.assertIn("maintenance", api.json()["detail"])
        self.set(maintenance_mode=False)
        self.assertEqual(self.student_client.get("/api/v1/auth/me/").status_code, 401)  # was logged out

    def test_pages_show_the_maintenance_page_in_the_existing_design(self):
        page = BrowserClient().get("/courses.html")
        self.assertEqual(page.status_code, 503)
        html = page.content.decode()
        self.assertIn("Down for maintenance", html)
        self.assertIn('class="error-page"', html)  # same layout/classes as 404.html
        self.assertIn('<base href="/">', html)
        self.assertNotIn("study break", html)
        self.assertNotIn('href="index.html"', html)

    def test_admins_keep_working_and_can_switch_it_off(self):
        self.assertEqual(self.admin_client.get("/api/v1/auth/me/").status_code, 200)
        self.assertEqual(self.admin_client.get("/admin/settings.html").status_code, 200)
        self.assertEqual(self.patch_settings(self.admin_client, {"maintenanceMode": False}).status_code, 200)
        self.assertEqual(BrowserClient().get("/courses.html").status_code, 200)

    def test_login_page_and_assets_stay_available_but_non_admin_login_is_refused(self):
        anon = BrowserClient()
        for url in ("/login.html", "/css/style.css", "/js/main.js", "/api/v1/health/", "/api/v1/auth/session/"):
            with self.subTest(url=url):
                self.assertEqual(anon.get(url).status_code, 200)
        refused = BrowserClient().login_api(self.instructor.email)
        self.assertEqual(refused.status_code, 503)
        blocked = AuditLog.objects.filter(action=AuditLog.Action.LOGIN_BLOCKED).latest("created_at")
        self.assertEqual(blocked.metadata["reason"], "maintenance")
        self.assertEqual(BrowserClient().login_api(self.admin.email).status_code, 200)

    def test_registration_and_password_reset_are_closed(self):
        client = BrowserClient()
        client.boot()
        self.assertEqual(client.api("post", "/register/", {"email": "x@mail.so"}).status_code, 503)
        self.assertEqual(client.api("post", "/password/forgot/", {"email": self.student.email}).status_code, 503)
