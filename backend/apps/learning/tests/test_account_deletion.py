"""Phase 14: deleting one's own account when it has learning or teaching history (§4.12)."""
from apps.core.models import AuditLog
from apps.learning.models import Enrollment

from .test_learning import LearningFixture, User

PASSWORD = "Str0ng-Passw0rd!"


class SelfDeletionWithHistoryTests(LearningFixture):
    def delete_own(self, user):
        user.set_password(PASSWORD)
        user.save()
        client = self.client_for(user)
        headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
        response = client.post("/api/v1/auth/me/delete/", {"currentPassword": PASSWORD},
                               content_type="application/json", headers=headers)
        return client, response

    def test_student_with_enrollments_is_anonymised_and_signed_out(self):
        self.enroll(self.student, self.free, expectedPrice=0)
        client, response = self.delete_own(self.student)
        self.assertEqual((response.status_code, response.json()["result"]), (200, "anonymised"), response.content)
        user = User.objects.get(pk=self.student.pk)
        self.assertEqual((user.email, user.get_full_name(), user.status), (f"deleted-{user.pk}@invalid", "Deleted user", "suspended"))
        self.assertIsNotNone(user.deleted_at)
        self.assertFalse(user.has_usable_password())
        self.assertTrue(Enrollment.objects.filter(student=user, course=self.free).exists())  # history kept
        self.assertEqual(client.get("/api/v1/auth/me/").status_code, 401)
        self.assertEqual(AuditLog.objects.get(action=AuditLog.Action.ACCOUNT_DELETED).metadata, {"result": "anonymised"})

    def test_instructor_who_owns_courses_must_hand_them_over_first(self):
        _, response = self.delete_own(self.amina)
        self.assertEqual(response.status_code, 409)
        self.assertIn("own courses", response.json()["detail"])
        self.assertTrue(User.objects.filter(pk=self.amina.pk, deleted_at__isnull=True).exists())
