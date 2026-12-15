"""Phase 2: authentication API — BACKEND_PROGRESS.md §2.4 and §6 Phase 2 "Done when".

Every client here enforces CSRF exactly like a browser session would.
"""
import json
import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from apps.accounts import services
from apps.accounts.models import InstructorProfile, PasswordResetCode, UserPreferences
from apps.accounts.permissions import IsInstructor, IsPlatformAdmin, IsStudent
from apps.core.models import AuditLog, PlatformSettings
from apps.core.services import clear_platform_settings_cache

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"
NEW_PASSWORD = "Brand-N3w-Secret!"
API = "/api/v1/auth"


class BrowserClient(Client):
    """A test client that behaves like the frontend: fetch the CSRF cookie, send X-CSRFToken."""

    def __init__(self, **kwargs):
        super().__init__(enforce_csrf_checks=True, **kwargs)

    def boot(self):
        return self.get(f"{API}/session/")

    def api(self, method, path, data=None, csrf=True):
        headers = {}
        if csrf and "csrftoken" in self.cookies:
            headers["X-CSRFToken"] = self.cookies["csrftoken"].value  # re-read every time (rotates at login)
        body = json.dumps(data) if data is not None else None
        return getattr(self, method)(f"{API}{path}", body, content_type="application/json", headers=headers)

    def login_api(self, email, password=PASSWORD, **extra):
        if "csrftoken" not in self.cookies:
            self.boot()
        return self.api("post", "/login/", {"email": email, "password": password, **extra})


class AuthTestCase(TestCase):
    def setUp(self):
        cache.clear()  # throttle + lockout counters
        self.student = User.objects.create_user("student@edunova.so", PASSWORD, first_name="Abdirahman", last_name="Ali")
        self.instructor = User.objects.create_user("amina@edunova.so", PASSWORD, first_name="Amina", last_name="Yusuf",
                                                   role=User.Role.INSTRUCTOR)
        self.lms_admin = User.objects.create_user("khadar@edunova.so", PASSWORD, first_name="Khadar", last_name="Osman",
                                                  role=User.Role.ADMIN)
        self.pending = User.objects.create_user("yusuf@edunova.so", PASSWORD, first_name="Yusuf", last_name="Warsame",
                                                role=User.Role.INSTRUCTOR, status=User.Status.PENDING)
        self.suspended = User.objects.create_user("ahmed@edunova.so", PASSWORD, first_name="Ahmed", last_name="Abdi",
                                                  status=User.Status.SUSPENDED)
        User.objects.update(email_verified=True)  # fixture users are existing, confirmed accounts (U127)
        for u in (self.student, self.instructor, self.lms_admin, self.pending, self.suspended,):
            u.refresh_from_db()  # the in-memory objects too (a later .save() must not undo it)
        self.client = BrowserClient()

    def me_status(self, client=None):
        return (client or self.client).get(f"{API}/me/").status_code


# --- CSRF ------------------------------------------------------------------------------------------------

