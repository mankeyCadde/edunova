"""Copy the frontend files the site may serve, and nothing else, into one folder for the web server
(Phase 15, BACKEND_PROGRESS.md §2.5).

    python manage.py collect_frontend [--output DIR]

Only paths accepted by the same allowlist Django serves from (apps.core.frontend) are copied:
root pages, dashboard pages, css/*.css, js/*.js, js/pages/*.js. Backend code, .env, databases,
backups, .git and docs are never copied, so a web server pointed at the build folder can't reach
them even if misconfigured. The folder is rebuilt from scratch on every run; a folder that was not
made by this command is never emptied.
"""
import shutil
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core import frontend

MARKER = ".edunova-frontend-build"


def allowlisted_files():
    """(relative path, real file) for every file the frontend view would serve."""
    root = frontend.frontend_root()
    backend = Path(settings.BASE_DIR).resolve()
    found = []
    for file in sorted(root.rglob("*")):
        if not file.is_file() or file.resolve().is_relative_to(backend):
            continue
        rel = file.relative_to(root).as_posix()
        real = frontend.resolve_frontend_file(rel)
        if real is not None:
            found.append((rel, real))
    return found


class Command(BaseCommand):
    help = "Copy only the allowlisted frontend files (pages, CSS, JS) into the web server's build folder."

    def add_arguments(self, parser):
        parser.add_argument("--output", help=f"Build folder (default: {settings.FRONTEND_BUILD_DIR})")

    def handle(self, *args, output=None, **options):
        out = Path(output or settings.FRONTEND_BUILD_DIR).resolve()
        root = frontend.frontend_root()
        if out == root or root.is_relative_to(out):
            raise CommandError("The build folder can't be the frontend folder or one of its parents.")
        if out.exists():
            if not out.is_dir():
                raise CommandError(f"{out} is not a folder.")
            if any(out.iterdir()) and not (out / MARKER).exists():
                raise CommandError(f"{out} is not empty and was not made by collect_frontend; refusing to empty it.")
            shutil.rmtree(out)
        out.mkdir(parents=True)
        files = allowlisted_files()
        for rel, real in files:
            target = out / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(real, target)
            target.chmod(0o644)
        (out / MARKER).write_text("Built by manage.py collect_frontend. Contents are replaced on every run.\n")
        counts = {}
        for rel, _ in files:
            ext = rel.rsplit(".", 1)[-1]
            counts[ext] = counts.get(ext, 0) + 1
        summary = ", ".join(f"{n} {ext}" for ext, n in sorted(counts.items()))
        self.stdout.write(self.style.SUCCESS(f"Copied {len(files)} files ({summary}) to {out}"))
