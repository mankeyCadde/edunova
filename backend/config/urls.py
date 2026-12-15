"""
URL map (order matters):

  /api/v1/...        JSON API (each app adds its routes here as phases land)
  /api/schema/       OpenAPI schema   } only when settings.API_DOCS_ENABLED
  /api/docs/         Swagger UI       }
  /api/...           anything else -> JSON 404
  /django-admin/     Django admin (the frontend owns /admin/...)
  /                  frontend index.html
  /<path>            allowlisted frontend files, else the frontend 404.html page
"""
from functools import wraps

from django.conf import settings
from django.contrib import admin
from django.http import HttpResponseRedirect
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.accounts.services import DJANGO_ADMIN_PATH
from apps.core import frontend
from apps.core import views as core_views

admin.site.site_header = "EduNova administration"
admin.site.site_title = "EduNova admin"
admin.site.index_title = "Back office"


def django_admin_login(request, extra_context=None):
    """U130: /django-admin/login/ never checks a password itself. Django's own form had no rate limit, lockout or
    audit record, so it could be used to guess the strongest accounts' passwords without limit. Everyone signs in
    on the LMS sign-in page instead (lockout, throttles, audit log); staff administrators are sent back to the
    back office afterwards, everyone else to their own dashboard."""
    user = request.user
    if user.is_authenticated:
        if user.is_active and user.is_staff:
            return HttpResponseRedirect(DJANGO_ADMIN_PATH)
        return HttpResponseRedirect(frontend.ROLE_DASHBOARDS.get(getattr(user, "role", None), frontend.LOGIN_PAGE))
    return HttpResponseRedirect(f"{frontend.LOGIN_PAGE}?next={DJANGO_ADMIN_PATH}")


admin.site.login = django_admin_login  # instance attribute: AdminSite.get_urls() routes "login/" to it


def docs_enabled(view):
    """Checked on every request, so the switch also works with override_settings in tests."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not settings.API_DOCS_ENABLED:
            return core_views.api_not_found(request)
        return view(request, *args, **kwargs)

    return wrapper


api_v1 = [
    path("", include("apps.core.urls")),
    path("auth/", include("apps.accounts.urls")),
    path("admin/", include("apps.core.admin_urls")),
    path("admin/", include("apps.accounts.admin_urls")),
    path("admin/", include("apps.courses.admin_urls")),
    path("", include("apps.courses.urls")),
    path("manage/", include("apps.quizzes.manage_urls")),  # before the courses' catch-all action route
    path("manage/", include("apps.assignments.manage_urls")),
    path("manage/", include("apps.communication.manage_urls")),
    path("manage/", include("apps.courses.manage_urls")),
    path("", include("apps.learning.public_urls")),
    path("learn/", include("apps.learning.urls")),
    path("learn/", include("apps.quizzes.learn_urls")),
    path("learn/", include("apps.assignments.learn_urls")),
    path("learn/", include("apps.communication.learn_urls")),
    path("", include("apps.communication.urls")),
    path("instructor/", include("apps.gradebook.urls")),
    path("instructor/", include("apps.analytics.instructor_urls")),
    path("admin/", include("apps.analytics.admin_urls")),
    path("learn/", include("apps.analytics.learn_urls")),
]

urlpatterns = [
    path("api/v1/", include(api_v1)),
    path("api/schema/", docs_enabled(SpectacularAPIView.as_view()), name="schema"),
    path("api/docs/", docs_enabled(SpectacularSwaggerView.as_view(url_name="schema")), name="api-docs"),
    re_path(r"^api(?:/.*)?$", core_views.api_not_found),
    path("django-admin/", admin.site.urls),
    re_path(r"^media/(?P<path>.+)$", core_views.public_media),
    path("", core_views.frontend_page, name="frontend-index"),
    re_path(r"^(?P<path>.+)$", core_views.frontend_page, name="frontend"),
]

handler404 = "apps.core.views.handler404"
handler500 = "apps.core.views.handler500"