class CsrfTests(AuthTestCase):
    def test_session_endpoint_sets_csrf_cookie_and_reports_visitor(self):
        response = self.client.boot()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"authenticated": False, "user": None, "site": {  # Phase 14: branding
            "name": "EduNova", "logoUrl": None, "defaultLanguage": "en", "supportEmail": "support@edunova.so"}})
        self.assertIn("csrftoken", response.cookies)
        self.assertEqual(self.client.get(f"{API}/csrf/").status_code, 200)

    def test_unsafe_auth_endpoints_reject_requests_without_csrf_token(self):
        """Login CSRF: an attacker's page must not be able to log a victim in (or out, or register)."""
        self.client.boot()
        cases = [
            ("/login/", {"email": self.student.email, "password": PASSWORD}),
            ("/register/", {"firstName": "Eve", "lastName": "Evil", "email": "eve@x.so", "password": PASSWORD,
                            "passwordConfirm": PASSWORD, "acceptTerms": True}),
            ("/logout/", None),
            ("/password/forgot/", {"email": self.student.email}),
            ("/password/reset/", {"email": self.student.email, "code": "123456", "newPassword": NEW_PASSWORD,
                                  "newPasswordConfirm": NEW_PASSWORD}),
        ]
        for path, data in cases:
            with self.subTest(path=path):
                response = self.client.api("post", path, data, csrf=False)
                self.assertEqual(response.status_code, 403)
                self.assertIn("security token", response.json()["detail"])
        self.assertEqual(self.me_status(), 401)  # nothing above logged anyone in
        self.assertFalse(User.objects.filter(email="eve@x.so").exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_logged_in_requests_also_need_csrf(self):
        self.client.login_api(self.student.email)
        response = self.client.api("patch", "/me/", {"firstName": "Hacked"}, csrf=False)
        self.assertEqual(response.status_code, 403)
        self.student.refresh_from_db()
        self.assertEqual(self.student.first_name, "Abdirahman")


# --- Login --------------------------------------------------------------------------------------------------

class LoginTests(AuthTestCase):
    def test_login_by_email_redirects_by_real_role(self):
        for user, dashboard in [(self.student, "/student/dashboard.html"), (self.instructor, "/instructor/dashboard.html"),
                                (self.lms_admin, "/admin/dashboard.html")]:
            with self.subTest(role=user.role):
                client = BrowserClient()
                response = client.login_api(user.email.upper())
                self.assertEqual(response.status_code, 200, response.content)
                body = response.json()
                self.assertEqual(body["redirectTo"], dashboard)
                self.assertEqual(body["user"]["email"], user.email)
                self.assertEqual(body["user"]["role"], user.role)
                self.assertEqual(self.me_status(client), 200)

    def test_role_chosen_on_login_page_is_ignored(self):
        response = self.client.login_api(self.student.email, role="admin")
        self.assertEqual(response.json()["redirectTo"], "/student/dashboard.html")
        self.assertEqual(response.json()["user"]["role"], "student")

    def test_user_payload_matches_frontend_current_user_shape(self):
        user = self.client.login_api(self.student.email).json()["user"]
        for key in ("name", "email", "role", "roleLabel", "color", "dashboardUrl", "firstName", "lastName"):
            self.assertIn(key, user)
        self.assertEqual((user["name"], user["roleLabel"]), ("Abdirahman Ali", "Student"))
        session = self.client.get(f"{API}/session/").json()
        self.assertEqual({k: session[k] for k in ("authenticated", "user")}, {"authenticated": True, "user": user})

    def test_wrong_password_and_unknown_email_get_identical_responses(self):
        wrong = self.client.login_api(self.student.email, "Wrong-Passw0rd!")
        unknown = BrowserClient().login_api("nobody@edunova.so", "Wrong-Passw0rd!")
        self.assertEqual(wrong.status_code, 400)
        self.assertEqual((wrong.status_code, wrong.json()), (unknown.status_code, unknown.json()))
        self.assertEqual(wrong.json()["detail"], services.INVALID_CREDENTIALS)

    def test_passwords_shorter_than_the_platform_floor_are_refused_before_any_account_check(self):
        """U135: 8 characters, the same floor as every password the platform accepts (validators.FLOOR)."""
        known = self.client.login_api(self.student.email, "Short1!")
        unknown = BrowserClient().login_api("nobody@edunova.so", "Short1!")
        self.assertEqual(known.status_code, 400)
        self.assertEqual((known.status_code, known.json()), (unknown.status_code, unknown.json()))
        self.student.refresh_from_db()
        self.assertEqual(self.student.failed_login_count, 0)  # never reaches authentication
        self.assertEqual(self.client.login_api(self.student.email).status_code, 200)

    def test_login_page_offers_no_unconnected_sign_in_buttons_and_matches_the_floor(self):
        from django.conf import settings
        from apps.accounts.validators import FLOOR
        page = (settings.FRONTEND_DIR / "login.html").read_text()
        self.assertNotIn("data-social", page)  # U135: the "Coming soon" Google/Microsoft buttons are gone
        self.assertIn(f'id="password" placeholder="Enter your password" required minlength="{FLOOR}"', page)

    def test_pending_instructor_is_told_only_after_correct_password(self):
        wrong = self.client.login_api(self.pending.email, "Wrong-Passw0rd!")
        self.assertEqual(wrong.json()["detail"], services.INVALID_CREDENTIALS)
        right = self.client.login_api(self.pending.email)
        self.assertEqual(right.status_code, 403)
        self.assertEqual(right.json()["detail"], services.PENDING_INSTRUCTOR)
        self.assertEqual(self.me_status(), 401)

    def test_suspended_account_cannot_log_in(self):
        wrong = self.client.login_api(self.suspended.email, "Wrong-Passw0rd!")
        self.assertEqual(wrong.json()["detail"], services.INVALID_CREDENTIALS)
        right = self.client.login_api(self.suspended.email)
        self.assertEqual(right.status_code, 403)
        self.assertEqual(right.json()["detail"], services.SUSPENDED)
        self.assertEqual(self.me_status(), 401)

    def test_login_rotates_session_key(self):
        """Session fixation: a session id planted before login must not survive it."""
        self.client.boot()
        session = self.client.session
        session["planted"] = True
        session.save()
        self.client.cookies["sessionid"] = session.session_key
        before = session.session_key
        self.client.login_api(self.student.email)
        self.assertNotEqual(self.client.cookies["sessionid"].value, before)
        self.assertFalse(Session.objects.filter(session_key=before).exists())

    def test_remember_me(self):
        self.client.login_api(self.student.email, remember=True)
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        self.assertAlmostEqual(self.client.session.get_expiry_age(), 30 * 24 * 3600, delta=5)
        other = BrowserClient()
        other.login_api(self.student.email, remember=False)
        self.assertTrue(other.session.get_expire_at_browser_close())

    def test_last_login_and_last_seen_are_recorded(self):
        self.client.login_api(self.student.email)
        self.client.get(f"{API}/me/")
        self.student.refresh_from_db()
        self.assertIsNotNone(self.student.last_login)
        self.assertIsNotNone(self.student.last_seen_at)


class SafeRedirectTests(AuthTestCase):
    def next_for(self, user, next_value):
        cache.clear()  # many logins in one test: keep the IP rate limit out of the way
        client = BrowserClient()
        return client.login_api(user.email, next=next_value).json()["redirectTo"]

    def test_allowed_next_values(self):
        self.assertEqual(self.next_for(self.student, "/student/assignments.html?id=4"), "/student/assignments.html?id=4")
        self.assertEqual(self.next_for(self.student, "/course-details.html?id=3"), "/course-details.html?id=3")
        self.assertEqual(self.next_for(self.lms_admin, "/admin/users.html"), "/admin/users.html")

    def test_unsafe_or_foreign_next_values_fall_back_to_dashboard(self):
        bad = [
            "https://evil.example/phish", "//evil.example", "/\\evil.example", "\\\\evil.example",
            "javascript:alert(1)", "http://testserver/student/dashboard.html", "/login.html", "/register.html",
            "/reset-password.html", "/backend/.env", "/student/../backend/.env", "/student/nope.html",
            "/admin/users.html", "/instructor/courses.html", "/api/v1/auth/me/", "/django-admin/",
            "student/dashboard.html", "/student/dashboard.html\n/evil", "x" * 600, "",
        ]
        for value in bad:
            with self.subTest(next=value[:40]):
                self.assertEqual(self.next_for(self.student, value), "/student/dashboard.html")


class LockoutAndThrottleTests(AuthTestCase):
    def fail(self, email, times):
        for _ in range(times):
            BrowserClient().login_api(email, "Wrong-Passw0rd!")

    def test_account_locks_after_five_failures_even_for_correct_password(self):
        self.fail(self.student.email, 5)
        self.student.refresh_from_db()
        self.assertTrue(self.student.is_locked)
        response = self.client.login_api(self.student.email)  # correct password, still refused
        self.assertEqual(response.status_code, 429)
        self.assertIn("Too many failed sign-in attempts", response.json()["detail"])
        self.assertEqual(self.me_status(), 401)

    def test_lock_expires_and_success_resets_counters(self):
        self.fail(self.student.email, 5)
        User.objects.filter(pk=self.student.pk).update(locked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.login_api(self.student.email).status_code, 200)
        self.student.refresh_from_db()
        self.assertEqual((self.student.failed_login_count, self.student.locked_until), (0, None))

    def test_unknown_email_locks_identically(self):
        """A lockout message must not reveal whether the account exists."""
        self.fail("ghost@edunova.so", 5)
        self.fail(self.student.email, 5)
        ghost = BrowserClient().login_api("ghost@edunova.so")
        real = BrowserClient().login_api(self.student.email)
        self.assertEqual((ghost.status_code, ghost.json()), (real.status_code, real.json()))

    def test_ip_rate_limit_on_login(self):
        client = BrowserClient()
        statuses = [client.login_api(f"user{i}@edunova.so", "Wrong-Passw0rd!").status_code for i in range(11)]
        self.assertEqual(statuses[:10], [400] * 10)
        self.assertEqual(statuses[10], 429)
        self.assertIn("Too many attempts", client.login_api(self.student.email).json()["detail"])


# --- Logout ---------------------------------------------------------------------------------------------------

class LogoutTests(AuthTestCase):
    def test_logout_destroys_the_server_side_session(self):
        self.client.login_api(self.student.email)
        old_session = self.client.cookies["sessionid"].value
        response = self.client.api("post", "/logout/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["redirectTo"], "/login.html")
        self.assertEqual(self.me_status(), 401)
        self.assertFalse(Session.objects.filter(session_key=old_session).exists())
        replay = BrowserClient()
        replay.cookies["sessionid"] = old_session  # a stolen/old cookie is useless after logout
        self.assertEqual(self.me_status(replay), 401)

    def test_logout_when_not_logged_in_is_harmless(self):
        self.client.boot()
        self.assertEqual(self.client.api("post", "/logout/").status_code, 200)


# --- Registration -----------------------------------------------------------------------------------------------

class RegisterTests(AuthTestCase):
    def payload(self, **overrides):
        data = {"firstName": "Fartun", "lastName": "Mohamud", "email": "Fartun.M@Mail.so", "phone": "+252 61 234 5678",
                "password": PASSWORD, "passwordConfirm": PASSWORD, "role": "student", "acceptTerms": True}
        data.update(overrides)
        return data

    def register(self, **overrides):
        self.client.boot()
        return self.client.api("post", "/register/", self.payload(**overrides))

    def set_setting(self, **values):
        PlatformSettings.objects.filter(pk=1).update(**values)
        clear_platform_settings_cache()

    def test_student_registration_creates_active_student_who_must_confirm_first(self):
        response = self.register()
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual((body["redirectTo"], body["user"], body["verificationSent"]), ("/login.html", None, True))
        user = User.objects.get(email="fartun.m@mail.so")
        self.assertEqual((user.role, user.status, user.is_active, user.is_staff), ("student", "active", True, False))
        self.assertFalse(user.email_verified)
        self.assertEqual(user.phone, "+252 61 234 5678")
        self.assertTrue(UserPreferences.objects.filter(user=user).exists())
        self.assertEqual(self.me_status(), 401)  # no session until the address is confirmed (U127)
        self.assertEqual(mail.outbox[-1].to, ["fartun.m@mail.so"])
        self.assertIn("verify-email.html?token=", mail.outbox[-1].body)
        blocked = self.client.login_api("fartun.m@mail.so")
        self.assertEqual((blocked.status_code, blocked.json()["code"]), (403, "email_unverified"))

    def test_without_verification_a_student_is_signed_in_straight_away(self):
        self.set_setting(require_email_verification=False)
        response = self.register()
        self.assertEqual(response.json()["redirectTo"], "/student/dashboard.html")
        self.assertEqual(self.client.get(f"{API}/me/").json()["email"], "fartun.m@mail.so")

    def test_taken_address_gets_the_same_answer_and_the_owner_a_notice(self):
        """U127: sign-up must not reveal whether an address is registered (while verification is required)."""
        new = self.register(email="brand.new@mail.so").json()
        mail.outbox.clear()
        cache.clear()
        for role, other in (("student", "brand.new2@mail.so"), ("instructor", "brand.new3@mail.so")):
            with self.subTest(role=role):  # 4 sign-ups: within the 5/hour limit, and the cooldown stays in the cache
                taken = self.register(email="STUDENT@edunova.so", role=role)
                fresh = self.register(email=other, role=role)
                self.assertEqual(taken.status_code, fresh.status_code)
                self.assertEqual(taken.json()["detail"].replace("student@edunova.so", "X"),
                                 fresh.json()["detail"].replace(other, "X"))
                self.assertEqual({k: v for k, v in taken.json().items() if k != "detail"},
                                 {k: v for k, v in fresh.json().items() if k != "detail"})
        self.assertEqual(new["redirectTo"], "/login.html")
        self.assertEqual(User.objects.filter(email="student@edunova.so").count(), 1)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(PASSWORD))  # nothing about the existing account changed
        notices = [m for m in mail.outbox if m.to == ["student@edunova.so"]]
        self.assertEqual(len(notices), 1)  # one notice per hour per account, however often it is tried
        self.assertIn("already exists", notices[0].body)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.REGISTRATION_REFUSED,
                                                metadata__reason="email_exists").exists())
        # Without verification the answer can't hide it (a new student would be signed in), so it says so.
        self.set_setting(require_email_verification=False)
        cache.clear()
        response = self.register(email="student@edunova.so")
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.json()["errors"])

    def test_instructor_registration_creates_pending_instructor_without_session(self):
        response = self.register(role="instructor", email="new.teacher@mail.so")
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual((body["redirectTo"], body["user"]), ("/login.html", None))
        self.assertIn("application", body["detail"])
        user = User.objects.get(email="new.teacher@mail.so")
        self.assertEqual((user.role, user.status, user.is_active), ("instructor", "pending", False))
        self.assertTrue(InstructorProfile.objects.filter(user=user).exists())
        self.assertEqual(self.me_status(), 401)
        self.assertEqual(BrowserClient().login_api("new.teacher@mail.so").status_code, 403)

    def test_admin_role_cannot_be_registered(self):
        response = self.register(role="admin")
        self.assertEqual(response.status_code, 400)
        self.assertIn("role", response.json()["errors"])
        self.assertFalse(User.objects.filter(email="fartun.m@mail.so").exists())

    def test_validation_errors_use_frontend_field_names(self):
        cases = [
            ({"email": "not-an-email"}, "email"),
            ({"password": "password1", "passwordConfirm": "password1"}, "password"),
            ({"password": "Fartun.Mohamud1", "passwordConfirm": "Fartun.Mohamud1"}, "password"),  # similar to name
            ({"passwordConfirm": "Different-Passw0rd!"}, "passwordConfirm"),
            ({"acceptTerms": False}, "acceptTerms"),
            ({"phone": "call me"}, "phone"),
            ({"firstName": "F"}, "firstName"),
        ]
        for overrides, field in cases:
            with self.subTest(field=field):
                cache.clear()  # 7 attempts > the 5/hour limit, which is tested separately
                response = self.register(**overrides)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])
        self.assertEqual(User.objects.filter(email="fartun.m@mail.so").count(), 0)

    def test_registration_rate_limit(self):
        statuses = [self.register(email=f"s{i}@mail.so").status_code for i in range(6)]
        self.assertEqual(statuses, [201] * 5 + [429])


