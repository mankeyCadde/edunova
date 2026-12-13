from django.conf import settings
from django.http import FileResponse, HttpResponse, HttpResponseRedirect, JsonResponse
from django.views.static import serve as static_serve
from django.views.decorators.http import require_safe
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import frontend

# --- Frontend pages -----------------------------------------------------------------


def frontend_not_found(request):
    """The existing 404.html page, with a real 404 status (works with DEBUG on or off)."""
    page = frontend.resolve_frontend_file(frontend.NOT_FOUND_PAGE)
    if page is None:
        return HttpResponse("Not found", status=404, content_type="text/plain; charset=utf-8")
    return HttpResponse(frontend.with_base_href(page.read_bytes()), status=404, content_type=frontend.CONTENT_TYPES[".html"])


@require_safe
def frontend_page(request, path="index.html"):
    """Serve one allowlisted frontend file (see apps/core/frontend.py)."""
    if path.rstrip("/") in frontend.ROLE_DIRECTORIES:
        return HttpResponseRedirect(f"/{path.rstrip('/')}/dashboard.html")

    file = frontend.resolve_frontend_file(path)
    if file is None:
        return frontend_not_found(request)

    redirect_to = frontend.guard_redirect(request, path)
    if redirect_to:
        return HttpResponseRedirect(redirect_to)

    response = FileResponse(file.open("rb"), content_type=frontend.content_type_for(file))
    # Pages must always be revalidated; role pages must never sit in a shared cache.
    response["Cache-Control"] = "private, no-cache" if frontend.role_directory_of(path) else "no-cache"
    return response


# --- API ------------------------------------------------------------------------------


def api_not_found(request, *args, **kwargs):
    return JsonResponse({"detail": "Not found.", "errors": {}}, status=404)


class HealthView(APIView):
    """Liveness check. Public, no session, no database access."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(
        summary="Health check",
        responses=inline_serializer("Health", {"status": serializers.CharField()}),
    )
    def get(self, request):
        return Response({"status": "ok"})


def csrf_failure(request, reason=""):
    """CSRF_FAILURE_VIEW: JSON for the API (the frontend shows it as a toast), plain text otherwise."""
    message = "Your session security token is missing or expired. Please reload the page and try again."
    if request.path.startswith("/api/"):
        return JsonResponse({"detail": message, "errors": {}}, status=403)
    return HttpResponse(message, status=403, content_type="text/plain; charset=utf-8")


# --- Error handlers (used when DEBUG=False) ---------------------------------------------------


def handler404(request, exception=None):
    if request.path.startswith("/api/"):
        return api_not_found(request)
    return frontend_not_found(request)


def handler500(request):
    if request.path.startswith("/api/"):
        return JsonResponse({"detail": "Internal server error.", "errors": {}}, status=500)
    return HttpResponse("Internal server error", status=500, content_type="text/plain; charset=utf-8")


# --- Public media (Phase 6) -------------------------------------------------------------------------------------


@require_safe
def public_media(request, path):
    """Validated public uploads (course thumbnails) from MEDIA_ROOT only; never PRIVATE_MEDIA_ROOT.
    django.views.static.serve refuses path traversal. Production: the web server does this (Phase 15)."""
    if not getattr(settings, "SERVE_PUBLIC_MEDIA", False):
        return frontend_not_found(request)
    response = static_serve(request, path, document_root=settings.MEDIA_ROOT)
    response["Cache-Control"] = "public, max-age=86400"
    response["Content-Disposition"] = "inline"
    return response
