"""Phase 1: Django admin at /django-admin/ and the createsuperuser command, both email-based."""
import os
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase

from apps.accounts.models import InstructorProfile, PasswordResetCode, UserPreferences
from apps.accounts.tests.test_auth_api import BrowserClient

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"


class CreateSuperuserCommandTests(TestCase):
    def test_noninteractive_createsuperuser_uses_email(self):
        with mock.patch.dict(os.environ, {"DJANGO_SUPERUSER_PASSWORD": PASSWORD}):
            call_command(
                "createsuperuser", interactive=False, email="Owner@EduNova.so",
                first_name="Khadar", last_name="Osman", stdout=StringIO(),
            )
        admin = User.objects.get(email="owner@edunova.so")
        self.assertTrue(admin.is_superuser and admin.is_staff and admin.is_active)
        self.assertEqual(admin.role, User.Role.ADMIN)
        self.assertTrue(admin.check_password(PASSWORD))
        self.assertTrue(UserPreferences.objects.filter(user=admin).exists())


class DjangoAdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin@edunova.so", PASSWORD, first_name="Khadar", last_name="Osman")
        self.instructor = User.objects.create_user(
            "amina@edunova.so", PASSWORD, first_name="Amina", last_name="Yusuf", role=User.Role.INSTRUCTOR
        )
        self.student = User.objects.create_user("student@mail.so", PASSWORD, first_name="Abdirahman", last_name="Ali")
        User.objects.update(email_verified=True)  # fixture users are existing, confirmed accounts (U127)
        cache.clear()  # throttle + lockout counters

    def test_django_admin_form_checks_no_password_and_points_to_the_lms_sign_in(self):
        """U130: Django's own login form had no throttle, lockout or audit record. It now never checks a password."""
        for _ in range(12):  # more than the lockout threshold: no attempt is ever evaluated here
            response = self.client.post("/django-admin/login/?next=/django-admin/",
                                        {"username": "ADMIN@edunova.so", "password": PASSWORD, "next": "/django-admin/"})
            self.assertRedirects(response, "/login.html?next=/django-admin/", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)  # the right password did not sign anyone in
        self.assertEqual(self.client.get("/django-admin/").status_code, 302)

    def test_staff_admin_signs_in_on_the_lms_page_and_returns_to_the_back_office(self):
        client = BrowserClient()
        response = client.login_api("ADMIN@edunova.so", next="/django-admin/")
        self.assertEqual((response.status_code, response.json()["redirectTo"]), (200, "/django-admin/"))
        self.assertEqual(client.get("/django-admin/").status_code, 200)
        self.assertRedirects(client.get("/django-admin/login/"), "/django-admin/", fetch_redirect_response=False)

    def test_back_office_sign_in_is_covered_by_the_lms_lockout(self):
        client = BrowserClient()
        codes = [client.login_api("admin@edunova.so", password=f"Wrong-Passw0rd-{i}!").status_code for i in range(6)]
        self.assertEqual(codes[-1], 429)
        self.assertEqual(client.login_api("admin@edunova.so").status_code, 429)  # locked, even with the right password

    def test_non_staff_cannot_use_admin(self):
        self.client.force_login(self.student)
        response = self.client.get("/django-admin/accounts/user/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/django-admin/login/", response["Location"])
        self.assertRedirects(self.client.get("/django-admin/login/"), "/student/dashboard.html", fetch_redirect_response=False)
        # A non-staff account signing in with ?next=/django-admin/ goes to its own dashboard, never the back office.
        for user in (self.student, User.objects.create_user("lms.admin@edunova.so", PASSWORD, role=User.Role.ADMIN)):
            with self.subTest(user=user.email):
                response = BrowserClient().login_api(user.email, next="/django-admin/")
                self.assertEqual(response.json()["redirectTo"], f"/{user.role}/dashboard.html")

    def test_registered_model_pages_render(self):
        self.client.force_login(self.admin)
        code = PasswordResetCode.objects.create(
            user=self.student, code_hash=PasswordResetCode.hash_code(self.student.pk, "111111"),
            expires_at=self.student.date_joined.replace(year=self.student.date_joined.year + 1),
        )
        urls = [
            "/django-admin/",
            "/django-admin/accounts/user/",
            "/django-admin/accounts/user/?q=amina",
            "/django-admin/accounts/user/?role__exact=instructor",
            "/django-admin/accounts/user/add/",
            f"/django-admin/accounts/user/{self.student.pk}/change/",
            f"/django-admin/accounts/user/{self.instructor.pk}/change/",
            f"/django-admin/accounts/user/{self.student.pk}/password/",
            "/django-admin/accounts/passwordresetcode/",
            f"/django-admin/accounts/passwordresetcode/{code.pk}/change/",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_instructor_change_page_shows_profile_inline_and_student_page_does_not(self):
        self.client.force_login(self.admin)
        instructor_page = self.client.get(f"/django-admin/accounts/user/{self.instructor.pk}/change/")
        student_page = self.client.get(f"/django-admin/accounts/user/{self.student.pk}/change/")
        self.assertContains(instructor_page, "instructor_profile-")
        self.assertNotContains(student_page, "instructor_profile-")
        self.assertContains(student_page, "preferences-")

    def test_reset_code_hash_is_never_displayed_and_codes_are_read_only(self):
        self.client.force_login(self.admin)
        code = PasswordResetCode.objects.create(
            user=self.student, code_hash=PasswordResetCode.hash_code(self.student.pk, "222222"),
            expires_at=self.student.date_joined.replace(year=self.student.date_joined.year + 1),
        )
        page = self.client.get(f"/django-admin/accounts/passwordresetcode/{code.pk}/change/")
        self.assertNotContains(page, code.code_hash)
        self.assertEqual(self.client.get("/django-admin/accounts/passwordresetcode/add/").status_code, 403)

    def test_only_superusers_can_change_django_privileges(self):
        """U12: a staff member without superuser status cannot grant staff/superuser/permissions."""
        from django.contrib.auth.models import Permission

        staff = User.objects.create_user("staff@edunova.so", PASSWORD, role=User.Role.ADMIN)
        User.objects.filter(pk=staff.pk).update(is_staff=True)  # granted explicitly, as a superuser would
        staff.refresh_from_db()
        staff.user_permissions.add(*Permission.objects.filter(codename__in=["view_user", "change_user"]))
        self.client.force_login(staff)
        page = self.client.get(f"/django-admin/accounts/user/{self.student.pk}/change/")
        self.assertEqual(page.status_code, 200)
        for field in ("is_staff", "is_superuser", "groups", "user_permissions"):
            self.assertNotContains(page, f'name="{field}"')
        # Even a crafted POST cannot escalate privileges.
        self.client.post(f"/django-admin/accounts/user/{staff.pk}/change/", {
            "email": staff.email, "role": "admin", "status": "active", "is_staff": "on", "is_superuser": "on",
            "failed_login_count": 0, "preferences-TOTAL_FORMS": 1, "preferences-INITIAL_FORMS": 1,
        })
        staff.refresh_from_db()
        self.assertFalse(staff.is_superuser)

        self.client.force_login(self.admin)  # a superuser does see the privilege fields
        page = self.client.get(f"/django-admin/accounts/user/{self.student.pk}/change/")
        self.assertContains(page, 'name="is_staff"')
        self.assertContains(page, 'name="is_superuser"')

    def test_add_user_through_admin(self):
        self.client.force_login(self.admin)
        response = self.client.post("/django-admin/accounts/user/add/", {
            "email": "New.Instructor@Mail.so", "first_name": "Hodan", "last_name": "Ali",
            "role": "instructor", "status": "pending",
            "usable_password": "true", "password1": PASSWORD, "password2": PASSWORD,
        })
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["adminform"].form.errors)
        user = User.objects.get(email="new.instructor@mail.so")
        self.assertEqual((user.role, user.status, user.is_active, user.is_staff), ("instructor", "pending", False, False))
        self.assertTrue(user.check_password(PASSWORD))
        self.assertTrue(UserPreferences.objects.filter(user=user).exists())
        self.assertTrue(InstructorProfile.objects.filter(user=user).exists())

    def test_add_user_rejects_weak_password_and_duplicate_email(self):
        self.client.force_login(self.admin)
        weak = self.client.post("/django-admin/accounts/user/add/", {
            "email": "weak@mail.so", "role": "student", "status": "active",
            "usable_password": "true", "password1": "password", "password2": "password",
        })
        self.assertEqual(weak.status_code, 200)
        self.assertFalse(User.objects.filter(email="weak@mail.so").exists())
        dup = self.client.post("/django-admin/accounts/user/add/", {
            "email": "STUDENT@mail.so", "role": "student", "status": "active",
            "usable_password": "true", "password1": PASSWORD, "password2": PASSWORD,
        })
        self.assertEqual(dup.status_code, 200)
        self.assertEqual(User.objects.filter(email="student@mail.so").count(), 1)
