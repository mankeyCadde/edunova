"""Demo-data safety and shared seeding helpers (Phase 4).

Demo data must NEVER be written to the real database (owner decision, 2026-12-07). Two checks,
both must pass, against the connection that is actually open:

1. settings.IS_DEMO_DATABASE is True (only config.settings.demo and the throwaway test database);
2. the open database file is not the real database (settings.REAL_DATABASE_PATH).
"""
import secrets
import string
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings
from django.core.management.base import CommandError
from django.db import connection


class NotADemoDatabase(CommandError):
    pass


def assert_demo_database():
    if not getattr(settings, "IS_DEMO_DATABASE", False):
        raise NotADemoDatabase(
            "Refusing to seed: this is not the demo database. Run with "
            "DJANGO_SETTINGS_MODULE=config.settings.demo (data goes to backend/demo_data/)."
        )
    name = str(connection.settings_dict.get("NAME") or "")
    in_memory = name == ":memory:" or name.startswith("file:") or "mode=memory" in name
    if not in_memory and Path(name).resolve() == Path(settings.REAL_DATABASE_PATH).resolve():
        raise NotADemoDatabase(f"Refusing to seed: {name} is the real database.")


def generate_demo_password():
    """A strong random password that satisfies every password validator."""
    alphabet = string.ascii_letters + string.digits
    return "Demo-" + "".join(secrets.choice(alphabet) for _ in range(14)) + "!9a"


@dataclass
class SeedContext:
    password: str
    reset_passwords: bool = False
    counts: dict = field(default_factory=dict)

    def count(self, key, created):
        bucket = self.counts.setdefault(key, {"created": 0, "updated": 0})
        bucket["created" if created else "updated"] += 1
