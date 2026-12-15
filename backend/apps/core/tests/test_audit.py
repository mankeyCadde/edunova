"""Phase 3: audit log — who/what/when/target, append-only protection, permissions,
and the guarantee that secrets never reach audit records."""
import json
import re
from urllib.parse import unquote

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import DatabaseError, connection, transaction
from django.test import TestCase

from apps.accounts.models import PasswordResetCode
from apps.accounts.tests.test_auth_api import NEW_PASSWORD, PASSWORD, BrowserClient
from apps.core.audit import REDACTED, audit, is_sensitive_key, sanitize
from apps.core.models import AppendOnlyError, AuditLog

User = get_user_model()
A = AuditLog.Action
AUDIT_URL = "/api/v1/admin/audit-log/"


class AuditHelperTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("amina@edunova.so", PASSWORD, role=User.Role.INSTRUCTOR)

    def test_records_who_what_when_target_and_where(self):
        from django.test import RequestFactory

        request = RequestFactory().post("/x", REMOTE_ADDR="10.1.2.3", HTTP_USER_AGENT="Mozilla/5.0 Test")
        request.user = self.user
        record = audit(A.PASSWORD_CHANGED, request=request, target=self.user, metadata={"reason": "test"})
        self.assertIsNotNone(record.created_at)
        self.assertEqual((record.action, record.outcome), ("auth.password_changed", "success"))
        self.assertEqual((record.actor_id, record.actor_email, record.actor_role), (self.user.pk, self.user.email, "instructor"))
        self.assertEqual((record.target_type, record.target_id, record.target_repr), ("accounts.user", str(self.user.pk), self.user.email))
        self.assertEqual((record.ip_address, record.user_agent), ("10.1.2.3", "Mozilla/5.0 Test"))

    def test_sensitive_keys_are_redacted_at_any_depth(self):
        clean = sanitize({
            "password": "p", "newPassword": "p", "password_confirm": "p", "reset_code": "123456", "code": "1",
            "csrfToken": "t", "csrftoken": "t", "sessionid": "s", "session_key": "s", "api_key": "k",
            "Authorization": "Bearer x", "secret": "s", "otp": "1", "code_hash": "h", "cookies": "c",
            "nested": {"deeper": [{"token": "t", "ok": 1}]},
            "reason": "wrong_password", "failed_attempts": 3, "role": "student", "email_domain": "mail.so",
        })
        for key in ("password", "newPassword", "password_confirm", "reset_code", "code", "csrfToken", "csrftoken",
                    "sessionid", "session_key", "api_key", "Authorization", "secret", "otp", "code_hash", "cookies"):
            with self.subTest(key=key):
                self.assertEqual(clean[key], REDACTED)
        self.assertEqual(clean["nested"]["deeper"][0], {"token": REDACTED, "ok": 1})
        self.assertEqual((clean["reason"], clean["failed_attempts"], clean["role"]), ("wrong_password", 3, "student"))
        self.assertFalse(is_sensitive_key("session_timeout_minutes"))  # not over-redacted
        self.assertFalse(is_sensitive_key("passed"))

    def test_sizes_are_capped(self):
        clean = sanitize({"text": "x" * 5000, "items": list(range(500)), "a": {"b": {"c": {"d": {"e": {"f": 1}}}}}})
        self.assertEqual(len(clean["text"]), 500)
        self.assertEqual(len(clean["items"]), 50)
        self.assertEqual(clean["a"]["b"]["c"]["d"]["e"], "[TRUNCATED]")
        record = audit(A.SETTINGS_UPDATED, metadata={f"k{i}": "y" * 400 for i in range(40)})
        self.assertEqual(record.metadata, {"_truncated": True})

    def test_failure_to_audit_never_breaks_the_caller(self):
        with self.assertLogs("apps.core.audit", level="ERROR"):
            self.assertIsNone(audit("not.a.real.action"))
        self.assertEqual(AuditLog.objects.count(), 0)


