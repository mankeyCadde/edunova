"""Demo / development data settings (Phase 4).

Everything lives under backend/demo_data/ (git-ignored), completely separate from the real
database (backend/db.sqlite3) and the real media folders:

    DJANGO_SETTINGS_MODULE=config.settings.demo python manage.py migrate
    DJANGO_SETTINGS_MODULE=config.settings.demo python manage.py seed_demo
    DJANGO_SETTINGS_MODULE=config.settings.demo python manage.py runserver
"""
import os
from pathlib import Path

from .dev import *  # noqa: F401,F403
from .dev import BASE_DIR, SQLITE_OPTIONS

DEMO_DIR = BASE_DIR / "demo_data"

IS_DEMO_DATABASE = True
# DEMO_DB_PATH lets browser tests run on a throwaway COPY of the demo database (the seed guard
# still refuses the real database whatever this points to).
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3",
                         "NAME": os.environ.get("DEMO_DB_PATH") or DEMO_DIR / "demo.sqlite3",
                         "OPTIONS": SQLITE_OPTIONS}}
# DEMO_MEDIA_DIR does the same for files: a throwaway copy keeps its uploads out of demo_data/.
_MEDIA_DIR = Path(os.environ["DEMO_MEDIA_DIR"]) if os.environ.get("DEMO_MEDIA_DIR") else DEMO_DIR
MEDIA_ROOT = _MEDIA_DIR / "media" / "public"
PRIVATE_MEDIA_ROOT = _MEDIA_DIR / "private_media"
BACKUP_DIR = _MEDIA_DIR / "backups"  # a throwaway copy (DEMO_MEDIA_DIR) keeps its backups too