# --- Profile (me) ------------------------------------------------------------------------------------------------

class MeTests(AuthTestCase):
    def test_me_requires_login(self):
        self.assertEqual(self.me_status(), 401)

    def test_patch_profile_but_not_identity_fields(self):
        self.client.login_api(self.student.email)
        # Phase 14: identity fields are refused (400, nothing saved) instead of silently ignored.
        response = self.client.api("patch", "/me/", {"firstName": "Abdi", "university": "SIMAD University",
                                                     "email": "new@x.so", "role": "admin", "status": "active"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()["errors"]), {"email", "role", "status"})
        response = self.client.api("patch", "/me/", {"firstName": "Abdi", "university": "SIMAD University"})
        self.assertEqual(response.status_code, 200)
        self.student.refresh_from_db()
        self.assertEqual((self.student.first_name, self.student.university), ("Abdi", "SIMAD University"))
        self.assertEqual((self.student.email, self.student.role), ("student@edunova.so", "student"))


# --- Password change -------------------------------------------------------------------------------------------------

class PasswordChangeTests(AuthTestCase):
    def change(self, client, current=PASSWORD, new=NEW_PASSWORD, confirm=None):
        return client.api("post", "/password/change/", {
            "currentPassword": current, "newPassword": new, "newPasswordConfirm": confirm or new})

    def test_change_keeps_this_session_and_ends_all_others(self):
        self.client.login_api(self.student.email)
        other_device = BrowserClient()
        other_device.login_api(self.student.email)
        response = self.change(self.client)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.me_status(), 200)
        self.assertEqual(self.me_status(other_device), 401)
        self.assertEqual(BrowserClient().login_api(self.student.email, NEW_PASSWORD).status_code, 200)
        self.assertEqual(BrowserClient().login_api(self.student.email, PASSWORD).status_code, 400)

    def test_change_validation(self):
        self.client.login_api(self.student.email)
        self.assertIn("currentPassword", self.change(self.client, current="Wrong-Passw0rd!").json()["errors"])
        self.assertIn("newPasswordConfirm", self.change(self.client, confirm="Other-Passw0rd!").json()["errors"])
        self.assertIn("newPassword", self.change(self.client, new="12345678").json()["errors"])
        self.assertIn("newPassword", self.change(self.client, new=PASSWORD).json()["errors"])
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(PASSWORD))

    def test_change_requires_login(self):
        self.client.boot()
        self.assertEqual(self.change(self.client).status_code, 401)


