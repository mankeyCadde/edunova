"""Phase 14: profile, photo, preferences, email confirmation/change, self-deletion (§6 Phase 14 "Done when")."""
import io
import time
from unittest import mock
from urllib.parse import unquote

from django.core import mail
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
        self.assertEqual((response.status_code, response.json()["detail"]), (400, services_profile.INVALID_LINK))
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

    def test_resend(self):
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
