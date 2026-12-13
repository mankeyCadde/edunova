"""Security headers for every response (Phase 15).

Content-Security-Policy, tuned to what the existing frontend really loads (checked by
apps/core/tests/test_security_headers.py against every page):

* scripts: our own files, the one Bootstrap bundle on jsDelivr (exact file), the one inline
  theme script every page has (by hash) and the inline ``window.print()`` buttons (by hash,
  'unsafe-hashes' allows only those exact handlers);
* styles: our own CSS, Bootstrap and Bootstrap Icons on jsDelivr (exact versions), Google Fonts.
  'unsafe-inline' is needed for styles only: the original markup and the API-driven widgets use
  style="" attributes (colours, progress widths). Scripts never get 'unsafe-inline';
* fonts: Bootstrap Icons (jsDelivr) and Google Fonts; images: own origin, data: (Bootstrap's
  built-in SVG icons) and blob: (the course builder's local thumbnail preview);
* frames: only the two video players the API can produce (courses/video.py EMBED_ORIGINS);
* API calls: own origin only; nothing may frame the site.

API responses get the strictest policy (JSON is never a document). Uploaded public media is
sandboxed. Views that already set their own policy (private downloads) keep it.
"""
from django.conf import settings

JSDELIVR_BOOTSTRAP = "https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/"
JSDELIVR_ICONS = "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/"
VIDEO_FRAMES = ("https://www.youtube-nocookie.com", "https://player.vimeo.com")

# Inline code that exists in the original pages, allowed by hash only.
INLINE_SCRIPT_HASHES = (
    # <script>document.documentElement.setAttribute('data-bs-theme', localStorage.getItem('el-theme') || 'light');</script>
    "'sha256-tTUySzRwpJZ1i9TVnYnKhb/+2WNxAx1goh3C4KQ7AvE='",
)
INLINE_HANDLER_HASHES = (
    "'sha256-MguIPR6qNR8D3B+eAlK+bIRTZe8t3wkOY4B/56Me9FU='",  # onclick="window.print()"
)


def page_policy(upgrade_insecure=False) -> str:
    directives = [
        "default-src 'self'",
        "script-src 'self' " + JSDELIVR_BOOTSTRAP + "dist/js/bootstrap.bundle.min.js "
        + " ".join(INLINE_SCRIPT_HASHES) + " 'unsafe-hashes' " + " ".join(INLINE_HANDLER_HASHES),
        f"style-src 'self' 'unsafe-inline' {JSDELIVR_BOOTSTRAP} {JSDELIVR_ICONS} https://fonts.googleapis.com",
        f"font-src 'self' {JSDELIVR_ICONS} https://fonts.gstatic.com",
        "img-src 'self' data: blob:",
        "media-src 'self'",
        "connect-src 'self'",
        "frame-src " + " ".join(VIDEO_FRAMES),
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
    if upgrade_insecure:
        directives.append("upgrade-insecure-requests")
    return "; ".join(directives)


API_POLICY = "default-src 'none'; frame-ancestors 'none'"
MEDIA_POLICY = "default-src 'none'; img-src 'self'; sandbox"
# Django admin (staff only): its own scripts and styles; inline styles for its widgets.
ADMIN_POLICY = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
# Development-only pages that load their own CDN code (Swagger UI); disabled in production (API_DOCS_ENABLED).
UNPOLICED_PREFIXES = ("/api/docs/", "/api/schema/")


def policy_for(path: str) -> str | None:
    if path.startswith(UNPOLICED_PREFIXES):
        return None
    if path.startswith("/api/"):
        return API_POLICY
    if path.startswith("/media/"):
        return MEDIA_POLICY
    if path.startswith("/django-admin/"):
        return ADMIN_POLICY
    return page_policy(upgrade_insecure=getattr(settings, "SECURE_SSL_REDIRECT", False))


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        if not getattr(settings, "CSP_ENABLED", True):
            return response
        if settings.DEBUG and response.status_code >= 500:
            return response  # Django's technical error page needs its inline script (development only)
        header = "Content-Security-Policy-Report-Only" if getattr(settings, "CSP_REPORT_ONLY", False) else "Content-Security-Policy"
        if "Content-Security-Policy" in response or "Content-Security-Policy-Report-Only" in response:
            return response  # e.g. private downloads: "default-src 'none'; sandbox"
        policy = policy_for(request.path)
        if policy:
            response[header] = policy
        return response