class AppendOnlyTests(TestCase):
    def setUp(self):
        self.record = audit(A.LOGOUT, metadata={"reason": "test"})

    def test_model_and_queryset_refuse_changes(self):
        self.record.action = A.LOGIN_SUCCEEDED
        with self.assertRaises(AppendOnlyError):
            self.record.save()
        with self.assertRaises(AppendOnlyError):
            self.record.delete()
        with self.assertRaises(AppendOnlyError):
            AuditLog.objects.filter(pk=self.record.pk).update(action=A.LOGIN_SUCCEEDED)
        with self.assertRaises(AppendOnlyError):
            AuditLog.objects.all().delete()
        self.assertEqual(AuditLog.objects.get().action, A.LOGOUT)

    def test_database_triggers_refuse_raw_sql(self):
        table = AuditLog._meta.db_table
        for sql in (f"UPDATE {table} SET action='x' WHERE id=%s", f"DELETE FROM {table} WHERE id=%s"):
            with self.subTest(sql=sql.split()[0]), self.assertRaises(DatabaseError), transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(sql, [self.record.pk])
        self.assertEqual(AuditLog.objects.get().action, A.LOGOUT)

    def test_deleting_a_user_keeps_their_audit_records(self):
        user = User.objects.create_user("gone@mail.so", PASSWORD)
        audit(A.PASSWORD_CHANGED, actor=user, target=user)
        user.delete()  # no foreign key to update, so the triggers are never hit
        record = AuditLog.objects.get(action=A.PASSWORD_CHANGED)
        self.assertEqual((record.actor_email, record.target_repr), ("gone@mail.so", "gone@mail.so"))

    def test_django_admin_is_read_only_even_for_superusers(self):
        root = User.objects.create_superuser("root@edunova.so", PASSWORD)
        self.client.force_login(root)
        self.assertEqual(self.client.get("/django-admin/core/auditlog/").status_code, 200)
        self.assertEqual(self.client.get(f"/django-admin/core/auditlog/{self.record.pk}/change/").status_code, 200)  # view only
        self.assertEqual(self.client.get("/django-admin/core/auditlog/add/").status_code, 403)
        self.assertEqual(self.client.get(f"/django-admin/core/auditlog/{self.record.pk}/delete/").status_code, 403)
        self.client.post(f"/django-admin/core/auditlog/{self.record.pk}/change/", {"action": A.LOGIN_SUCCEEDED})
        self.client.post("/django-admin/core/auditlog/", {"action": "delete_selected", "_selected_action": [self.record.pk]})
        self.assertEqual(AuditLog.objects.get().action, A.LOGOUT)


class AuditApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.student = User.objects.create_user("student@edunova.so", PASSWORD)
        self.instructor = User.objects.create_user("amina@edunova.so", PASSWORD, role=User.Role.INSTRUCTOR)
        self.admin = User.objects.create_user("khadar@edunova.so", PASSWORD, role=User.Role.ADMIN)
        User.objects.update(email_verified=True)  # fixture users are existing, confirmed accounts (U127)
        for u in (self.student, self.instructor, self.admin,):
            u.refresh_from_db()  # the in-memory objects too (a later .save() must not undo it)

    def client_for(self, user):
        client = BrowserClient()
        client.login_api(user.email)
        return client

    def test_only_lms_admins_can_read(self):
        anon = BrowserClient()
        anon.boot()
        self.assertEqual(anon.get(AUDIT_URL).status_code, 401)
        for user in (self.student, self.instructor):
            with self.subTest(role=user.role):
                response = self.client_for(user).get(AUDIT_URL)
                self.assertEqual(response.status_code, 403)
                self.assertNotIn(b"auth.login_succeeded", response.content)
        response = self.client_for(self.admin).get(AUDIT_URL)
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.json()["count"], 3)  # the three logins above

    def test_read_only_api(self):
        client = self.client_for(self.admin)
        record_id = AuditLog.objects.first().pk
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
        for method, url in (("post", AUDIT_URL), ("put", f"{AUDIT_URL}{record_id}/"),
                            ("patch", f"{AUDIT_URL}{record_id}/"), ("delete", f"{AUDIT_URL}{record_id}/")):
            with self.subTest(method=method):
                response = getattr(client, method)(url, "{}", content_type="application/json", headers=headers)
                self.assertIn(response.status_code, (404, 405))
        self.assertTrue(AuditLog.objects.filter(pk=record_id).exists())

    def test_newest_first_and_filters(self):
        BrowserClient().login_api(self.student.email, "Wrong-Passw0rd!")
        client = self.client_for(self.admin)
        rows = client.get(AUDIT_URL).json()["results"]
        times = [r["createdAt"] for r in rows]
        self.assertEqual(times, sorted(times, reverse=True))
        failed = client.get(AUDIT_URL, {"action": "auth.login_failed"}).json()
        self.assertEqual(failed["count"], 1)
        self.assertEqual(failed["results"][0]["targetRepr"], self.student.email)
        self.assertEqual(client.get(AUDIT_URL, {"actorEmail": self.admin.email}).json()["count"],
                         AuditLog.objects.filter(actor_email=self.admin.email).count())


