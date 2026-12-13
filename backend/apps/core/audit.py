"""Writing audit records safely (Phase 3).

    audit(AuditLog.Action.PASSWORD_CHANGED, request=request, actor=user, target=user)

Rules:
* Who: the actor is snapshotted (id, email, role). Pass actor=None for anonymous events.
* What/when: an action from AuditLog.Action; created_at is set by the database row.
* Target: any model instance (type, id, short text) or explicit strings.
* Where from: client IP and a truncated User-Agent from the request.
* Never secrets: metadata keys that look sensitive are replaced by "[REDACTED]" at any depth,
  and sizes are capped. Callers must still never pass passwords, codes or tokens as values
  under innocent-looking keys; request bodies, cookies and headers are never recorded.
* Never breaks the request: a failure to write is logged and swallowed.
"""
import ipaddress
import json
import logging
import re

from django.db import transaction

from .models import AuditLog

logger = logging.getLogger("apps.core.audit")

REDACTED = "[REDACTED]"
# Key *tokens* that mark a value as sensitive ("reset_code" -> {"reset", "code"}).
SENSITIVE_TOKENS = frozenset({
    "password", "passwd", "pwd", "pass", "secret", "token", "csrf", "csrftoken", "sessionid", "cookie",
    "cookies", "otp", "code", "pin", "key", "apikey", "authorization", "auth", "hash", "signature", "salt",
    "credential", "credentials", "private",
})
MAX_DEPTH = 4
MAX_ITEMS = 50
MAX_STRING = 500
MAX_METADATA_BYTES = 8000


def _key_tokens(key) -> set[str]:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(key))  # camelCase -> camel_Case
    return {t for t in re.split(r"[^a-zA-Z0-9]+", text.lower()) if t}


def is_sensitive_key(key) -> bool:
    return bool(_key_tokens(key) & SENSITIVE_TOKENS)


def sanitize(value, depth=0):
    """Return a JSON-safe copy of value with sensitive keys redacted and sizes capped."""
    if depth > MAX_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        out = {}
        for i, (k, v) in enumerate(value.items()):
            if i >= MAX_ITEMS:
                out["_truncated"] = True
                break
            out[str(k)[:64]] = REDACTED if is_sensitive_key(k) else sanitize(v, depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        return [sanitize(v, depth + 1) for v in list(value)[:MAX_ITEMS]]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:MAX_STRING]


def client_ip(request):
    """The client address, by the same rule as the rate limits (REST_FRAMEWORK["NUM_PROXIES"], U118):
    the connection address unless N trusted proxies are configured, then the N-th address from the
    right of X-Forwarded-For (the part the client can't forge)."""
    if request is None:
        return None
    from rest_framework.throttling import BaseThrottle

    for candidate in ((BaseThrottle().get_ident(request) or "").strip(), request.META.get("REMOTE_ADDR") or ""):
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue  # a malformed forwarded value never reaches the audit log
    return None


def audit(action, *, request=None, actor=None, target=None, target_type="", target_id="", target_repr="",
          outcome=AuditLog.Outcome.SUCCESS, metadata=None):
    """Append one audit record. Returns the AuditLog row, or None if writing failed."""
    try:
        if action not in AuditLog.Action.values:
            raise ValueError(f"Unknown audit action: {action}")
        if actor is None and request is not None:
            user = getattr(request, "user", None)
            actor = user if getattr(user, "is_authenticated", False) else None
        if target is not None:
            target_type = target_type or target._meta.label_lower
            target_id = target_id or str(target.pk)
            target_repr = target_repr or str(target)
        clean = sanitize(metadata or {})
        if len(json.dumps(clean, default=str)) > MAX_METADATA_BYTES:
            clean = {"_truncated": True}
        record = AuditLog(
            action=action,
            outcome=outcome,
            actor_id=getattr(actor, "pk", None),
            actor_email=(getattr(actor, "email", "") or "")[:254],
            actor_role=(getattr(actor, "role", "") or "")[:20],
            target_type=str(target_type)[:50],
            target_id=str(target_id)[:64],
            target_repr=str(target_repr)[:200],
            ip_address=client_ip(request),
            user_agent=(request.META.get("HTTP_USER_AGENT", "") if request is not None else "")[:255],
            metadata=clean,
        )
        with transaction.atomic():  # a failed insert must not poison the caller's transaction
            record.save(force_insert=True)
        return record
    except Exception:
        logger.exception("Could not write audit record for %s", action)
        return None
