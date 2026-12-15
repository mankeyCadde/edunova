"""Phase 14: profile, photo, preferences, email confirmation/change, self-deletion (§6 Phase 14 "Done when")."""
import io
import time
from unittest import mock
from urllib.parse import unquote

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.accounts import services_profile
from apps.accounts.models import InstructorProfile, UserPreferences
from apps.core.models import AuditLog, PlatformSettings
from apps.core.services import clear_platform_settings_cache

from .test_auth_api import API, NEW_PASSWORD, PASSWORD, AuthTestCase, BrowserClient, User

A = AuditLog.Action


def image_file(size=(300, 200), fmt="PNG", name="photo.png", mode="RGB"):
    buf = io.BytesIO()
    Image.new(mode, size, (200, 30, 30) if mode == "RGB" else (200, 30, 30, 128)).save(buf, format=fmt)
    return SimpleUploadedFile(name, buf.getvalue(), content_type=f"image/{fmt.lower()}")


def link_token(message):
    line = next(l for l in message.body.splitlines() if "verify-email.html?token=" in l)
    return unquote(line.split("token=", 1)[1].strip())  # the page reads it decoded (URLSearchParams)


class ProfileTestCase(AuthTestCase):
    def upload(self, client, path, file):
        return client.post(f"{API}{path}", {"file": file}, headers={"X-CSRFToken": client.cookies["csrftoken"].value})

    def set_setting(self, **values):
        PlatformSettings.objects.filter(pk=1).update(**values) or PlatformSettings.objects.create(**values)
        clear_platform_settings_cache()


class PasswordAndProfileTests(ProfileTestCase):
    def test_wrong_current_password_is_rejected(self):
        self.client.login_api(self.student.email)
        response = self.client.api("post", "/password/change/", {
            "currentPassword": "Wrong-Passw0rd!", "newPassword": NEW_PASSWORD, "newPasswordConfirm": NEW_PASSWORD})
        self.assertEqual(response.status_code, 400)
        self.assertIn("currentPassword", response.json()["errors"])
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(PASSWORD))

    def test_instructor_fields_saved_and_audited_without_values(self):
        client = BrowserClient()
        client.login_api(self.instructor.email)
        response = client.api("patch", "/me/", {"headline": "Senior Engineer", "expertise": "Web, Python",
                                                 "yearsExperience": 9, "bio": "Teaches web development."})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["instructor"], {"headline": "Senior Engineer", "expertise": "Web, Python",
                                                         "yearsExperience": 9})
        profile = InstructorProfile.objects.get(user=self.instructor)
        self.assertEqual((profile.headline, profile.years_experience), ("Senior Engineer", 9))
        row = AuditLog.objects.filter(action=A.PROFILE_UPDATED).latest("id")
        self.assertEqual(row.metadata, {"fields": ["bio", "expertise", "headline", "years_experience"]})
        self.assertNotIn("Senior", str(row.metadata))

    def test_students_cannot_send_instructor_fields_and_unknown_fields_are_refused(self):
        self.client.login_api(self.student.email)
        self.assertEqual(self.client.api("patch", "/me/", {"headline": "x"}).status_code, 400)
        self.assertEqual(self.client.api("patch", "/me/", {"nickname": "x"}).status_code, 400)
        self.assertEqual(self.client.api("patch", "/me/", {"firstName": "A"}).status_code, 400)  # min length 2


