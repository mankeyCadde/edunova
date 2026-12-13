"""Phase 15 deployment helpers: collect_frontend copies exactly the allowlisted files (§2.5), and the
logging configuration used in production is valid and writes our own messages to the optional file."""
import logging
import logging.config
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase

from apps.core.management.commands.collect_frontend import MARKER
from config.settings.base import logging_config

from .test_frontend import FRONTEND, frontend_pages


class CollectFrontendTests(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="edunova-build-test-"))
        self.out = self.tmp / "frontend_build"

    def build(self):
        stdout = StringIO()
        call_command("collect_frontend", output=str(self.out), stdout=stdout)
        return stdout.getvalue()

    def files(self):
        return {p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file()} - {MARKER}

    def test_exactly_the_pages_css_and_js_are_copied_unchanged(self):
        self.assertIn("Copied", self.build())
        expected = set(frontend_pages())
        expected |= {p.relative_to(FRONTEND).as_posix() for p in (FRONTEND / "css").glob("*.css")}
        expected |= {p.relative_to(FRONTEND).as_posix() for p in (FRONTEND / "js").rglob("*.js")}
        self.assertEqual(self.files(), expected)
        for rel in expected:
            self.assertEqual((self.out / rel).read_bytes(), (FRONTEND / rel).read_bytes(), rel)

    def test_nothing_private_is_ever_copied(self):
        self.build()
        for rel in self.files():
            self.assertFalse(rel.startswith(("backend/", ".git", "backups", "media")), rel)
            self.assertTrue(rel.endswith((".html", ".css", ".js")), rel)
        for name in (".env", "manage.py", "db.sqlite3", "README.md", "BACKEND_PROGRESS.md", ".gitignore", "requirements.txt"):
            self.assertFalse(any(Path(rel).name == name for rel in self.files()), name)

    def test_rebuild_removes_stale_files_and_a_foreign_folder_is_never_emptied(self):
        self.build()
        (self.out / "stale.html").write_text("old")
        self.build()
        self.assertFalse((self.out / "stale.html").exists())
        foreign = self.tmp / "someone-elses-folder"
        foreign.mkdir()
        (foreign / "important.txt").write_text("keep me")
        with self.assertRaises(CommandError):
            call_command("collect_frontend", output=str(foreign), stdout=StringIO())
        self.assertTrue((foreign / "important.txt").exists())
        with self.assertRaises(CommandError):
            call_command("collect_frontend", output=str(FRONTEND), stdout=StringIO())


class LoggingConfigTests(SimpleTestCase):
    def tearDown(self):
        from django.conf import settings

        logging.config.dictConfig(settings.LOGGING)  # put the test configuration back

    def test_production_logging_with_a_file(self):
        log_file = Path(tempfile.mkdtemp(prefix="edunova-log-test-")) / "edunova.log"
        config = logging_config("WARNING", "INFO", str(log_file))
        logging.config.dictConfig(config)
        logging.getLogger("apps.core.example").info("backup created")
        logging.getLogger("django.example").info("library chatter")  # below the root level
        logging.getLogger("django.example").warning("library warning")
        for handler in logging.getLogger("apps").handlers:
            handler.flush()
        text = log_file.read_text()
        self.assertIn("INFO", text)
        self.assertIn("apps.core.example: backup created", text)
        self.assertIn("library warning", text)
        self.assertNotIn("library chatter", text)
        self.assertEqual(config["handlers"]["file"]["class"], "logging.handlers.RotatingFileHandler")

    def test_console_only_by_default(self):
        self.assertEqual(set(logging_config()["handlers"]), {"console"})


class ProductionSettingsTests(SimpleTestCase):
    """The production settings module, loaded in a fresh process with a development-style environment."""

    def load(self, **extra):
        import json
        import os
        import subprocess
        import sys

        from django.conf import settings

        env = {**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings.prod", "DJANGO_DEBUG": "False",
               "DJANGO_SECRET_KEY": "k" * 60, "DJANGO_ALLOWED_HOSTS": "lms.example.so", **extra}
        code = ("import django, json; django.setup(); from django.conf import settings as s; "
                "print(json.dumps({'docs': s.API_DOCS_ENABLED, 'debug': s.DEBUG, 'media': s.SERVE_PUBLIC_MEDIA, "
                "'proxies': s.REST_FRAMEWORK['NUM_PROXIES'], 'csp': s.CSP_ENABLED}))")
        out = subprocess.run([sys.executable, "-c", code], cwd=settings.BASE_DIR, env=env, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_development_flags_do_not_leak_into_production(self):
        loaded = self.load(API_DOCS_ENABLED="True", DJANGO_SERVE_PUBLIC_MEDIA="False")
        self.assertEqual(loaded, {"docs": False, "debug": False, "media": False, "proxies": 0, "csp": True})
        self.assertTrue(self.load(DJANGO_PROD_API_DOCS="True")["docs"])
        self.assertEqual(self.load(DJANGO_NUM_PROXIES="1")["proxies"], 1)