# --- Forgot / reset ------------------------------------------------------------------------------------------------

def code_from_last_email():
    return re.search(r"code is: (\d{6})", mail.outbox[-1].body).group(1)


class ForgotPasswordTests(AuthTestCase):
    def forgot(self, email):
        client = BrowserClient()
        client.boot()
        return client.api("post", "/password/forgot/", {"email": email})

    def test_known_email_receives_a_code(self):
        response = self.forgot("Student@EduNova.so")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["detail"], services.FORGOT_RESPONSE)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["student@edunova.so"])
        code = code_from_last_email()
        stored = PasswordResetCode.objects.get(user=self.student)
        self.assertNotIn(code, stored.code_hash)
        self.assertTrue(stored.matches(code))
        self.assertIn("/reset-password.html?email=student%40edunova.so", message.body)

    def test_unknown_and_suspended_emails_get_the_same_response_and_no_email(self):
        known = self.forgot(self.student.email)
        for email in ("nobody@edunova.so", self.suspended.email):
            with self.subTest(email=email):
                response = self.forgot(email)
                self.assertEqual((response.status_code, response.json()), (known.status_code, known.json()))
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(PasswordResetCode.objects.filter(user=self.suspended).exists())

    def test_new_code_invalidates_older_codes(self):
        self.forgot(self.student.email)
        cache.clear()  # skip the 1-per-minute limit
        self.forgot(self.student.email)
        codes = PasswordResetCode.objects.filter(user=self.student).order_by("created_at")
        self.assertEqual(codes.count(), 2)
        self.assertIsNotNone(codes[0].invalidated_at)
        self.assertTrue(codes[1].is_usable)

    def test_per_email_rate_limit_applies_to_unknown_emails_too(self):
        self.assertEqual(self.forgot(self.student.email).status_code, 200)
        self.assertEqual(self.forgot(self.student.email).status_code, 429)
        self.assertEqual(self.forgot("nobody@edunova.so").status_code, 200)
        self.assertEqual(self.forgot("nobody@edunova.so").status_code, 429)