class AvatarTests(ProfileTestCase):
    def test_valid_image_is_cropped_square_and_reencoded(self):
        self.client.login_api(self.student.email)
        response = self.upload(self.client, "/me/avatar/", image_file((600, 300)))
        self.assertEqual(response.status_code, 200, response.content)
        url = response.json()["avatarUrl"]
        self.assertRegex(url, r"^/media/avatars/[0-9a-f]{32}\.jpg$")
        self.student.refresh_from_db()
        with Image.open(self.student.avatar.path) as img:
            self.assertEqual((img.format, img.size), ("JPEG", (256, 256)))
        self.assertEqual(AuditLog.objects.filter(action=A.AVATAR_CHANGED, target_id=str(self.student.pk)).count(), 1)

    def test_non_images_and_svg_and_tiny_images_are_rejected(self):
        self.client.login_api(self.student.email)
        cases = [
            SimpleUploadedFile("photo.png", b"MZ\x90\x00 not an image at all", content_type="image/png"),
            SimpleUploadedFile("logo.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
                               content_type="image/svg+xml"),
            image_file((32, 32)),
            image_file(fmt="GIF", name="a.gif"),
        ]
        for upload in cases:
            with self.subTest(name=upload.name):
                response = self.upload(self.client, "/me/avatar/", upload)
                self.assertEqual(response.status_code, 400)
                self.assertIn("file", response.json()["errors"])
        self.student.refresh_from_db()
        self.assertFalse(self.student.avatar)

    def test_replacing_and_removing_delete_the_old_file(self):
        self.client.login_api(self.student.email)
        with self.captureOnCommitCallbacks(execute=True):
            self.upload(self.client, "/me/avatar/", image_file())
        self.student.refresh_from_db()
        first = self.student.avatar.path
        with self.captureOnCommitCallbacks(execute=True):
            self.upload(self.client, "/me/avatar/", image_file((400, 400), mode="RGBA"))
        self.student.refresh_from_db()
        self.assertTrue(self.student.avatar.name.endswith(".png"))  # transparency kept
        import os
        self.assertFalse(os.path.exists(first))
        second = self.student.avatar.path
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.api("delete", "/me/avatar/")
        self.assertIsNone(response.json()["avatarUrl"])
        self.assertFalse(os.path.exists(second))

    def test_requires_sign_in(self):
        client = BrowserClient()
        client.boot()
        self.assertIn(self.upload(client, "/me/avatar/", image_file()).status_code, (401, 403))


class PreferencesTests(ProfileTestCase):
    def test_get_patch_and_session_carry_theme_and_language(self):
        self.client.login_api(self.student.email)
        self.assertEqual(self.client.get(f"{API}/me/preferences/").json()["weeklyGoalHours"], 10)
        response = self.client.api("patch", "/me/preferences/", {"theme": "dark", "language": "so", "weeklyGoalHours": 12,
                                                                 "notifyGrades": False, "videoQuality": "720p"})
        self.assertEqual(response.status_code, 200, response.content)
        prefs = UserPreferences.objects.get(user=self.student)
        self.assertEqual((prefs.theme, prefs.language, prefs.weekly_goal_hours, prefs.notify_grades, prefs.video_quality),
                         ("dark", "so", 12, False, "720p"))
        self.assertEqual(self.client.get(f"{API}/session/").json()["user"]["preferences"], {"language": "so", "theme": "dark"})

    def test_invalid_and_unknown_values_are_refused(self):
        self.client.login_api(self.student.email)
        for body in ({"theme": "blue"}, {"weeklyGoalHours": 0}, {"weeklyGoalHours": 61}, {"language": "fr"}, {"fontSize": 3}):
            with self.subTest(body=body):
                self.assertEqual(self.client.api("patch", "/me/preferences/", body).status_code, 400)

    def test_a_switched_off_notification_takes_effect(self):
        from apps.communication import services as notifications
        from apps.communication.models import Notification

        self.client.login_api(self.student.email)
        self.client.api("patch", "/me/preferences/", {"notifyGrades": False})
        self.student.refresh_from_db()
        self.assertIsNone(notifications.notify(self.student, Notification.Type.GRADE, key="g1", message="Graded"))
        self.assertIsNotNone(notifications.notify(self.student, Notification.Type.ANNOUNCEMENT, key="a1", message="News"))


