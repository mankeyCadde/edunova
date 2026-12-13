"""Phase 1: custom User model, manager, related rows, constraints and session invalidation."""
from datetime import timedelta

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import AVATAR_PALETTE, InstructorProfile, PasswordResetCode, UserPreferences, color_for
from config.settings import base as base_settings

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"


class UserManagerTests(TestCase):
    def test_custom_user_model_is_active(self):
        self.assertEqual(User._meta.label, "accounts.User")
        self.assertEqual(User.USERNAME_FIELD, "email")
        self.assertIsNone(getattr(User, "username", None))  # no username field

    def test_create_user_with_email(self):
        user = User.objects.create_user("  Fartun.M@Mail.SO ", PASSWORD, first_name="Fartun", last_name="Mohamud")
        self.assertEqual(user.email, "fartun.m@mail.so")
        self.assertEqual(user.role, User.Role.STUDENT)
        self.assertEqual(user.status, User.Status.ACTIVE)
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertNotEqual(user.password, PASSWORD)
        self.assertEqual(str(user), "fartun.m@mail.so")
        self.assertEqual(user.full_name, "Fartun Mohamud")
        self.assertIsNone(user.deleted_at)
        self.assertEqual(user.session_version, 0)

    def test_email_is_required(self):
        for email in ("", None, "   "):
            with self.subTest(email=email), self.assertRaises(ValueError):
                User.objects.create_user(email, PASSWORD)

    def test_email_is_unique_case_insensitively(self):
        User.objects.create_user("ahmed@mail.so", PASSWORD)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("AHMED@mail.so", PASSWORD)

    def test_user_without_password_gets_unusable_password(self):
        user = User.objects.create_user("invited@mail.so")
        self.assertFalse(user.has_usable_password())

    def test_create_user_cannot_create_superuser(self):
        with self.assertRaises(ValueError):
            User.objects.create_user("x@mail.so", PASSWORD, is_superuser=True)

    def test_create_superuser_with_email(self):
        admin = User.objects.create_superuser("Admin@EduNova.so", PASSWORD, first_name="Khadar", last_name="Osman")
        self.assertEqual(admin.email, "admin@edunova.so")
        self.assertEqual(admin.role, User.Role.ADMIN)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.is_active)

    def test_create_superuser_rejects_contradictions(self):
        for extra in ({"role": "student"}, {"is_staff": False}, {"is_superuser": False}, {"status": "pending"}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                User.objects.create_superuser(f"bad{len(extra)}@mail.so", PASSWORD, **extra)

    def test_authenticate_by_email_case_insensitive(self):
        user = User.objects.create_user("layla@mail.so", PASSWORD)
        self.assertEqual(authenticate(email="Layla@Mail.so", password=PASSWORD), user)
        self.assertIsNone(authenticate(email="layla@mail.so", password="wrong"))

    def test_non_active_users_cannot_authenticate(self):
        for status in (User.Status.PENDING, User.Status.SUSPENDED):
            with self.subTest(status=status):
                User.objects.create_user(f"{status}@mail.so", PASSWORD, status=status)
                self.assertIsNone(authenticate(email=f"{status}@mail.so", password=PASSWORD))


class DerivedFieldTests(TestCase):
    def test_lms_admin_role_never_grants_django_privileges(self):
        """U12: LMS admin, Django staff and Django superuser are separate; nothing is automatic."""
        user = User.objects.create_user("promote@mail.so", PASSWORD)
        user.role = User.Role.ADMIN
        user.save()
        user.refresh_from_db()
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        lms_admin = User.objects.create_user("lmsadmin@mail.so", PASSWORD, role=User.Role.ADMIN)
        self.assertFalse(lms_admin.is_staff or lms_admin.is_superuser)

    def test_create_user_refuses_django_privileges(self):
        for flags in ({"is_staff": True}, {"is_superuser": True}):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                User.objects.create_user(f"x{len(flags)}@mail.so", PASSWORD, role=User.Role.ADMIN, **flags)

    def test_privileges_are_removed_automatically_but_never_added(self):
        user = User.objects.create_superuser("boss@mail.so", PASSWORD)
        user.is_staff = False  # removing staff also removes superuser (superuser requires staff)
        user.save()
        user.refresh_from_db()
        self.assertEqual((user.role, user.is_staff, user.is_superuser), ("admin", False, False))

        user = User.objects.create_superuser("boss2@mail.so", PASSWORD)
        user.role = User.Role.STUDENT  # leaving the admin role drops all Django privileges
        user.save()
        user.refresh_from_db()
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_status_drives_is_active(self):
        user = User.objects.create_user("susp@mail.so", PASSWORD)
        user.status = User.Status.SUSPENDED
        user.save(update_fields=["status"])  # partial save still keeps is_active consistent
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        user.status = User.Status.ACTIVE
        user.save()
        self.assertTrue(user.is_active)

    def test_avatar_color_matches_frontend_palette(self):
        user = User.objects.create_user("c@mail.so", PASSWORD, first_name="Abdirahman", last_name="Ali")
        self.assertIn(user.avatar_color, AVATAR_PALETTE)
        self.assertEqual(user.avatar_color, color_for("Abdirahman Ali"))

    def test_color_for_matches_js_implementation(self):
        # LMS.colorFor('Abdirahman Ali') computed with the same 31-multiplier hash as js/main.js
        h = 0
        for ch in "Abdirahman Ali":
            h = (h * 31 + ord(ch)) % 2**32
        self.assertEqual(color_for("Abdirahman Ali"), AVATAR_PALETTE[h % 10])

    def test_field_validation(self):
        user = User(email="v@mail.so", phone="not a phone", avatar_color="blue", bio="x" * 301)
        with self.assertRaises(ValidationError) as ctx:
            user.full_clean(exclude=["password"])
        self.assertTrue({"phone", "avatar_color", "bio"} <= set(ctx.exception.message_dict))
        ok = User(email="ok@mail.so", phone="+252 61 234 5678", avatar_color="#2563EB", password="x")
        ok.full_clean()


class DatabaseConstraintTests(TestCase):
    """Constraints hold even when code bypasses save() (e.g. queryset.update())."""

    def setUp(self):
        self.user = User.objects.create_user("db@mail.so", PASSWORD)

    def assert_rejected(self, **values):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.filter(pk=self.user.pk).update(**values)

    def test_invalid_role_or_status(self):
        self.assert_rejected(role="teacher")
        self.assert_rejected(status="banned")

    def test_email_must_be_lowercase(self):
        self.assert_rejected(email="DB@mail.so")

    def test_staff_requires_admin_role(self):
        self.assert_rejected(is_staff=True)  # a student can never be Django staff

    def test_superuser_requires_staff(self):
        self.assert_rejected(is_superuser=True)
        User.objects.filter(pk=self.user.pk).update(role="admin")  # LMS admin without staff is valid
        self.assert_rejected(is_superuser=True)  # ... but still cannot be superuser without staff
        self.user.refresh_from_db()
        self.assertEqual((self.user.role, self.user.is_staff), ("admin", False))

    def test_is_active_matches_status(self):
        self.assert_rejected(is_active=False)
        self.assert_rejected(status="suspended")

    def test_preferences_ranges(self):
        prefs = self.user.preferences
        for values in ({"weekly_goal_hours": 0}, {"weekly_goal_hours": 61}, {"language": "fr"},
                       {"theme": "blue"}, {"video_quality": "4k"}):
            with self.subTest(values=values), self.assertRaises(IntegrityError), transaction.atomic():
                UserPreferences.objects.filter(pk=prefs.pk).update(**values)


class RelatedRowsTests(TestCase):
    def test_preferences_created_automatically_with_ui_defaults(self):
        user = User.objects.create_user("prefs@mail.so", PASSWORD)
        prefs = UserPreferences.objects.get(user=user)
        self.assertEqual(user.preferences, prefs)
        self.assertEqual(
            (prefs.language, prefs.theme, prefs.autoplay, prefs.video_quality, prefs.weekly_goal_hours),
            ("en", "light", True, "auto", 10),
        )
        self.assertEqual(
            (prefs.notify_deadlines, prefs.notify_grades, prefs.notify_announcements,
             prefs.notify_qa_replies, prefs.notify_recommendations),
            (True, True, True, False, False),
        )

    def test_preferences_created_once(self):
        user = User.objects.create_user("once@mail.so", PASSWORD)
        user.first_name = "Changed"
        user.save()
        self.assertEqual(UserPreferences.objects.filter(user=user).count(), 1)

    def test_superuser_also_gets_preferences(self):
        admin = User.objects.create_superuser("root@mail.so", PASSWORD)
        self.assertTrue(UserPreferences.objects.filter(user=admin).exists())

    def test_instructor_profile_only_for_instructors(self):
        student = User.objects.create_user("s@mail.so", PASSWORD)
        instructor = User.objects.create_user("i@mail.so", PASSWORD, role=User.Role.INSTRUCTOR, status=User.Status.PENDING)
        self.assertFalse(InstructorProfile.objects.filter(user=student).exists())
        self.assertTrue(InstructorProfile.objects.filter(user=instructor).exists())

    def test_promoted_student_gets_instructor_profile(self):
        user = User.objects.create_user("promo@mail.so", PASSWORD)
        user.role = User.Role.INSTRUCTOR
        user.save()
        self.assertEqual(InstructorProfile.objects.filter(user=user).count(), 1)
        user.save()
        self.assertEqual(InstructorProfile.objects.filter(user=user).count(), 1)

    def test_deleting_user_removes_related_rows(self):
        user = User.objects.create_user("gone@mail.so", PASSWORD, role=User.Role.INSTRUCTOR)
        user.delete()
        self.assertEqual(UserPreferences.objects.count(), 0)
        self.assertEqual(InstructorProfile.objects.count(), 0)


class PasswordHashingTests(TestCase):
    @override_settings(PASSWORD_HASHERS=base_settings.PASSWORD_HASHERS)
    def test_real_settings_hash_with_argon2id(self):
        user = User.objects.create_user("argon@mail.so", PASSWORD)
        self.assertTrue(user.password.startswith("argon2$argon2id$"), user.password[:20])
        self.assertTrue(user.check_password(PASSWORD))

    def test_password_validators(self):
        user = User(email="abdirahman.ali@mail.so", first_name="Abdirahman")
        for weak in ("short1!", "password123", "12345678901", "abdirahman.ali"):
            with self.subTest(password=weak), self.assertRaises(ValidationError):
                validate_password(weak, user)
        validate_password(PASSWORD, user)  # strong password passes


class SessionInvalidationTests(TestCase):
    """session_version is part of the session hash, so bumping it logs the user out everywhere."""

    def setUp(self):
        self.user = User.objects.create_user("sess@mail.so", PASSWORD)
        self.other = User.objects.create_user("other@mail.so", PASSWORD)

    def assert_logged_in(self, client, expected):
        # Resolve the client's session exactly as AuthenticationMiddleware does on each request.
        from django.contrib.auth import get_user

        request = type("R", (), {"session": client.session})()
        self.assertEqual(get_user(request).is_authenticated, expected)

    def test_bump_session_version_kills_existing_sessions(self):
        first, second, other = self.client_class(), self.client_class(), self.client_class()
        first.force_login(self.user)
        second.force_login(self.user)
        other.force_login(self.other)
        self.assert_logged_in(first, True)

        self.user.bump_session_version()
        self.assertEqual(self.user.session_version, 1)

        self.assert_logged_in(first, False)
        self.assert_logged_in(second, False)
        self.assert_logged_in(other, True)  # other users are unaffected

    def test_password_change_also_invalidates_sessions(self):
        client = self.client_class()
        client.force_login(self.user)
        self.user.set_password("An0ther-Str0ng-Pass!")
        self.user.save()
        self.assert_logged_in(client, False)

    def test_only_public_session_hash_methods_are_overridden(self):
        """U11: Django calls get_session_auth_hash()/get_session_auth_fallback_hash() by name.
        We override those public methods; Django's private helper is left untouched."""
        from django.contrib.auth.base_user import AbstractBaseUser

        self.assertIs(User._get_session_auth_hash, AbstractBaseUser._get_session_auth_hash)
        self.assertIsNot(User.get_session_auth_hash, AbstractBaseUser.get_session_auth_hash)
        self.assertIsNot(User.get_session_auth_fallback_hash, AbstractBaseUser.get_session_auth_fallback_hash)
        before = self.user.get_session_auth_hash()
        self.user.session_version += 1
        self.assertNotEqual(before, self.user.get_session_auth_hash())

    def test_secret_key_rotation_keeps_sessions_but_version_bump_still_kills_them(self):
        client = self.client_class()
        with override_settings(SECRET_KEY="old-key-" + "x" * 50, SECRET_KEY_FALLBACKS=[]):
            client.force_login(self.user)
        with override_settings(SECRET_KEY="new-key-" + "y" * 50, SECRET_KEY_FALLBACKS=["old-key-" + "x" * 50]):
            self.assert_logged_in(client, True)  # accepted through get_session_auth_fallback_hash()
            self.user.bump_session_version()
            self.assert_logged_in(client, False)

    def test_new_login_after_bump_works(self):
        self.user.bump_session_version()
        client = self.client_class()
        self.assertTrue(client.login(email="sess@mail.so", password=PASSWORD))
        self.assert_logged_in(client, True)


class PasswordResetCodeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("reset@mail.so", PASSWORD)
        self.other = User.objects.create_user("reset2@mail.so", PASSWORD)

    def make(self, code="123456", **fields):
        now = timezone.now()
        defaults = {"expires_at": now + timedelta(minutes=PasswordResetCode.LIFETIME_MINUTES)}
        defaults.update(fields)
        return PasswordResetCode.objects.create(
            user=self.user, code_hash=PasswordResetCode.hash_code(self.user.pk, code), **defaults
        )

    def test_code_is_stored_only_as_hmac(self):
        code = self.make("123456")
        self.assertNotIn("123456", code.code_hash)
        self.assertEqual(len(code.code_hash), 64)
        # Same code for another user hashes differently.
        self.assertNotEqual(code.code_hash, PasswordResetCode.hash_code(self.other.pk, "123456"))

    def test_matches(self):
        code = self.make("654321")
        self.assertTrue(code.matches("654321"))
        self.assertFalse(code.matches("654320"))

    def test_is_usable_rules(self):
        self.assertTrue(self.make().is_usable)
        self.assertFalse(self.make(used_at=timezone.now()).is_usable)
        self.assertFalse(self.make(invalidated_at=timezone.now()).is_usable)
        self.assertFalse(self.make(attempts=PasswordResetCode.MAX_ATTEMPTS).is_usable)
        expired = self.make()
        # A genuinely expired code: created 20 min ago, valid for 15 min.
        created = timezone.now() - timedelta(minutes=20)
        PasswordResetCode.objects.filter(pk=expired.pk).update(
            created_at=created, expires_at=created + timedelta(minutes=PasswordResetCode.LIFETIME_MINUTES)
        )
        expired.refresh_from_db()
        self.assertFalse(expired.is_usable)

    def test_code_cannot_be_both_used_and_invalidated(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make(used_at=timezone.now(), invalidated_at=timezone.now())

    def test_expiry_must_be_after_creation(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make(expires_at=timezone.now() - timedelta(hours=1))

    def test_codes_are_deleted_with_their_user(self):
        self.make()
        self.user.delete()
        self.assertEqual(PasswordResetCode.objects.count(), 0)
