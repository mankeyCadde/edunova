"""Phase 14 (U44): learning materials of a published course go into its open changes (U43) and become live only
when an administrator approves; staged files stay private and are cleaned up on withdraw/discard/approve."""
from apps.core.storage import private_storage
from apps.courses.models import Lesson, LessonResource

from .test_manage import upload
from .test_revisions import RevisionFixture

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


class MaterialRevisionTests(RevisionFixture):
    def setUp(self):
        super().setUp()
        self.lesson = Lesson.objects.filter(module__course=self.course).order_by("module__order", "order").first()
        self.live = LessonResource.objects.create(lesson=self.lesson, title="Old notes", kind="link", url="https://example.com/old")

    def add_link(self, title="MDN Flexbox", url="https://developer.mozilla.org/flexbox"):
        return self.call(self.inst, "post", f"/lessons/{self.lesson.pk}/resources/", {"title": title, "url": url})

    def add_pdf(self):
        return self.call(self.inst, "post", f"/lessons/{self.lesson.pk}/resources/",
                         {"file": upload("cheat-sheet.pdf", PDF, "application/pdf")}, multipart=True)

    def lesson_resources(self, client=None):
        detail = self.call(client or self.inst, "get", f"/courses/{self.course.pk}/").json()
        lessons = {les["id"]: les for m in detail["curriculum"] for les in m["lessons"]}
        return lessons[self.lesson.pk]["resources"]

    def test_added_materials_wait_for_approval(self):
        self.assertEqual(self.add_link().status_code, 202)
        response = self.add_pdf()
        self.assertEqual(response.status_code, 202, response.content)
        self.assertEqual(self.lesson.resources.count(), 1)  # students still see only the live material
        staged = [a["file"] for a in self.rev().changes["materials"]["add"] if a["file"]]
        self.assertTrue(staged[0].startswith("revision-materials/") and private_storage().exists(staged[0]))
        rows = self.lesson_resources()
        self.assertEqual([(r["title"], r.get("pending", False)) for r in rows],
                         [("Old notes", False), ("MDN Flexbox", True), ("cheat-sheet.pdf", True)])
        self.assertIn("Materials", revisions_labels(self.rev()))
        self.assertEqual(self.submit().status_code, 200)
        diff = self.admin_call("get", f"/courses/{self.course.pk}/review/").json()
        self.assertEqual({(c["what"], c["change"], c["title"]) for c in diff["curriculum"] if c["what"] == "Material"},
                         {("Material", "added", "MDN Flexbox"), ("Material", "added", "cheat-sheet.pdf")})
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.admin_call("post", f"/revisions/{self.rev().pk}/approve/").status_code, 200)
        self.assertEqual(sorted(self.lesson.resources.values_list("title", flat=True)), ["MDN Flexbox", "Old notes", "cheat-sheet.pdf"])
        pdf = self.lesson.resources.get(title="cheat-sheet.pdf")
        self.assertEqual((pdf.kind, pdf.original_name), ("pdf", "cheat-sheet.pdf"))
        with pdf.file.open("rb") as fh:
            self.assertEqual(fh.read(), PDF)
        self.assertFalse(private_storage().exists(staged[0]))

    def test_removal_waits_and_can_be_taken_back(self):
        self.assertEqual(self.call(self.inst, "delete", f"/resources/{self.live.pk}/").status_code, 202)
        self.assertTrue(LessonResource.objects.filter(pk=self.live.pk).exists())
        self.assertTrue(self.lesson_resources()[0]["pendingRemoval"])
        r = self.call(self.inst, "delete", f"/courses/{self.course.pk}/pending-materials/?resource={self.live.pk}")
        self.assertEqual(r.status_code, 204)
        self.assertFalse(self.rev() and self.rev().changes.get("materials"))  # nothing left to review
        self.call(self.inst, "delete", f"/resources/{self.live.pk}/")
        self.submit()
        self.admin_call("post", f"/revisions/{self.rev().pk}/approve/")
        self.assertFalse(LessonResource.objects.filter(pk=self.live.pk).exists())

    def test_withdrawing_or_discarding_deletes_staged_files(self):
        self.add_pdf()
        entry = self.rev().changes["materials"]["add"][0]
        with self.captureOnCommitCallbacks(execute=True):
            r = self.call(self.inst, "delete", f"/courses/{self.course.pk}/pending-materials/?key={entry['key']}")
        self.assertEqual(r.status_code, 204)
        self.assertFalse(private_storage().exists(entry["file"]))
        self.add_pdf()
        name = self.rev().changes["materials"]["add"][0]["file"]
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.call(self.inst, "post", f"/courses/{self.course.pk}/discard/").status_code, 200)
        self.assertFalse(private_storage().exists(name))

    def test_rules_still_apply_and_others_are_refused(self):
        self.add_link("Same title")
        self.assertEqual(self.add_link("Same title").status_code, 400)
        self.assertEqual(self.add_link("Old notes").status_code, 400)  # a live title
        self.assertEqual(self.add_link("Unsafe", "http://example.com").status_code, 400)  # https only
        bad = self.call(self.inst, "post", f"/lessons/{self.lesson.pk}/resources/",
                        {"file": upload("virus.pdf", b"MZ\x90\x00binary", "application/pdf")}, multipart=True)
        self.assertEqual(bad.status_code, 400)
        farah = self.client_for(self.farah)
        self.assertEqual(self.call(farah, "delete", f"/courses/{self.course.pk}/pending-materials/?key={'0' * 32}").status_code, 404)
        self.assertEqual(self.call(farah, "post", f"/lessons/{self.lesson.pk}/resources/", {"title": "x", "url": "https://x.so"}).status_code, 404)
        r = self.call(self.inst, "patch", f"/resources/{self.live.pk}/", {"url": "https://example.com/new"})
        self.assertEqual(r.status_code, 409)  # a link's address can't change on a published course
        r = self.call(self.inst, "patch", f"/resources/{self.live.pk}/", {"title": "Renamed notes"})
        self.assertEqual(r.status_code, 200)  # renaming stays live

    def test_lesson_deleted_meanwhile_blocks_approval(self):
        self.add_link()
        self.submit()
        Lesson.objects.filter(pk=self.lesson.pk).delete()  # e.g. removed in Django admin
        r = self.admin_call("post", f"/revisions/{self.rev().pk}/approve/")
        self.assertEqual(r.status_code, 409)

    def test_admins_and_drafts_edit_live(self):
        r = self.call(self.adm, "post", f"/lessons/{self.lesson.pk}/resources/", {"title": "Admin link", "url": "https://x.so/a"})
        self.assertEqual(r.status_code, 201)
        draft = self.make_course(self.amina, "Amina's Draft Course For Materials")
        lesson = Lesson.objects.filter(module__course=draft).first()
        r = self.call(self.inst, "post", f"/lessons/{lesson.pk}/resources/", {"title": "Live link", "url": "https://x.so/b"})
        self.assertEqual(r.status_code, 201)


def revisions_labels(rev):
    from apps.courses import revisions

    return revisions.changed_labels(rev)
