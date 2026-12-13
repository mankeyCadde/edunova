"""Maintenance mode (Phase 3).

While PlatformSettings.maintenance_mode is on, only active LMS administrators (role "admin")
can use the platform. Everyone else:

* API  -> 503 JSON {"detail": ..., "errors": {}} with Retry-After;
* page -> 503 maintenance page (the existing 404.html design with maintenance texts);
* a signed-in non-admin is logged out (as the admin settings page promises).

Still reachable so an administrator can sign in and switch it off: login.html, the CSS/JS
assets, auth session/csrf/login/logout, the health check and Django admin (staff only).
"""
from django.contrib.auth import logout
from django.http import HttpResponse, JsonResponse

from . import frontend
from .permissions import is_platform_admin
from .services import get_platform_settings

MAINTENANCE_MESSAGE = "EduNova is down for scheduled maintenance. Please try again soon."
ALLOWED_PREFIXES = (
    "/api/v1/health/", "/api/v1/auth/session/", "/api/v1/auth/csrf/", "/api/v1/auth/login/",
    "/api/v1/auth/logout/", "/django-admin/", "/static/", "/css/", "/js/",
)
ALLOWED_PAGES = ("/login.html",)


class MaintenanceModeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if (
            not get_platform_settings().maintenance_mode
            or path.startswith(ALLOWED_PREFIXES)
            or path in ALLOWED_PAGES
            or is_platform_admin(getattr(request, "user", None))
        ):
            return self.get_response(request)

        if getattr(request, "user", None) is not None and request.user.is_authenticated:
            logout(request)
        if path.startswith("/api/"):
            response = JsonResponse({"detail": MAINTENANCE_MESSAGE, "errors": {}}, status=503)
        else:
            response = HttpResponse(frontend.maintenance_page(), status=503, content_type=frontend.CONTENT_TYPES[".html"])
        response["Retry-After"] = "3600"
        response["Cache-Control"] = "no-store"
        return response
