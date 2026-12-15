"""Phase 11: the user administration API — admin-only access, create + invitation, edit, role/status
changes ending sessions, guards (self, superusers, instructors with courses, admins), delete or anonymise,
password reset, instructor applications, auditing."""
from django.core import mail
from django.core.cache import cache
from django.test import TestCase

from apps.core.models import AuditLog

from ..models import InstructorProfile, PasswordResetCode, User
from ..services_admin import DUPLICATE_EMAIL
from .test_auth_api import PASSWORD, BrowserClient

ADMIN = "/api/v1/admin"
A = AuditLog.Action


class AdminApiFixture(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user("khadar@edunova.so", PASSWORD, first_name="Khadar", last_name="Osman", role="admin")
        self.root = User.objects.create_superuser("root@edunova.so", PASSWORD, first_name="Root", last_name="User")
        self.student = User.objects.create_user("student@edunova.so", PASSWORD, first_name="Abdirahman", last_name="Ali")
        self.instructor = User.objects.create_user("amina@edunova.so", PASSWORD, first_name="Amina", last_name="Yusuf",
                                                   role="instructor")
        self.applicant = User.objects.create_user("yusuf.w@mail.so", PASSWORD, first_name="Yusuf", last_name="Warsame",
                                                  role="instructor", status="pending")
        InstructorProfile.objects.filter(user=self.applicant).update(  # the profile is created automatically
            headline="Cloud Engineer", expertise="AWS", years_experience=6, application_note="I teach cloud.")
        User.objects.update(email_verified=True)  # fixture users are existing, confirmed accounts (U127)
        for u in (self.admin, self.student, self.instructor, self.applicant,):
            u.refresh_from_db()  # the in-memory objects too (a later .save() must not undo it)
        self.client = self.login(self.admin)

    def login(self, user):
        client = BrowserClient()
        self.assertEqual(client.login_api(user.email).status_code, 200)
        return client

    def call(self, client, method, path, data=None):
        import json
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value} if "csrftoken" in client.cookies else {}
        return getattr(client, method)(f"{ADMIN}{path}", json.dumps(data) if data is not None else None,
                                       content_type="application/json", headers=headers)


class AccessTests(AdminApiFixture):
    PATHS = [("get", "/users/"), ("post", "/users/"), ("get", "/users/summary/"), ("get", "/users/1/"),
             ("patch", "/users/1/"), ("delete", "/users/1/"), ("post", "/users/1/send-reset/"),
             ("get", "/instructor-applications/"), ("post", "/instructor-applications/1/approve/"),
             ("get", "/settings/"), ("patch", "/settings/"), ("get", "/audit-log/")]

    def test_non_admins_get_403_and_visitors_401(self):
        for user in (self.student, self.instructor):
            client = self.login(user)
            for method, path in self.PATHS:
                body = None if method == "get" else {}
                self.assertEqual(self.call(client, method, path, body).status_code, 403, (user.role, method, path))
        anon = BrowserClient()
        anon.boot()
        for method, path in self.PATHS:
            self.assertEqual(self.call(anon, method, path, None if method == "get" else {}).status_code, 401, (method, path))

    def test_a_suspended_admin_loses_access_at_once(self):
        other = User.objects.create_user("second@edunova.so", PASSWORD, role="admin")
        client = self.login(other)
        self.assertEqual(self.call(client, "get", "/users/").status_code, 200)
        self.assertEqual(self.call(self.client, "patch", f"/users/{other.pk}/", {"status": "suspended"}).status_code, 200)
        self.assertEqual(self.call(client, "get", "/users/").status_code, 401)


class ListTests(AdminApiFixture):
    def test_list_search_filter_and_counts(self):
        rows = self.call(self.client, "get", "/users/?pageSize=50").json()
        self.assertEqual(rows["count"], 5)
        me = next(r for r in rows["results"] if r["email"] == "khadar@edunova.so")
        self.assertEqual((me["isMe"], me["roleLabel"], me["djangoAdmin"]), (True, "Administrator", False))
        self.assertEqual(self.call(self.client, "get", "/users/?search=amina%20yusuf").json()["count"], 1)
        self.assertEqual(self.call(self.client, "get", "/users/?role=instructor&status=pending").json()["count"], 1)
        self.assertEqual(self.call(self.client, "get", "/users/?role=wizard").status_code, 400)
        self.assertEqual(self.call(self.client, "get", "/users/summary/").json(),
                         {"all": 5, "student": 1, "instructor": 2, "admin": 2, "pendingInstructors": 1})