class ResetPasswordTests(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.browser = BrowserClient()
        self.browser.boot()
        self.browser.api("post", "/password/forgot/", {"email": self.student.email})
        self.code = code_from_last_email()

    def reset(self, code=None, password=NEW_PASSWORD, email=None, confirm=None):
        return self.browser.api("post", "/password/reset/", {
            "email": email or self.student.email, "code": code or self.code,
            "newPassword": password, "newPasswordConfirm": confirm or password})

    def wrong_code(self):
        return "000000" if self.code != "000000" else "111111"

    def test_successful_reset(self):
        logged_in = BrowserClient()
        logged_in.login_api(self.student.email)
        User.objects.filter(pk=self.student.pk).update(failed_login_count=3)

        response = self.reset()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["redirectTo"], "/login.html")
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(NEW_PASSWORD))
        self.assertEqual(self.student.failed_login_count, 0)
        self.assertEqual(self.me_status(logged_in), 401)  # every session was ended
        self.assertIsNotNone(PasswordResetCode.objects.get(user=self.student).used_at)
        self.assertEqual(BrowserClient().login_api(self.student.email, NEW_PASSWORD).status_code, 200)

    def test_code_is_single_use(self):
        self.assertEqual(self.reset().status_code, 200)
        again = self.reset(password="Third-Passw0rd!!")
        self.assertEqual(again.status_code, 400)
        self.assertEqual(again.json()["detail"], services.INVALID_RESET_CODE)

    def test_older_code_stops_working_once_a_new_one_is_issued(self):
        cache.clear()
        self.browser.api("post", "/password/forgot/", {"email": self.student.email})
        self.assertEqual(self.reset(code=self.code).status_code, 400)  # first code
        self.assertEqual(self.reset(code=code_from_last_email()).status_code, 200)

    def test_five_wrong_attempts_burn_the_code(self):
        for _ in range(5):
            self.assertEqual(self.reset(code=self.wrong_code()).status_code, 400)
        self.assertEqual(PasswordResetCode.objects.get(user=self.student).attempts, 5)
        self.assertEqual(self.reset().status_code, 400)  # the right code no longer works
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(PASSWORD))

    def test_expired_code_is_rejected(self):
        created = timezone.now() - timedelta(minutes=20)
        PasswordResetCode.objects.filter(user=self.student).update(created_at=created, expires_at=created + timedelta(minutes=15))
        self.assertEqual(self.reset().status_code, 400)

    def test_unknown_email_gets_the_same_error_as_a_wrong_code(self):
        unknown = self.reset(email="nobody@edunova.so")
        wrong = self.reset(code=self.wrong_code())
        self.assertEqual((unknown.status_code, unknown.json()), (wrong.status_code, wrong.json()))

    def test_weak_password_is_reported_without_using_up_the_code(self):
        weak = self.reset(password="password1")
        self.assertEqual(weak.status_code, 400)
        self.assertIn("newPassword", weak.json()["errors"])
        self.assertEqual(self.reset().status_code, 200)

    def test_malformed_code_is_a_field_error(self):
        response = self.reset(code="12ab56")
        self.assertIn("code", response.json()["errors"])


