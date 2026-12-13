"""Phase 11 (U43): changes to published courses — classification of every field, students/visitors keep
the approved version while changes wait, submit/withdraw/discard, admin approve (ids kept) / reject,
conflicts, private proposed thumbnails, crafted requests, one open revision per course, auditing."""
from django.db import IntegrityError, transaction

from apps.core.models import AuditLog, PlatformSettings
from apps.courses import revisions
from apps.courses.models import Course, CourseReviewDecision, CourseRevision, Lesson, Module

from .test_manage import ManageFixture, image_bytes, upload

A = AuditLog.Action
ADMIN = "/api/v1/admin"


class RevisionFixture(ManageFixture):
    def setUp(self):
        super().setUp()
        self.course = self.make_course(self.amina, "Amina's Published Course", status="published")
        self.course.description = "A long description of the course that explains what students will learn here."
        self.course.save()
        self.inst = self.client_for(self.amina)
        self.adm = self.client_for(self.admin)

    def curriculum(self, course=None):
        course = course or self.course
        return {"modules": [{"id": m.pk, "title": m.title, "lessons": [
            {"id": les.pk, "title": les.title, "type": les.type, "duration": les.duration_label,
             "isPreview": les.is_preview, "videoUrl": les.video_url} for les in m.lessons.order_by("order")]}
            for m in course.modules.order_by("order")]}

    def public_title(self):
        return self.client.get(f"/api/v1/courses/{self.course.pk}/").json()["title"]

    def rev(self):
        return CourseRevision.objects.filter(course=self.course).order_by("-id").first()

    def submit(self):
        return self.call(self.inst, "post", f"/courses/{self.course.pk}/submit/")

    def admin_call(self, method, path, data=None):
        import json
        headers = {"X-CSRFToken": self.adm.cookies["csrftoken"].value}
        return getattr(self.adm, method)(f"{ADMIN}{path}", json.dumps(data) if data is not None else None,
                                         content_type="application/json", headers=headers)


class ClassificationTests(RevisionFixture):
    def test_every_course_field(self):
        c = revisions.classify
        for field in ("title", "subtitle", "category", "level", "language", "price"):
            self.assertEqual(c(field, "a", "b"), "significant", field)
            self.assertEqual(c(field, "a", "a"), "same", field)
        text = "Students learn how to build responsive layouts with flexbox and grid in real projects."
        for field in ("description", "objectives", "requirements"):
            self.assertEqual(c(field, text, text.replace("real", "small")), "minor", field)
            self.assertEqual(c(field, text, "Completely different text about cooking dinner at home tonight."),
                             "significant", field)
        self.assertEqual(c("objectives", ["Build layouts", "Use grid"], ["Build layouts", "Use the grid"]), "minor")
        for field in ("color", "icon"):
            self.assertEqual(c(field, "c-blue", "c-teal"), "minor", field)

    def test_curriculum(self):
        live = revisions.live_curriculum(self.course)

        def changed(fn):
            import copy
            proposal = copy.deepcopy(live)
            fn(proposal)
            return revisions.classify_curriculum(live, proposal)

        self.assertFalse(changed(lambda p: None)[0])
        self.assertTrue(changed(lambda p: p[0]["lessons"].append({"id": None, "title": "New", "type": "video"}))[0])
        self.assertTrue(changed(lambda p: p[0]["lessons"].pop())[0])
        self.assertTrue(changed(lambda p: p.reverse())[0])
        self.assertTrue(changed(lambda p: p[0]["lessons"].reverse())[0])
        self.assertTrue(changed(lambda p: p.append({"id": None, "title": "M3", "lessons": []}))[0])
        self.assertTrue(changed(lambda p: p[1]["lessons"].append(p[0]["lessons"].pop()))[0])  # moved
        for field, value in (("type", "reading"), ("video_url", "https://youtu.be/dQw4w9WgXcQ"), ("is_preview", True)):
            self.assertTrue(changed(lambda p, f=field, v=value: p[0]["lessons"][0].update({f: v}))[0], field)
        sig, minor, _ = changed(lambda p: p[0]["lessons"][0].update({"title": "Lesson 1.1:", "duration_label": "12:00"}))
        self.assertFalse(sig)
        self.assertEqual(minor[0][2], {"title": "Lesson 1.1:", "duration_label": "12:00"})
        self.assertTrue(changed(lambda p: p[0]["lessons"][0].update({"title": "Lesson 1.1 (updated)"}))[0])  # > 20 %
        self.assertFalse(changed(lambda p: p[0].update({"title": "Module 1:"}))[0])
        self.assertTrue(changed(lambda p: p[0].update({"title": "Advanced topics"}))[0])
        body = "Flexbox lays out items in one dimension. " * 10
        live[0]["lessons"][0]["body"] = body
        self.assertFalse(changed(lambda p: p[0]["lessons"][0].update({"body": body + "Typo fixed."}))[0])
        self.assertTrue(changed(lambda p: p[0]["lessons"][0].update({"body": "A rewrite of the whole lesson."}))[0])


