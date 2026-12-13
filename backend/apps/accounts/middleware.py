from datetime import timedelta

from django.contrib.auth import SESSION_KEY, logout
from django.utils import timezone

from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.services import get_platform_settings

from .models import User
from .services import SESSION_LAST_ACTIVITY, SESSION_REMEMBER

LAST_SEEN_RESOLUTION = timedelta(minutes=5)


class ActiveAccountMiddleware:
    """Runs after AuthenticationMiddleware.

    * A session that still carries a user id but no longer resolves to an authenticated user
      (account suspended/pending, session_version bumped, password changed) is flushed, so
      the stale session cookie is gone for good.
    * Records `last_seen_at` for active users (at most every 5 minutes; used by dashboards).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        session = getattr(request, "session", None)
        user = getattr(request, "user", None)
        if session is not None and user is not None:
            if user.is_authenticated:
                now = timezone.now()
                if user.last_seen_at is None or now - user.last_seen_at > LAST_SEEN_RESOLUTION:
                    User.objects.filter(pk=user.pk).update(last_seen_at=now)
                    user.last_seen_at = now
            elif session.session_key and SESSION_KEY in session:
                session.flush()
        return self.get_response(request)


class SessionIdleTimeoutMiddleware:
    """Inactivity timeout from PlatformSettings.session_timeout_minutes (Phase 3).

    Applies to sessions started WITHOUT "Remember me" (those end when the browser closes anyway);
    "Remember me for 30 days" sessions keep their 30-day cookie, as login.html promises.
    The activity timestamp is written at most once a minute to avoid a DB write per request.
    """

    WRITE_EVERY_SECONDS = 60

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        session = getattr(request, "session", None)
        if user is not None and session is not None and user.is_authenticated and not session.get(SESSION_REMEMBER, False):
            now = int(timezone.now().timestamp())
            last = session.get(SESSION_LAST_ACTIVITY, now)
            timeout = get_platform_settings().session_timeout_minutes * 60
            if now - last > timeout:
                audit(AuditLog.Action.SESSION_EXPIRED, request=request, actor=user, target=user,
                      metadata={"idle_minutes": (now - last) // 60, "timeout_minutes": timeout // 60})
                logout(request)
            elif now - last >= self.WRITE_EVERY_SECONDS or SESSION_LAST_ACTIVITY not in session:
                session[SESSION_LAST_ACTIVITY] = now
        return self.get_response(request)