class EmailVerificationTests(ProfileTestCase):
    def setUp(self):
        super().setUp()
        User.objects.filter(pk=self.student.pk).update(email_verified=False)  # the subject of these tests
        self.student.refresh_from_db()

    def register(self, client, email="new.student@edunova.so"):
        client.boot()
        return client.api("post", "/register/", {"firstName": "Hodan", "lastName": "Ali", "email": email,
                                                 "password": PASSWORD, "passwordConfirm": PASSWORD, "acceptTerms": True})

    def test_registration_sends_a_link_that_confirms_the_address(self):
        client = BrowserClient()
        self.assertEqual(self.register(client).status_code, 201)
        user = User.objects.get(email="new.student@edunova.so")
        self.assertFalse(user.email_verified)
        self.assertEqual(mail.outbox[-1].to, ["new.student@edunova.so"])
        token = link_token(mail.outbox[-1])
        response = BrowserClient().api("post", "/email/confirm/", {"token": token}, csrf=False)
        self.assertEqual(response.status_code, 403)  # CSRF still applies: the page boots first
        anon = BrowserClient()
        anon.boot()
        response = anon.api("post", "/email/confirm/", {"token": token})
        self.assertEqual((response.status_code, response.json()["result"]), (200, "verified"))
        user.refresh_from_db()
        self.assertTrue(user.email_verified)
        self.assertEqual(anon.api("post", "/email/confirm/", {"token": token}).json()["result"], "already_confirmed")
        self.assertTrue(AuditLog.objects.filter(action=A.EMAIL_VERIFIED, target_id=str(user.pk)).exists())

    def test_tampered_and_expired_links_are_refused(self):
        token = services_profile.make_token(self.student, self.student.email)
        anon = BrowserClient()
        anon.boot()
        self.assertEqual(anon.api("post", "/email/confirm/", {"token": token[:-2] + "xx"}).status_code, 400)
        with mock.patch("django.core.signing.time.time", return_value=time.time() + 49 * 3600):
            response = anon.api("post", "/email/confirm/", {"token": token})
        # U127: an expired (genuine) link and an invalid one get different messages and codes.
        self.assertEqual((response.status_code, response.json()["detail"], response.json()["code"]),
                         (400, services_profile.EXPIRED_LINK, "link_expired"))
        tampered = anon.api("post", "/email/confirm/", {"token": token[:-2] + "xx"}).json()
        self.assertEqual((tampered["detail"], tampered["code"]), (services_profile.INVALID_LINK, "invalid_link"))
        self.student.refresh_from_db()
        self.assertFalse(self.student.email_verified)

    def test_required_setting_blocks_unconfirmed_sign_in_and_resends_once(self):
        self.set_setting(require_email_verification=True)
        mail.outbox.clear()
        response = self.client.login_api(self.student.email)
        self.assertEqual((response.status_code, response.json().get("code", "email_unverified")), (403, "email_unverified"))
        self.assertIn("confirm your email", response.json()["detail"])
        self.assertEqual(self.me_status(), 401)
        self.assertEqual(len(mail.outbox), 1)
        self.client.login_api(self.student.email)  # within 2 minutes: no second email
        self.assertEqual(len(mail.outbox), 1)
        wrong = self.client.login_api(self.student.email, password="Wrong-Passw0rd!")
        self.assertEqual(wrong.status_code, 400)  # the state is revealed only with the right password
        # Administrators are never locked out by the setting.
        self.assertEqual(BrowserClient().login_api(self.lms_admin.email).status_code, 200)
        # After confirming, sign-in works.
        anon = BrowserClient()
        anon.boot()
        anon.api("post", "/email/confirm/", {"token": link_token(mail.outbox[-1])})
        self.assertEqual(self.client.login_api(self.student.email).status_code, 200)

    def test_required_setting_registration_does_not_sign_in(self):
        self.set_setting(require_email_verification=True)
        client = BrowserClient()
        response = self.register(client)
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.json()["user"])
        self.assertEqual(self.me_status(client), 401)

    def test_password_reset_code_confirms_the_address(self):
        self.client.boot()
        self.client.api("post", "/password/forgot/", {"email": self.student.email})
        code = next(w for w in mail.outbox[-1].body.split() if w.isdigit() and len(w) == 6)
        response = self.client.api("post", "/password/reset/", {"email": self.student.email, "code": code,
                                                                 "newPassword": NEW_PASSWORD, "newPasswordConfirm": NEW_PASSWORD})
        self.assertEqual(response.status_code, 200, response.content)
        self.student.refresh_from_db()
        self.assertTrue(self.student.email_verified)

    def resend_public(self, email, client=None):
        client = client or BrowserClient()
        client.boot()
        return client.api("post", "/email/verification/resend/", {"email": email})

    def test_public_resend_never_reveals_accounts_and_only_mails_those_that_need_it(self):
        """U127: "send me a new link" works without signing in, with one answer for every address."""
        pending = User.objects.create_user("pending.teacher@mail.so", PASSWORD, role=User.Role.INSTRUCTOR,
                                           status=User.Status.PENDING)
        User.objects.filter(pk=self.suspended.pk).update(email_verified=False)
        User.objects.filter(pk=self.lms_admin.pk).update(email_verified=False)
        cases = [  # (address, gets an email)
            ("nobody@mail.so", False),                 # unknown
            (self.instructor.email, False),            # already confirmed
            (self.suspended.email, False),             # suspended
            (self.lms_admin.email, False),             # administrators are never blocked
            ("STUDENT@edunova.so", True),              # unconfirmed (any capitalisation)
            (pending.email, True),                     # instructor waiting for approval may confirm meanwhile
        ]
        answers = set()
        for address, mailed in cases:
            with self.subTest(address=address):
                mail.outbox.clear()
                response = self.resend_public(address)
                self.assertEqual(response.status_code, 200)
                answers.add(response.json()["detail"])
                self.assertEqual(len(mail.outbox), int(mailed))
        self.assertEqual(answers, {services_profile.RESEND_RESPONSE})
        sent = AuditLog.objects.filter(action=A.EMAIL_VERIFICATION_SENT, metadata__source="resend")
        self.assertEqual(sent.count(), 2)

    def test_public_resend_is_rate_limited(self):
        mail.outbox.clear()
        codes = [self.resend_public(self.student.email).status_code for _ in range(6)]
        self.assertEqual(codes, [200] * 5 + [429])  # 5 per hour per address
        self.assertEqual(len(mail.outbox), 1)  # and one email per account every 2 minutes, whoever asks
        cache.clear()
        codes = [self.resend_public(f"user{i}@mail.so").status_code for i in range(11)]
        self.assertEqual(codes[-1], 429)  # 10 per hour per IP, whatever the address

    def test_a_link_works_once_and_only_for_the_address_it_was_sent_to(self):
        token = services_profile.make_token(self.student, self.student.email)
        anon = BrowserClient()
        anon.boot()
        first = anon.api("post", "/email/confirm/", {"token": token}).json()
        again = anon.api("post", "/email/confirm/", {"token": token}).json()
        self.assertEqual((first["result"], again["result"]), ("verified", "already_confirmed"))
        self.assertIn("already been used", again["detail"])
        self.assertEqual(AuditLog.objects.filter(action=A.EMAIL_VERIFIED, target_id=str(self.student.pk)).count(), 1)
        # A link for an address the account no longer has stops working.
        old = services_profile.make_token(self.instructor, self.instructor.email)
        User.objects.filter(pk=self.instructor.pk).update(email="amina.new@edunova.so", email_verified=False)
        response = anon.api("post", "/email/confirm/", {"token": old})
        self.assertEqual((response.status_code, response.json()["code"]), (400, "invalid_link"))

    def _confirm(self, token):
        anon = BrowserClient()
        anon.boot()
        return anon.api("post", "/email/confirm/", {"token": token})

    def test_admin_un_confirming_voids_every_older_link(self):
        """U134: the residual U127 gap. Single use survives an administrator clearing email_verified."""
        used = services_profile.make_token(self.student, self.student.email)
        unused = services_profile.make_token(self.student, self.student.email)  # a second email, never clicked
        self.assertEqual(self._confirm(used).json()["result"], "verified")
        student = User.objects.get(pk=self.student.pk)
        self.assertIsNotNone(student.email_verified_changed_at)
        student.email_verified = False  # what the Django admin change form does (it calls save())
        student.save()
        for token in (used, unused):
            response = self._confirm(token)
            self.assertEqual((response.status_code, response.json()["code"], response.json()["detail"]),
                             (400, "link_used", services_profile.USED_LINK))
        student.refresh_from_db()
        self.assertFalse(student.email_verified)
        self.assertEqual(AuditLog.objects.filter(action=A.EMAIL_VERIFIED, target_id=str(student.pk)).count(), 1)
        # A link sent after the change works, once.
        with mock.patch.object(services_profile.time, "time", return_value=time.time() + 1):
            fresh = services_profile.make_token(student, student.email)
        self.assertEqual(self._confirm(fresh).json()["result"], "verified")
        self.assertEqual(self._confirm(fresh).json()["result"], "already_confirmed")

    def test_partial_saves_stamp_only_a_real_change(self):
        student = User.objects.get(pk=self.student.pk)
        student.first_name = "Abdi"
        student.save()
        student.save(update_fields=["first_name"])
        self.assertIsNone(User.objects.get(pk=student.pk).email_verified_changed_at)
        student.email_verified = True
        student.save(update_fields=["first_name"])  # email_verified not written, so nothing changed
        self.assertIsNone(User.objects.get(pk=student.pk).email_verified_changed_at)
        student.save(update_fields=["email_verified"])
        self.assertIsNotNone(User.objects.get(pk=student.pk).email_verified_changed_at)

    def test_links_from_before_the_fix_still_work_until_the_state_changes(self):
        from django.core import signing
        legacy = signing.dumps({"u": self.student.pk, "e": self.student.email, "f": self.student.email},
                               salt=services_profile.SALT, compress=True)  # no issue time (sent before U134)
        self.assertEqual(self._confirm(legacy).json()["result"], "verified")
        student = User.objects.get(pk=self.student.pk)
        student.email_verified = False
        student.save()
        self.assertEqual(self._confirm(legacy).json()["code"], "link_used")

    def test_confirming_never_approves_an_instructor(self):
        client = BrowserClient()
        self.assertEqual(self.register(client, email="new.teacher@mail.so").status_code, 201)  # student form...
        client.boot()
        response = client.api("post", "/register/", {"firstName": "Hodan", "lastName": "Ali", "email": "hodan.t@mail.so",
                                                     "password": PASSWORD, "passwordConfirm": PASSWORD,
                                                     "role": "instructor", "acceptTerms": True})
        self.assertEqual(response.status_code, 201)
        self.assertIn("administrator approves", response.json()["detail"])
        self.assertIn("confirmation link", response.json()["detail"])
        teacher = User.objects.get(email="hodan.t@mail.so")
        anon = BrowserClient()
        anon.boot()
        anon.api("post", "/email/confirm/", {"token": link_token(mail.outbox[-1])})
        teacher.refresh_from_db()
        self.assertEqual((teacher.email_verified, teacher.status), (True, User.Status.PENDING))
        self.assertEqual(BrowserClient().login_api(teacher.email).json()["code"], "pending")
        User.objects.filter(pk=teacher.pk).update(status=User.Status.ACTIVE, is_active=True)  # an administrator approves
        self.assertEqual(BrowserClient().login_api(teacher.email).status_code, 200)

    def test_approved_instructor_with_unconfirmed_email_is_still_blocked(self):
        User.objects.filter(pk=self.instructor.pk).update(email_verified=False)
        mail.outbox.clear()
        response = BrowserClient().login_api(self.instructor.email)
        self.assertEqual((response.status_code, response.json()["code"]), (403, "email_unverified"))
        self.assertEqual(mail.outbox[-1].to, [self.instructor.email])  # existing accounts get a fresh link

    def test_links_use_the_configured_site_address(self):
        with self.settings(SITE_URL="https://lms.example.so"):
            mail.outbox.clear()
            self.resend_public(self.student.email)
        self.assertIn("https://lms.example.so/verify-email.html?token=", mail.outbox[-1].body)

    def test_emails_are_sent_inside_the_request_by_default(self):
        """U128: no background threads unless DJANGO_EMAIL_ASYNC=True (PythonAnywhere runs none in web apps)."""
        import os

        from config.settings import base

        if "DJANGO_EMAIL_ASYNC" not in os.environ:  # the shipped default, not an operator's choice
            self.assertFalse(base.EMAIL_ASYNC)
        if "DJANGO_EMAIL_TIMEOUT" not in os.environ:
            self.assertEqual(base.EMAIL_TIMEOUT, 15)
        with self.settings(EMAIL_ASYNC=False), mock.patch("threading.Thread") as thread:
            mail.outbox.clear()
            self.resend_public(self.student.email)
        thread.assert_not_called()
        self.assertEqual(len(mail.outbox), 1)

    def test_resend(self):
        self.set_setting(require_email_verification=False)  # signed in while still unconfirmed
        self.client.login_api(self.student.email)
        mail.outbox.clear()
        self.assertEqual(self.client.api("post", "/email/resend/").status_code, 200)
        self.assertEqual(mail.outbox[-1].to, [self.student.email])


