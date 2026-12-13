"""python manage.py seed_demo — fill the DEMO database with the prototype's sample data.

    DJANGO_SETTINGS_MODULE=config.settings.demo python manage.py migrate
    DJANGO_SETTINGS_MODULE=config.settings.demo python manage.py seed_demo

* Refuses to run against anything but the demo database (apps.core.demo.assert_demo_database).
* Idempotent: natural keys + update_or_create, so running it twice creates no duplicates.
* Grows with the phases: each phase appends its app's seeder to SEEDERS (only models that exist).
* Demo passwords: DEMO_PASSWORD env var, or a random one generated on first run and written ONLY
  to backend/demo_data/demo_credentials.txt (mode 600; never printed, so it stays out of logs). Existing users keep their password
  unless --reset-passwords is given.
"""
import importlib
import os
from pathlib import Path

from django.conf import settings
from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.demo import SeedContext, assert_demo_database, generate_demo_password

# Dependency order. Phase 4: core (testimonials), accounts (demo users), courses (catalog).
SEEDERS = ["apps.core.seed", "apps.accounts.seed", "apps.courses.seed", "apps.learning.seed", "apps.quizzes.seed",
           "apps.assignments.seed", "apps.communication.seed", "apps.gradebook.seed",
           "apps.learning.seed_progress"]  # Phase 12: needs completions, quiz attempts and study days


class Command(BaseCommand):
    help = "Seed the separate DEMO database with sample data (never the real database)."

    def add_arguments(self, parser):
        parser.add_argument("--reset-passwords", action="store_true", help="Also reset existing demo users' passwords.")

    def handle(self, *args, **options):
        assert_demo_database()

        password = os.environ.get("DEMO_PASSWORD") or ""
        generated = not password
        if generated:
            password = generate_demo_password()
        else:
            try:
                password_validation.validate_password(password)
            except ValidationError as exc:
                raise CommandError(f"DEMO_PASSWORD is too weak: {' '.join(exc.messages)}")

        ctx = SeedContext(password=password, reset_passwords=options["reset_passwords"])
        with transaction.atomic():
            for module_path in SEEDERS:
                importlib.import_module(module_path).run(ctx)

        for key, bucket in ctx.counts.items():
            self.stdout.write(f"  {key:<20} created {bucket['created']:>3}   updated {bucket['updated']:>3}")
        new_users = ctx.counts.get("users", {}).get("created", 0)
        if generated and new_users:
            self._save_credentials(password)
        self.stdout.write(self.style.SUCCESS("Demo data ready."))

    def _save_credentials(self, password):
        demo_dir = Path(getattr(settings, "DEMO_DIR", settings.BASE_DIR / "demo_data"))
        if not demo_dir.is_dir():  # test database: nothing to write
            return
        target = demo_dir / "demo_credentials.txt"
        target.write_text(
            "EduNova DEMO database only (backend/demo_data/demo.sqlite3). Never use these elsewhere.\n"
            f"Password for every NEW demo account: {password}\n"
            "Accounts: admin@edunova.so (LMS admin + Django superuser), amina.yusuf@edunova.so (instructor), "
            "student@edunova.so (student), and the others listed by `seed_demo`.\n"
        )
        target.chmod(0o600)
        self.stdout.write(self.style.WARNING(f"New demo accounts use the password written to {target} (mode 600)."))