# --- Suspension / stale sessions / permissions -------------------------------------------------------------------------

class SessionLifecycleTests(AuthTestCase):
    def test_suspension_ends_existing_sessions_immediately(self):
        self.client.login_api(self.student.email)
        key = self.client.cookies["sessionid"].value
        self.assertEqual(self.me_status(), 200)
        self.student.status = User.Status.SUSPENDED
        self.student.save()
        self.student.bump_session_version()  # what the admin "suspend" action will do (Phase 11)
        self.assertEqual(self.me_status(), 401)
        self.assertFalse(Session.objects.filter(session_key=key).exists())

    def test_stale_session_of_deactivated_user_is_flushed_even_without_version_bump(self):
        self.client.login_api(self.student.email)
        key = self.client.cookies["sessionid"].value
        User.objects.filter(pk=self.student.pk).update(status="suspended", is_active=False)
        self.assertEqual(self.me_status(), 401)
        self.assertFalse(Session.objects.filter(session_key=key).exists())  # ActiveAccountMiddleware

    def test_dashboard_guard_follows_the_session(self):
        self.client.login_api(self.student.email)
        self.assertEqual(self.client.get("/student/dashboard.html").status_code, 200)
        self.client.api("post", "/logout/")
        self.assertEqual(self.client.get("/student/dashboard.html").status_code, 302)


