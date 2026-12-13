from rest_framework.authentication import SessionAuthentication


class SessionAuthentication401(SessionAuthentication):
    """Stock SessionAuthentication answers 403 for "not logged in" because it has no
    WWW-Authenticate header. Returning a header value makes DRF answer 401 instead, so the
    frontend can tell "not logged in" (401 -> go to login) from "not allowed" (403 -> toast).
    CSRF enforcement for logged-in users is unchanged."""

    def authenticate_header(self, request):
        return 'Session realm="api"'
