"""The existing frontend is served unchanged (Phase 0), nothing else is exposed (Phase 0),
and dashboard folders are guarded by role (Phase 2)."""
import re
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from apps.core.frontend import ROLE_DIRECTORIES, resolve_frontend_file, role_directory_of

FRONTEND = Path(settings.FRONTEND_DIR)
BACKEND = Path(settings.BASE_DIR)
EXPECTED_TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}


def frontend_pages():
    """Every .html page of the frontend (the backend folder is not part of the frontend)."""
    pages = []
    for file in sorted(FRONTEND.rglob("*.html")):
        rel = file.relative_to(FRONTEND)
        if rel.parts[0] in {"backend", ".git"}:
            continue
        pages.append(rel.as_posix())
    return pages


def body_of(response):
    return b"".join(response.streaming_content) if response.streaming else response.content


class RoleClientsMixin:
    """Logged-in clients for each LMS role (dashboard pages are role-guarded since Phase 2)."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.role_users = {
            role: User.objects.create_user(f"{role}@pages.test", "Str0ng-Passw0rd!", role=role)
            for role in ROLE_DIRECTORIES
        }

    def get_page(self, url):
        """GET a page as a user allowed to see it (anonymous for public pages)."""
        role = role_directory_of(url.lstrip("/"))
        client = self.client_class()
        if role:
            client.force_login(self.role_users[role])
        return client.get(url)


class FrontendPagesTests(RoleClientsMixin, TestCase):
    # The prototype's 28 pages + the small D8 pages added in Phase 10 (same shells, existing classes only).
    D8_PAGES = {"student/notifications.html", "instructor/notifications.html", "admin/notifications.html",
                "instructor/questions.html", "admin/audit-log.html", "verify-certificate.html",
                "instructor/profile.html", "verify-email.html"}  # Phase 14

    def test_frontend_has_the_expected_pages(self):
        pages = set(frontend_pages())
        self.assertLessEqual(self.D8_PAGES, pages)
        self.assertEqual(len(pages - self.D8_PAGES), 28, sorted(pages))

    def test_every_page_is_served_unchanged(self):
        for rel in frontend_pages():
            with self.subTest(page=rel):
                response = self.get_page(f"/{rel}")
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response["Content-Type"].startswith("text/html"))
                self.assertEqual(body_of(response), (FRONTEND / rel).read_bytes())

    def test_root_serves_index(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body_of(response), (FRONTEND / "index.html").read_bytes())

    def test_admin_frontend_page_is_not_django_admin(self):
        response = self.get_page("/admin/dashboard.html")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body_of(response), (FRONTEND / "admin/dashboard.html").read_bytes())

    def test_role_folders_redirect_to_their_dashboard(self):
        for role in ("student", "instructor", "admin"):
            with self.subTest(role=role):
                for url in (f"/{role}", f"/{role}/"):
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, 302)
                    self.assertEqual(response["Location"], f"/{role}/dashboard.html")

    def test_every_local_asset_and_link_referenced_by_pages_resolves(self):
        """All local CSS/JS (and links to other pages) used by the HTML must load with the right type."""
        ref = re.compile(r"""(?:href|src)\s*=\s*["']([^"']+)["']""", re.I)
        checked = set()
        for rel in frontend_pages():
            html = (FRONTEND / rel).read_text(encoding="utf-8")
            for target in ref.findall(html):
                if target.startswith(("http:", "https:", "//", "#", "mailto:", "tel:", "data:", "javascript:")):
                    continue
                url = urlsplit(urljoin(f"/{rel}", target)).path
                if url in checked or not url.endswith((".html", ".css", ".js")):
                    continue
                checked.add(url)
                with self.subTest(page=rel, target=target):
                    self.assertIsNotNone(resolve_frontend_file(url.lstrip("/")), f"link target missing: {url}")
                    response = self.get_page(url)
                    self.assertEqual(response.status_code, 200, url)
                    suffix = Path(url).suffix
                    self.assertTrue(response["Content-Type"].startswith(EXPECTED_TYPES[suffix]), response["Content-Type"])
        # 3 CSS + 14 JS files exist; all of them are referenced by at least one page.
        self.assertGreaterEqual(len([u for u in checked if u.endswith(".css")]), 3)
        self.assertGreaterEqual(len([u for u in checked if u.endswith(".js")]), 14)

    def test_every_css_and_js_file_on_disk_is_served(self):
        for file in [*FRONTEND.glob("css/*.css"), *FRONTEND.glob("js/*.js"), *FRONTEND.glob("js/pages/*.js")]:
            rel = file.relative_to(FRONTEND).as_posix()
            with self.subTest(file=rel):
                response = self.client.get(f"/{rel}")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(body_of(response), file.read_bytes())

    def test_security_headers_on_pages(self):
        response = self.client.get("/index.html")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["Referrer-Policy"], "same-origin")
        self.assertEqual(response["Cache-Control"], "no-cache")

    def test_unknown_page_returns_frontend_404_page_with_404_status(self):
        from apps.core.frontend import with_base_href

        for url in ("/does-not-exist.html", "/student/nope.html"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404)
                # The unchanged 404.html, plus <base href="/"> so its relative CSS/JS also load
                # when served for a missing page inside a folder (Phase 3 fix).
                self.assertEqual(response.content, with_base_href((FRONTEND / "404.html").read_bytes()))
                self.assertIn(b'<base href="/">', response.content)

    def test_only_get_and_head_are_allowed(self):
        self.assertEqual(self.client.head("/index.html").status_code, 200)
        self.assertEqual(self.client.post("/index.html").status_code, 405)
        self.assertEqual(self.client.put("/index.html").status_code, 405)
        self.assertEqual(self.client.delete("/index.html").status_code, 405)


class PageGuardTests(RoleClientsMixin, TestCase):
    """Phase 2: student/, instructor/ and admin/ pages need a logged-in user with that LMS role."""

    def test_anonymous_users_are_sent_to_login_with_next(self):
        response = self.client.get("/instructor/courses.html?status=draft")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/login.html?next=/instructor/courses.html%3Fstatus%3Ddraft")

    def test_wrong_role_is_sent_to_own_dashboard(self):
        for role, user in self.role_users.items():
            for other in ROLE_DIRECTORIES:
                if other == role:
                    continue
                with self.subTest(user=role, page=other):
                    self.client.force_login(user)
                    response = self.client.get(f"/{other}/dashboard.html")
                    self.assertEqual(response.status_code, 302)
                    self.assertEqual(response["Location"], f"/{role}/dashboard.html")

    def test_lms_admin_role_not_django_staff_decides_admin_pages(self):
        admin = self.role_users["admin"]
        self.assertFalse(admin.is_staff)  # LMS admin without Django back-office access (U12)
        self.client.force_login(admin)
        self.assertEqual(self.client.get("/admin/users.html").status_code, 200)
        self.assertEqual(self.client.get("/django-admin/").status_code, 302)  # Django admin: needs is_staff

    def test_role_pages_are_private_to_the_browser_cache(self):
        response = self.get_page("/student/dashboard.html")
        self.assertEqual(response["Cache-Control"], "private, no-cache")

    def test_unknown_page_in_role_folder_is_404_not_redirect(self):
        self.assertEqual(self.client.get("/student/nope.html").status_code, 404)

    def test_public_pages_and_assets_need_no_login(self):
        for url in ("/index.html", "/login.html", "/courses.html", "/css/dashboard.css", "/js/dashboard.js"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)


class SensitiveFilesTests(TestCase):  # requests go through middleware that reads PlatformSettings
    """§2.5: backend source, secrets, database, git and docs must never be reachable."""

    SENSITIVE_PATHS = [
        "/backend/manage.py",
        "/backend/.env",
        "/backend/.env.example",
        "/backend/db.sqlite3",
        "/backend/requirements.txt",
        "/backend/config/settings/base.py",
        "/backend/config/urls.py",
        "/backend/apps/core/frontend.py",
        "/backend/.venv/pyvenv.cfg",
        "/backend/",
        "/backend",
        "/backend/backups/",
        "/backend/private_media/",
        "/.env",
        "/.git/config",
        "/.git/HEAD",
        "/.gitignore",
        "/README.md",
        "/BACKEND_PROGRESS.md",
        "/js/",
        "/css/",
        "/js/pages/",
        # traversal and encoding tricks
        "/js/../backend/.env",
        "/css/../backend/manage.py",
        "/student/../backend/config/settings/base.py",
        "/js/%2e%2e/backend/.env",
        "/%2e%2e/backend/.env",
        "/student/..%2fbackend%2f.env",
        "/js/pages/..%2f..%2fbackend%2fmanage.py",
        "/index.html/../backend/.env",
        "/index.html%5c..%5cbackend%5c.env",
        "/js/data.js%00.html",
        "/%2e%2e/%2e%2e/etc/passwd",
        "/....//backend/.env",
        "/css/style.css/",
        "/js/data.js.map",
        "/JS/DATA.JS",
    ]

    def test_sensitive_paths_return_404_without_leaking_content(self):
        secret_markers = [
            (BACKEND / ".env").read_bytes() if (BACKEND / ".env").exists() else b"",
            (BACKEND / "manage.py").read_bytes(),
            b"DJANGO_SECRET_KEY",
            b"[core]",  # .git/config
        ]
        for url in self.SENSITIVE_PATHS:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404, url)
                content = response.content
                for marker in secret_markers:
                    if marker:
                        self.assertNotIn(marker, content)

    def test_allowlist_rejects_unsafe_strings(self):
        from apps.core.frontend import is_allowed_path

        for path in ["../x.html", ".env", "backend/x.html", "js/.hidden.js", "student/../x.html",
                     "css\\style.css", "a\x00.html", "Index.html", "js/x/y.js", "x.htm", ""]:
            with self.subTest(path=path):
                self.assertFalse(is_allowed_path(path))
        for path in ["index.html", "404.html", "admin/users.html", "css/style.css", "js/i18n.js", "js/pages/course-builder.js"]:
            with self.subTest(path=path):
                self.assertTrue(is_allowed_path(path))


class SymlinkEscapeTests(TestCase):  # requests go through middleware that reads PlatformSettings
    """A symlink inside an allowed folder must not expose files outside the frontend root."""

    def test_symlink_pointing_outside_frontend_is_not_served(self):
        with tempfile.TemporaryDirectory() as tmp_root, tempfile.TemporaryDirectory() as outside:
            root = Path(tmp_root)
            (root / "css").mkdir()
            (root / "css" / "ok.css").write_text("body{}")
            (root / "404.html").write_text("<p>missing</p>")
            secret = Path(outside) / "secret.txt"
            secret.write_text("TOP-SECRET")
            (root / "css" / "evil.css").symlink_to(secret)
            (root / "leak.html").symlink_to(secret)

            with override_settings(FRONTEND_DIR=root):
                self.assertEqual(self.client.get("/css/ok.css").status_code, 200)
                for url in ("/css/evil.css", "/leak.html"):
                    with self.subTest(url=url):
                        response = self.client.get(url)
                        self.assertEqual(response.status_code, 404)
                        self.assertNotIn(b"TOP-SECRET", response.content)

    def test_symlink_into_backend_is_not_served(self):
        with tempfile.TemporaryDirectory() as tmp_root:
            root = Path(tmp_root)
            (root / "js").mkdir()
            (root / "404.html").write_text("<p>missing</p>")
            (root / "js" / "settings.js").symlink_to(BACKEND / "config" / "settings" / "base.py")
            with override_settings(FRONTEND_DIR=root):
                response = self.client.get("/js/settings.js")
                self.assertEqual(response.status_code, 404)
                self.assertNotIn(b"SECRET_KEY", response.content)