class RolePermissionTests(AuthTestCase):
    def test_role_permission_classes(self):
        factory = APIRequestFactory()
        expectations = {
            IsStudent: {self.student},
            IsInstructor: {self.instructor},
            IsPlatformAdmin: {self.lms_admin},
        }
        everyone = [self.student, self.instructor, self.lms_admin, self.pending, self.suspended]
        for permission, allowed in expectations.items():
            for user in everyone:
                with self.subTest(permission=permission.__name__, user=user.email):
                    request = factory.get("/")
                    request.user = user
                    self.assertEqual(permission().has_permission(request, APIView()), user in allowed)

    def test_django_superuser_is_not_an_lms_admin_unless_role_says_so(self):
        """U12: LMS permissions read the LMS role only."""
        boss = User.objects.create_superuser("boss@edunova.so", PASSWORD)
        request = APIRequestFactory().get("/")
        request.user = boss
        self.assertTrue(IsPlatformAdmin().has_permission(request, APIView()))  # role admin
        request.user = self.student
        self.assertFalse(IsPlatformAdmin().has_permission(request, APIView()))


@override_settings(EMAIL_ASYNC=True)
class AsyncEmailTests(AuthTestCase):
    def test_async_dispatch_still_delivers(self):
        """In dev/prod the code email is sent on a background thread (equal response timing)."""
        import threading

        client = BrowserClient()
        client.boot()
        client.api("post", "/password/forgot/", {"email": self.student.email})
        for thread in threading.enumerate():
            if thread is not threading.current_thread() and thread.daemon:
                thread.join(timeout=5)
        self.assertEqual(len(mail.outbox), 1)