class SensitiveDataExclusionTests(TestCase):
    """Run every authentication flow, then prove no secret appears anywhere in the audit log."""

    def test_no_secret_reaches_the_audit_log(self):
        cache.clear()
        secrets_seen = {settings.SECRET_KEY, PASSWORD, NEW_PASSWORD, "Wrong-Passw0rd!", "Typo-In-Email-Passw0rd"}

        client = BrowserClient()
        client.boot()
        secrets_seen.add(client.cookies["csrftoken"].value)
        client.api("post", "/register/", {"firstName": "Fartun", "lastName": "Mohamud", "email": "fartun@mail.so",
                                          "password": PASSWORD, "passwordConfirm": PASSWORD, "acceptTerms": True})
        token = unquote(re.search(r"token=(\S+)", mail.outbox[-1].body).group(1))  # U127: confirm before signing in
        secrets_seen.update({token, client.cookies["csrftoken"].value})
        client.api("post", "/email/verification/resend/", {"email": "fartun@mail.so"})
        client.api("post", "/email/confirm/", {"token": token + "x"})  # tampered
        client.api("post", "/email/confirm/", {"token": token})
        client.login_api("fartun@mail.so")
        secrets_seen.update({client.cookies["sessionid"].value, client.cookies["csrftoken"].value})
        client.api("post", "/logout/")
        client.api("post", "/register/", {"firstName": "Fartun", "lastName": "Mohamud", "email": "fartun@mail.so",
                                          "password": PASSWORD, "passwordConfirm": PASSWORD, "acceptTerms": True})

        BrowserClient().login_api("fartun@mail.so", "Wrong-Passw0rd!")
        BrowserClient().login_api("Typo-In-Email-Passw0rd@mail.so", "Typo-In-Email-Passw0rd")  # unknown account
        cache.clear()
        login = BrowserClient()
        login.login_api("fartun@mail.so")
        secrets_seen.update({login.cookies["sessionid"].value, login.cookies["csrftoken"].value})
        login.api("post", "/password/change/", {"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD,
                                                "newPasswordConfirm": NEW_PASSWORD})

        reset = BrowserClient()
        reset.boot()
        reset.api("post", "/password/forgot/", {"email": "fartun@mail.so"})
        code = re.search(r"code is: (\d{6})", mail.outbox[-1].body).group(1)
        secrets_seen.update({code, PasswordResetCode.objects.latest("created_at").code_hash})
        wrong = "000000" if code != "000000" else "111111"
        reset.api("post", "/password/reset/", {"email": "fartun@mail.so", "code": wrong,
                                               "newPassword": "Third-Passw0rd!!", "newPasswordConfirm": "Third-Passw0rd!!"})
        reset.api("post", "/password/reset/", {"email": "fartun@mail.so", "code": code,
                                               "newPassword": "Third-Passw0rd!!", "newPasswordConfirm": "Third-Passw0rd!!"})
        secrets_seen.add("Third-Passw0rd!!")
        user = User.objects.get(email="fartun@mail.so")
        secrets_seen.add(user.password)  # the password *hash* must not be logged either

        actions = set(AuditLog.objects.values_list("action", flat=True))
        for expected in (A.REGISTERED, A.LOGOUT, A.LOGIN_FAILED, A.LOGIN_SUCCEEDED, A.PASSWORD_CHANGED,
                         A.PASSWORD_RESET_REQUESTED, A.PASSWORD_RESET_FAILED, A.PASSWORD_RESET_COMPLETED):
            self.assertIn(expected, actions)

        dump = json.dumps(list(AuditLog.objects.values()), default=str)
        for secret in secrets_seen:
            with self.subTest(secret=secret[:12] + "…"):
                self.assertNotIn(secret, dump)
        # An attempt on an unknown account does not store the typed email (it may be a mistyped password).
        self.assertNotIn("typo-in-email", dump.lower())
