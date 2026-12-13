"""Phase 11: course administration — approval queue with new courses, featured flag, archive, categories
(CRUD, PROTECT), admin-only access, auditing."""
from apps.core.models import AuditLog
from apps.courses.models import Category, Course

from .test_revisions import ADMIN, RevisionFixture

A = AuditLog.Action


class QueueAndFeatureTests(RevisionFixture):
    def test_queue_lists_submitted_courses(self):
        draft = self.make_course(self.amina, "A Course Waiting For Review", status="draft")
        self.assertEqual(self.call(self.inst, "post", f"/courses/{draft.pk}/submit/").status_code, 200)
        queue = self.admin_call("get", "/courses/queue/").json()
        self.assertEqual([(i["kind"], i["title"], i["instructor"]["name"]) for i in queue],
                         [("course", "A Course Waiting For Review", "Amina Yusuf")])
        review = self.admin_call("get", f"/courses/{draft.pk}/review/").json()
        self.assertEqual((review["kind"], len(review["curriculum"]), review["curriculum"][0]["lessons"][0]["title"]),
                         ("course", 2, "Lesson 1.1"))
        self.assertEqual(self.call(self.adm, "post", f"/courses/{draft.pk}/approve/").status_code, 200)
        self.assertEqual(self.admin_call("get", "/courses/queue/summary/").json(), {"count": 0})

    def test_feature_toggle(self):
        self.assertEqual(self.call(self.inst, "post", f"/courses/{self.course.pk}/feature/").status_code, 403)
        r = self.call(self.adm, "post", f"/courses/{self.course.pk}/feature/")
        self.assertEqual((r.status_code, r.json()["featured"]), (200, True))
        self.assertIn(self.course.pk, [c["id"] for c in self.client.get("/api/v1/courses/?featured=true").json()["results"]])
        self.assertEqual(self.call(self.adm, "post", f"/courses/{self.course.pk}/unfeature/").json()["featured"], False)
        draft = self.make_course(self.amina, "Draft Course That Is Not Live")
        self.assertEqual(self.call(self.adm, "post", f"/courses/{draft.pk}/feature/").status_code, 409)
        self.assertEqual(AuditLog.objects.filter(action=A.COURSE_FEATURED, target_id=str(self.course.pk)).count(), 2)

    def test_admin_archives_a_live_course(self):
        self.call(self.adm, "post", f"/courses/{self.course.pk}/feature/")
        r = self.call(self.adm, "post", f"/courses/{self.course.pk}/archive/")
        self.assertEqual((r.status_code, r.json()["status"], r.json()["featured"]), (200, "archived", False))
        self.assertEqual(self.client.get(f"/api/v1/courses/{self.course.pk}/").status_code, 404)


class CategoryTests(RevisionFixture):
    def test_crud_and_protect(self):
        rows = self.admin_call("get", "/categories/").json()
        web = next(r for r in rows if r["id"] == "web")
        self.assertEqual((web["courses"], web["published"]), (2, 1))  # the fixture's draft + the published course
        r = self.admin_call("post", "/categories/", {"name": "Cloud Computing", "nameSo": "Xisaabinta Daruuraha",
                                                     "icon": "bi-cloud"})
        self.assertEqual((r.status_code, r.json()["id"]), (201, "cloud-computing"))
        self.assertEqual(self.admin_call("post", "/categories/", {"name": "cloud computing", "icon": "bi-cloud"}).json()["errors"]["name"],
                         ["A category with this name already exists."])
        self.assertEqual(self.admin_call("post", "/categories/", {"name": "Bad", "icon": "javascript:alert(1)"}).status_code, 400)
        self.assertEqual(self.admin_call("post", "/categories/", {"name": "X Y", "icon": "bi-x", "slug": "web"}).status_code, 400)
        r = self.admin_call("patch", "/categories/cloud-computing/", {"name": "Cloud & DevOps"})
        self.assertEqual((r.json()["id"], r.json()["name"]), ("cloud-computing", "Cloud & DevOps"))
        self.assertEqual(self.admin_call("delete", "/categories/web/").status_code, 409)
        self.assertTrue(Category.objects.filter(slug="web").exists())
        self.assertEqual(self.admin_call("delete", "/categories/cloud-computing/").status_code, 204)
        self.assertEqual([a for a in AuditLog.objects.filter(action__startswith="category.").order_by("id").values_list("action", flat=True)],
                         [A.CATEGORY_CREATED, A.CATEGORY_UPDATED, A.CATEGORY_DELETED])
        self.assertTrue(Course.objects.filter(category__slug="web").exists())

    def test_instructors_cannot_manage_categories(self):
        import json
        r = self.inst.post(f"{ADMIN}/categories/", json.dumps({"name": "Mine", "icon": "bi-x"}), content_type="application/json",
                           headers={"X-CSRFToken": self.inst.cookies["csrftoken"].value})
        self.assertEqual(r.status_code, 403)
