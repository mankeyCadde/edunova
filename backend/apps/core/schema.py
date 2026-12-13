"""OpenAPI (drf-spectacular) extensions. Imported in CoreConfig.ready() so they register."""
from drf_spectacular.authentication import SessionScheme


class SessionAuthentication401Scheme(SessionScheme):
    """Document SessionAuthentication401 exactly like DRF's SessionAuthentication (cookie auth)."""

    target_class = "apps.core.authentication.SessionAuthentication401"