class EmailChangeTests(ProfileTestCase):
    def change(self, client, new="abdi.new@edunova.so", password=PASSWORD):
        return client.api("post", "/email/change/", {"newEmail": new, "currentPassword": password})

    def test_link_to_new_address_changes_email_and_notifies_old_one(self):
        self.client.login_api(self.student.email)
        mail.outbox.clear()
        response = self.change(self.client)
        self.assertEqual(response.status_code, 200, response.content)
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, "student@edunova.so")  # nothing changes before the link is opened
        confirm, notice = mail.outbox
        self.assertEqual((confirm.to, notice.to), (["abdi.new@edunova.so"], ["student@edunova.so"]))
        anon = BrowserClient()
        anon.boot()
        response = anon.api("post", "/email/confirm/", {"token": link_token(confirm)})
        self.assertEqual((response.status_code, response.json()["result"]), (200, "changed"))
        self.student.refresh_from_db()
        self.assertEqual((self.student.email, self.student.email_verified), ("abdi.new@edunova.so", True))
        self.assertEqual(mail.outbox[-1].to, ["student@edunova.so"])  # "your email was changed"
        self.assertEqual(BrowserClient().login_api("abdi.new@edunova.so").status_code, 200)
        row = AuditLog.objects.get(action=A.EMAIL_CHANGED)
        self.assertEqual(row.metadata, {"from": "student@edunova.so", "to": "abdi.new@edunova.so"})

    def test_older_link_stops_working_after_a_change(self):
        self.client.login_api(self.student.email)
        self.change(self.client, "first@edunova.so")
        first = link_token(mail.outbox[-2])
        self.change(self.client, "second@edunova.so")
        second = link_token(mail.outbox[-2])
        anon = BrowserClient()
        anon.boot()
        self.assertEqual(anon.api("post", "/email/confirm/", {"token": second}).status_code, 200)
        self.assertEqual(anon.api("post", "/email/confirm/", {"token": first}).status_code, 400)
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, "second@edunova.so")

    def test_wrong_password_duplicate_same_and_domain_rules(self):
        self.client.login_api(self.student.email)
        self.assertIn("currentPassword", self.change(self.client, password="Wrong-Passw0rd!").json()["errors"])
        self.assertIn("newEmail", self.change(self.client, new=self.instructor.email).json()["errors"])
        self.assertIn("newEmail", self.change(self.client, new=self.student.email).json()["errors"])
        self.set_setting(allowed_email_domains=["simad.edu.so"])
        self.assertIn("newEmail", self.change(self.client, new="me@gmail.com").json()["errors"])
        self.assertEqual(self.change(self.client, new="me@simad.edu.so").status_code, 200)

    def test_address_taken_meanwhile_is_a_conflict(self):
        self.client.login_api(self.student.email)
        self.change(self.client, "taken@edunova.so")
        token = link_token(mail.outbox[-2])
        User.objects.create_user("taken@edunova.so", PASSWORD, first_name="Other", last_name="User")
        anon = BrowserClient()
        anon.boot()
        self.assertEqual(anon.api("post", "/email/confirm/", {"token": token}).status_code, 409)