class ProposalTests(RevisionFixture):
    def test_significant_basics_wait_while_students_and_visitors_keep_the_old_version(self):
        r = self.call(self.inst, "patch", f"/courses/{self.course.pk}/", {"title": "A Brand New Course Title", "price": 49})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["title"], "A Brand New Course Title")        # the builder sees the proposal
        self.assertEqual(r.json()["revision"]["status"], "draft")
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Amina's Published Course")        # live untouched
        self.assertEqual(float(self.course.price), 0)
        self.assertEqual(self.public_title(), "Amina's Published Course")
        self.assertEqual(self.rev().changes["course"], {"title": "A Brand New Course Title", "price": "49.00"})

    def test_minor_correction_goes_live_with_before_after_audit(self):
        new = self.course.description.replace("explains", "describes")
        r = self.call(self.inst, "patch", f"/courses/{self.course.pk}/", {"description": new, "color": "c-teal"})
        self.assertEqual(r.status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual((self.course.description, self.course.color), (new, "c-teal"))
        self.assertIsNone(self.rev())
        log = AuditLog.objects.filter(action=A.COURSE_MINOR_EDIT).latest("id")
        self.assertIn("explains", log.metadata["changes"]["description"][0])
        self.assertIn("describes", log.metadata["changes"]["description"][1])

    def test_reverting_a_proposal_removes_it(self):
        self.call(self.inst, "patch", f"/courses/{self.course.pk}/", {"title": "A Brand New Course Title"})
        self.assertIsNotNone(self.rev())
        self.call(self.inst, "patch", f"/courses/{self.course.pk}/", {"title": "Amina's Published Course"})
        self.assertFalse(CourseRevision.objects.filter(course=self.course, status__in=CourseRevision.OPEN).exists())

    def test_curriculum_additions_wait_and_minor_renames_go_live(self):
        payload = self.curriculum()
        payload["modules"][0]["lessons"][0]["title"] = "Lesson 1.1:"
        payload["modules"][0]["lessons"].append({"title": "A brand new lesson", "type": "reading", "duration": "8 min"})
        r = self.call(self.inst, "put", f"/courses/{self.course.pk}/curriculum/", payload)
        self.assertEqual(r.status_code, 200)
        self.assertEqual([les["title"] for les in r.json()["curriculum"][0]["lessons"]],
                         ["Lesson 1.1:", "Lesson 1.2", "A brand new lesson"])
        self.assertEqual(Lesson.objects.filter(module__course=self.course).count(), 4)  # nothing added live
        self.assertEqual(Lesson.objects.get(pk=payload["modules"][0]["lessons"][0]["id"]).title, "Lesson 1.1:")
        self.assertIn("curriculum", self.rev().changes)

    def test_proposed_thumbnail_is_private_until_approved(self):
        r = self.call(self.inst, "post", f"/courses/{self.course.pk}/thumbnail/",
                      {"file": upload("t.jpg", image_bytes())}, multipart=True)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["thumbnailUrl"].endswith("/revision-thumbnail/"))
        self.course.refresh_from_db()
        self.assertFalse(self.course.thumbnail)                                  # not public
        self.assertIsNone(self.client.get(f"/api/v1/courses/{self.course.pk}/").json()["thumbnailUrl"])
        url = f"/courses/{self.course.pk}/revision-thumbnail/"
        own = self.call(self.inst, "get", url)
        self.assertEqual((own.status_code, own["Content-Type"]), (200, "image/jpeg"))
        self.assertEqual(self.call(self.client_for(self.farah), "get", url).status_code, 404)
        self.assertEqual(self.call(self.client_for(self.student), "get", url).status_code, 403)
        self.assertEqual(self.client.get(f"/api/v1/manage{url}").status_code, 401)
        self.submit()
        self.assertEqual(self.admin_call("post", f"/revisions/{self.rev().pk}/approve/").status_code, 200)
        self.course.refresh_from_db()
        self.assertTrue(self.course.thumbnail.url.startswith("/media/"))

    def test_structural_single_item_edits_point_to_the_builder(self):
        for method, path, data in (
            ("post", f"/courses/{self.course.pk}/modules/", {"title": "New"}),
            ("post", f"/modules/{self.course.modules.first().pk}/lessons/", {"title": "New lesson", "type": "video", "duration": "5:00"}),
            ("delete", f"/lessons/{Lesson.objects.filter(module__course=self.course).first().pk}/", None),
            ("delete", f"/modules/{self.course.modules.first().pk}/", None),
        ):  # materials are staged for review since Phase 14 (test_material_revisions.py)
            r = self.call(self.inst, method, path, data)
            self.assertEqual(r.status_code, 409, path)
        self.assertEqual(Lesson.objects.filter(module__course=self.course).count(), 4)

    def test_lesson_patch_is_classified(self):
        lesson = Lesson.objects.filter(module__course=self.course).first()
        r = self.call(self.inst, "patch", f"/lessons/{lesson.pk}/", {"duration": "11:00"})
        self.assertEqual(r.status_code, 200)
        lesson.refresh_from_db()
        self.assertEqual(lesson.duration_label, "11:00")
        r = self.call(self.inst, "patch", f"/lessons/{lesson.pk}/", {"type": "reading"})
        self.assertEqual(r.status_code, 202)
        lesson.refresh_from_db()
        self.assertEqual(lesson.type, "video")

    def test_admins_edit_live_and_approval_off_means_live(self):
        r = self.call(self.adm, "patch", f"/courses/{self.course.pk}/", {"title": "Admin Fixed The Title"})
        self.assertEqual(r.status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Admin Fixed The Title")
        ps = PlatformSettings.load()
        ps.course_approval_required = False
        ps.save()
        self.call(self.inst, "patch", f"/courses/{self.course.pk}/", {"title": "Instructor Title Without Review"})
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Instructor Title Without Review")
        self.assertIsNone(self.rev())


class ReviewFlowTests(RevisionFixture):
    def propose(self):
        self.call(self.inst, "patch", f"/courses/{self.course.pk}/", {"title": "A Brand New Course Title", "level": "Advanced"})
        payload = self.curriculum()
        payload["modules"][1]["lessons"].append({"title": "Bonus lesson", "type": "video", "duration": "5:00"})
        self.call(self.inst, "put", f"/courses/{self.course.pk}/curriculum/", payload)
        return payload

    def test_submit_review_approve_keeps_lesson_ids(self):
        self.propose()
        ids_before = set(Lesson.objects.filter(module__course=self.course).values_list("pk", flat=True))
        self.assertEqual(self.submit().json()["revision"]["status"], "pending")
        # Editing is blocked while in review; the instructor can withdraw.
        self.assertEqual(self.call(self.inst, "patch", f"/courses/{self.course.pk}/", {"title": "Another Title Here"}).status_code, 409)
        queue = self.admin_call("get", "/courses/queue/").json()
        item = next(i for i in queue if i["courseId"] == self.course.pk)
        self.assertEqual((item["kind"], item["changes"]), ("revision", ["Title", "Level", "Curriculum"]))
        self.assertEqual(self.admin_call("get", "/courses/queue/summary/").json(), {"count": 1})
        review = self.admin_call("get", f"/courses/{self.course.pk}/review/").json()
        self.assertEqual(review["fields"][0], {"field": "title", "label": "Title", "before": "Amina's Published Course",
                                                "after": "A Brand New Course Title"})
        self.assertEqual(review["curriculum"], [{"change": "added", "what": "Lesson", "title": "Bonus lesson",
                                                 "detail": "video · Module 2"}])
        self.assertEqual(self.public_title(), "Amina's Published Course")
        r = self.admin_call("post", f"/revisions/{self.rev().pk}/approve/")
        self.assertEqual(r.status_code, 200, r.content)
        self.course.refresh_from_db()
        self.assertEqual((self.course.title, self.course.level, self.course.content_version),
                         ("A Brand New Course Title", "Advanced", 1))
        ids_after = set(Lesson.objects.filter(module__course=self.course).values_list("pk", flat=True))
        self.assertTrue(ids_before < ids_after)                                # same ids + one new lesson
        self.assertEqual(self.course.lessons_count, 5)
        self.assertEqual(self.public_title(), "A Brand New Course Title")
        self.assertEqual(self.rev().status, "approved")
        self.assertTrue(CourseReviewDecision.objects.filter(revision=self.rev(), decision="approved").exists())
        self.assertTrue(AuditLog.objects.filter(action=A.REVISION_APPROVED, target_id=str(self.course.pk)).exists())

    def test_reject_then_edit_and_resubmit(self):
        self.propose()
        self.submit()
        bad = self.admin_call("post", f"/revisions/{self.rev().pk}/reject/", {"reason": "Other"})
        self.assertEqual(bad.status_code, 400)
        r = self.admin_call("post", f"/revisions/{self.rev().pk}/reject/",
                            {"reason": "Content policy issue", "message": "Please keep the original level."})
        self.assertEqual(r.status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Amina's Published Course")
        detail = self.call(self.inst, "get", f"/courses/{self.course.pk}/").json()
        self.assertEqual((detail["revision"]["status"], detail["revision"]["message"]),
                         ("rejected", "Please keep the original level."))
        self.call(self.inst, "patch", f"/courses/{self.course.pk}/", {"level": "Beginner"})
        self.assertEqual(self.submit().status_code, 200)
        self.assertEqual(self.rev().changes["course"], {"title": "A Brand New Course Title"})

    def test_withdraw_and_discard(self):
        self.propose()
        self.submit()
        self.assertEqual(self.call(self.inst, "post", f"/courses/{self.course.pk}/withdraw/").json()["revision"]["status"], "draft")
        self.assertEqual(self.course.__class__.objects.get(pk=self.course.pk).status, "published")
        r = self.call(self.inst, "post", f"/courses/{self.course.pk}/discard/")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["revision"])
        self.assertEqual(r.json()["title"], "Amina's Published Course")
        self.assertEqual(self.rev().status, "discarded")
        self.assertEqual(self.submit().status_code, 409)                         # nothing to submit

    def test_crafted_requests_cannot_apply_a_revision(self):
        self.propose()
        rid = self.rev().pk
        self.assertEqual(self.admin_call("post", f"/revisions/{rid}/approve/").status_code, 409)  # not submitted
        self.submit()
        r = self.call(self.inst, "post", f"/../admin/revisions/{rid}/approve/")
        self.assertIn(r.status_code, (403, 404))
        import json
        r = self.inst.post(f"{ADMIN}/revisions/{rid}/approve/", json.dumps({}), content_type="application/json",
                           headers={"X-CSRFToken": self.inst.cookies["csrftoken"].value})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.call(self.inst, "post", f"/courses/{self.course.pk}/approve/").status_code, 403)
        other = self.client_for(self.farah)
        self.assertEqual(self.call(other, "post", f"/courses/{self.course.pk}/discard/").status_code, 404)
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Amina's Published Course")

    def test_conflict_when_live_changed_meanwhile(self):
        self.propose()
        self.submit()
        Course.objects.filter(pk=self.course.pk).update(title="Changed By Django Admin")
        r = self.admin_call("post", f"/revisions/{self.rev().pk}/approve/")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["conflicts"][0]["field"], "title")
        r = self.admin_call("post", f"/revisions/{self.rev().pk}/approve/", {"force": True})
        self.assertEqual(r.status_code, 200)
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "A Brand New Course Title")

    def test_one_open_revision_per_course(self):
        self.propose()
        with self.assertRaises(IntegrityError), transaction.atomic():
            CourseRevision.objects.create(course=self.course, status="draft", changes={"course": {"title": "x"}})

    def test_unpublish_applies_and_archive_discards(self):
        self.propose()
        self.call(self.inst, "post", f"/courses/{self.course.pk}/unpublish/")
        self.course.refresh_from_db()
        self.assertEqual((self.course.status, self.course.title), ("draft", "A Brand New Course Title"))
        other = self.make_course(self.amina, "Second Published Course", status="published")
        self.call(self.inst, "patch", f"/courses/{other.pk}/", {"title": "Second Course With A New Title"})
        self.call(self.inst, "post", f"/courses/{other.pk}/archive/")
        other.refresh_from_db()
        self.assertEqual((other.status, other.title), ("archived", "Second Published Course"))
        self.assertEqual(CourseRevision.objects.get(course=other).status, "discarded")

    def test_non_admins_cannot_use_the_course_admin_api(self):
        for client in (self.inst, self.client_for(self.student)):
            for path in ("/courses/queue/", "/courses/queue/summary/", f"/courses/{self.course.pk}/review/", "/categories/"):
                self.assertEqual(client.get(f"{ADMIN}{path}").status_code, 403, path)
        self.assertEqual(self.client.get(f"{ADMIN}/courses/queue/").status_code, 401)