class CreateEditTests(AdminApiFixture):
    def test_create_with_invitation(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.call(self.client, "post", "/users/", {"name": "Hodan Ali Warsame", "email": "Hodan@Mail.so",
                                                           "role": "instructor", "status": "active", "invite": True})
        self.assertEqual(r.status_code, 201, r.content)
        user = User.objects.get(email="hodan@mail.so")
        self.assertEqual((user.first_name, user.last_name, user.role), ("Hodan Ali", "Warsame", "instructor"))
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff)
        self.assertTrue(InstructorProfile.objects.filter(user=user).exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/forgot-password.html?email=hodan%40mail.so", mail.outbox[0].body)
        self.assertNotIn(PASSWORD, mail.outbox[0].body)
        self.assertTrue(AuditLog.objects.filter(action=A.USER_CREATED, target_id=str(user.pk)).exists())

    def test_duplicate_email_is_the_field_error_the_page_expects(self):
        r = self.call(self.client, "post", "/users/", {"name": "Someone Else", "email": "STUDENT@edunova.so", "role": "student"})
        self.assertEqual((r.status_code, r.json()["errors"]["email"]), (400, [DUPLICATE_EMAIL]))
        r = self.call(self.client, "patch", f"/users/{self.instructor.pk}/", {"email": "student@edunova.so"})
        self.assertEqual((r.status_code, r.json()["errors"]["email"]), (400, [DUPLICATE_EMAIL]))

    def test_crafted_fields_are_refused(self):
        r = self.call(self.client, "post", "/users/", {"name": "Evil Admin", "email": "evil@mail.so", "role": "admin",
                                                       "is_staff": True, "isSuperuser": True})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(email="evil@mail.so").exists())
        r = self.call(self.client, "patch", f"/users/{self.student.pk}/", {"password": "x", "isStaff": True})
        self.assertEqual(r.status_code, 400)

    def test_role_and_status_changes_end_sessions(self):
        student_client = self.login(self.student)
        self.assertEqual(student_client.get("/api/v1/auth/me/").status_code, 200)
        r = self.call(self.client, "patch", f"/users/{self.student.pk}/", {"name": "Abdirahman Ali Warsame", "role": "instructor"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["role"], "instructor")
        self.assertEqual(student_client.get("/api/v1/auth/me/").status_code, 401)
        log = AuditLog.objects.filter(action=A.USER_UPDATED, target_id=str(self.student.pk)).latest("id")
        self.assertEqual(log.metadata["changes"]["role"], ["student", "instructor"])
        self.assertTrue(log.metadata["sessions_ended"])

    def test_suspended_users_existing_session_dies_on_the_next_request(self):
        student_client = self.login(self.student)
        self.assertEqual(student_client.get("/api/v1/auth/me/").status_code, 200)
        self.assertEqual(self.call(self.client, "patch", f"/users/{self.student.pk}/", {"status": "suspended"}).status_code, 200)
        self.assertEqual(student_client.get("/api/v1/auth/me/").status_code, 401)
        self.assertEqual(BrowserClient().login_api("student@edunova.so").status_code, 403)
        self.call(self.client, "patch", f"/users/{self.student.pk}/", {"status": "active"})
        self.assertEqual(BrowserClient().login_api("student@edunova.so").status_code, 200)

    def test_guards(self):
        r = self.call(self.client, "patch", f"/users/{self.admin.pk}/", {"role": "student"})
        self.assertEqual(r.status_code, 409)
        r = self.call(self.client, "patch", f"/users/{self.admin.pk}/", {"status": "suspended"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.call(self.client, "patch", f"/users/{self.admin.pk}/", {"name": "Khadar A. Osman"}).status_code, 200)
        self.assertEqual(self.call(self.client, "patch", f"/users/{self.root.pk}/", {"status": "suspended"}).status_code, 403)
        root_client = self.login(self.root)
        self.assertEqual(self.call(root_client, "patch", f"/users/{self.admin.pk}/", {"role": "student"}).status_code, 200)
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_staff)


class DeleteTests(AdminApiFixture):
    def test_self_and_admin_deletion_blocked(self):
        self.assertEqual(self.call(self.client, "delete", f"/users/{self.admin.pk}/").status_code, 409)
        other = User.objects.create_user("second@edunova.so", PASSWORD, role="admin")
        self.assertEqual(self.call(self.client, "delete", f"/users/{other.pk}/").status_code, 409)
        self.assertTrue(User.objects.filter(pk=other.pk).exists())

    def test_user_without_history_is_deleted(self):
        r = self.call(self.client, "delete", f"/users/{self.student.pk}/")
        self.assertEqual(r.json(), {"result": "deleted"})
        self.assertFalse(User.objects.filter(pk=self.student.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action=A.USER_DELETED, target_id=str(self.student.pk)).exists())


class ResetAndApplicationTests(AdminApiFixture):
    def test_send_reset(self):
        r = self.call(self.client, "post", f"/users/{self.student.pk}/send-reset/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(PasswordResetCode.objects.filter(user=self.student).count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.student.status = "suspended"
        self.student.save()
        self.assertEqual(self.call(self.client, "post", f"/users/{self.student.pk}/send-reset/").status_code, 409)

    def test_applications_approve_and_decline(self):
        rows = self.call(self.client, "get", "/instructor-applications/").json()
        self.assertEqual([(r["name"], r["expertise"], r["yearsExperience"]) for r in rows], [("Yusuf Warsame", "AWS", 6)])
        r = self.call(self.client, "post", f"/instructor-applications/{self.applicant.pk}/approve/")
        self.assertEqual((r.status_code, r.json()["status"]), (200, "active"))
        self.applicant.refresh_from_db()
        self.assertEqual(self.applicant.instructor_profile.approved_by, self.admin)
        self.assertEqual(self.call(self.client, "post", f"/instructor-applications/{self.applicant.pk}/approve/").status_code, 409)
        other = User.objects.create_user("x@mail.so", PASSWORD, role="instructor", status="pending")
        r = self.call(self.client, "post", f"/instructor-applications/{other.pk}/decline/", {"reason": "Not enough experience"})
        self.assertEqual((r.json()["role"], r.json()["status"]), ("student", "active"))
        self.assertEqual(self.call(self.client, "post", f"/instructor-applications/{self.student.pk}/approve/").status_code, 409)
        self.assertTrue(AuditLog.objects.filter(action=A.INSTRUCTOR_DECLINED, target_id=str(other.pk)).exists())