class DeleteAccountTests(ProfileTestCase):
    def test_wrong_password_keeps_the_account(self):
        self.client.login_api(self.student.email)
        response = self.client.api("post", "/me/delete/", {"currentPassword": "Wrong-Passw0rd!"})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.student.pk).exists())
        self.assertEqual(self.me_status(), 200)

    def test_account_without_history_is_deleted_and_signed_out_everywhere(self):
        self.client.login_api(self.student.email)
        other = BrowserClient()
        other.login_api(self.student.email)
        pk = self.student.pk
        response = self.client.api("post", "/me/delete/", {"currentPassword": PASSWORD})
        self.assertEqual((response.status_code, response.json()["result"]), (200, "deleted"))
        self.assertFalse(User.objects.filter(pk=pk).exists())
        self.assertEqual(self.me_status(), 401)
        self.assertEqual(self.me_status(other), 401)
        row = AuditLog.objects.get(action=A.ACCOUNT_DELETED)
        self.assertEqual((row.actor_id, row.actor_email, row.target_id), (pk, "student@edunova.so", str(pk)))

    def test_administrators_cannot_delete_themselves(self):
        client = BrowserClient()
        client.login_api(self.lms_admin.email)
        self.assertEqual(client.api("post", "/me/delete/", {"currentPassword": PASSWORD}).status_code, 409)
        self.assertTrue(User.objects.filter(pk=self.lms_admin.pk).exists())
