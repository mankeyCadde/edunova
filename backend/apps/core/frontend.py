"""
Safe serving of the existing HTML/CSS/JS frontend (BACKEND_PROGRESS.md §2.5).

The frontend lives in the repository root, which also contains backend/, .git/,
docs and other files that must never be public. So this module does NOT serve a
directory. It serves only paths that match an explicit allowlist, and then
double-checks the resolved real path on disk:

  * <page>.html                          (root pages)
  * student|instructor|admin/<page>.html (dashboard pages, role-guarded since Phase 2)
  * css/<name>.css
  * js/<name>.js and js/pages/<name>.js

Segments must start with [a-z0-9] (so no "..", no dot-files), only lower-case
letters, digits, "-" and "_" are allowed, and the real path (after resolving
symlinks) must stay inside the frontend root and outside backend/.
"""
import re
from pathlib import Path
from urllib.parse import quote

from django.conf import settings

_NAME = r"[a-z0-9][a-z0-9_-]*"

ALLOWED_PATTERNS = (
    re.compile(rf"{_NAME}\.html"),
    re.compile(rf"(?:student|instructor|admin)/{_NAME}\.html"),
    re.compile(rf"css/{_NAME}\.css"),
    re.compile(rf"js/{_NAME}\.js"),
    re.compile(rf"js/pages/{_NAME}\.js"),
)

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
}

ROLE_DIRECTORIES = ("student", "instructor", "admin")
# Where each LMS role lands after login (and when it opens another role's pages).
ROLE_DASHBOARDS = {role: f"/{role}/dashboard.html" for role in ROLE_DIRECTORIES}
LOGIN_PAGE = "/login.html"
# Pages a logged-in user must never be sent to after login.
AUTH_PAGES = frozenset({"login.html", "register.html", "forgot-password.html", "reset-password.html", "404.html",
                        "verify-email.html"})
NOT_FOUND_PAGE = "404.html"


def frontend_root() -> Path:
    return Path(settings.FRONTEND_DIR).resolve()


def is_allowed_path(path: str) -> bool:
    """Pure string check against the allowlist (no filesystem access)."""
    if not isinstance(path, str) or not path or len(path) > 200:
        return False
    if "\\" in path or "\x00" in path:
        return False
    return any(pattern.fullmatch(path) for pattern in ALLOWED_PATTERNS)


def resolve_frontend_file(path: str) -> Path | None:
    """Return the real file for an allowlisted frontend path, or None if it must not be served."""
    if not is_allowed_path(path):
        return None
    root = frontend_root()
    try:
        real = (root / path).resolve(strict=True)
    except (FileNotFoundError, NotADirectoryError, RuntimeError, OSError):
        return None
    backend_dir = (Path(settings.BASE_DIR)).resolve()
    if not real.is_relative_to(root) or real.is_relative_to(backend_dir):
        return None  # e.g. a symlink pointing outside the frontend, or into backend/
    if not real.is_file():
        return None
    return real


def content_type_for(file: Path) -> str:
    return CONTENT_TYPES[file.suffix]


def role_directory_of(path: str) -> str | None:
    """'student/dashboard.html' -> 'student'; 'index.html' -> None."""
    top, sep, _ = path.partition("/")
    return top if sep and top in ROLE_DIRECTORIES else None


def guard_redirect(request, path: str) -> str | None:
    """Server-side page guard (Phase 2). Returns a redirect URL, or None to serve the page.

    * anonymous user        -> /login.html?next=<this page>
    * logged in, wrong role -> that user's own dashboard
    """
    role_dir = role_directory_of(path)
    if role_dir is None:
        return None
    user = request.user
    if not user.is_authenticated:
        return f"{LOGIN_PAGE}?next={quote(request.get_full_path(), safe='/')}"
    if getattr(user, "role", None) != role_dir:
        return ROLE_DASHBOARDS.get(getattr(user, "role", None), LOGIN_PAGE)
    return None


# --- Server-generated variants of existing pages (the files on disk are never changed) -----------------

def with_base_href(html: bytes) -> bytes:
    """404.html uses relative asset paths (css/style.css). Served for a missing page inside a
    folder (/student/nope.html) the browser would look in /student/css/ and the page would be
    unstyled. <base href="/"> makes every relative URL resolve from the site root."""
    return html.replace(b"<head>", b'<head>\n  <base href="/">', 1)


# Text swaps that turn the 404 page into the maintenance page (same layout, classes, colours).
MAINTENANCE_SWAPS = (
    (b"<title>Page not found", b"<title>Down for maintenance"),
    (b'<div class="error-code mb-2">404</div>', b'<div class="error-code mb-2">503</div>'),
    (b"This page has gone on a study break", b"We&rsquo;re improving EduNova"),
    (b"The page you're looking for doesn't exist or has been moved. Let's get you back on track.",
     b"The platform is down for scheduled maintenance. Please check back soon. Your progress is safe."),
    (b'<a href="index.html" class="btn btn-primary"><i class="bi bi-house me-1"></i>Go to homepage</a>',
     b'<a href="login.html" class="btn btn-primary"><i class="bi bi-shield-lock me-1"></i>Administrator login</a>'),
    (b'\n        <a href="courses.html" class="btn btn-light">Browse courses</a>', b""),
)
MAINTENANCE_FALLBACK = (b"<!DOCTYPE html><meta charset='utf-8'><title>Down for maintenance</title>"
                        b"<p>EduNova is down for scheduled maintenance. Please try again soon.</p>")


def maintenance_page() -> bytes:
    page = resolve_frontend_file(NOT_FOUND_PAGE)
    if page is None:
        return MAINTENANCE_FALLBACK
    html = page.read_bytes()
    for old, new in MAINTENANCE_SWAPS:
        if old not in html:  # 404.html was edited: never show "page not found" texts during maintenance
            return MAINTENANCE_FALLBACK
        html = html.replace(old, new, 1)
    return with_base_href(html)
