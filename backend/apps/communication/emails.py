"""Outgoing communication emails (announcements, deadline reminders, instructor application decisions).

* Connection settings come from Django's EMAIL_* settings, read from backend/.env (the SMTP password is
  never stored in the database and never logged).
* Each email has exactly one recipient (no address ever sees another's).
* Sending never breaks the caller: a failure is logged with the error *type* and the number of emails only
  (no server reply, no addresses, no credentials).
* Inside a request, mail goes out on a background thread after the transaction commits; management
  commands send synchronously so the process does not exit before the mail is handed over.
"""
import logging
import threading

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db import transaction

from apps.core.services import get_platform_settings

logger = logging.getLogger(__name__)


def page_url(area: str, link: str) -> str:
    """Absolute link for an email, or "" when DJANGO_SITE_URL is not configured."""
    base = (getattr(settings, "SITE_URL", "") or "").rstrip("/")
    return f"{base}/{area}/{link}" if base and link else ""


def footer() -> str:
    site = get_platform_settings().site_name or "EduNova"
    return (f"\n\n— {site}\nYou receive this email because of your notification settings. "
            "You can change them on your profile page.")


def _send(batch):
    try:
        connection = get_connection(fail_silently=False)
        connection.send_messages([EmailMessage(subject, body, None, [to], connection=connection)
                                  for subject, body, to in batch])
    except Exception as exc:  # noqa: BLE001  (delivery problems must never break the platform)
        logger.error("Email delivery failed: %s (%d email(s)). Details are withheld from the log.",
                     type(exc).__name__, len(batch))


def send(batch, *, background=True):
    """batch: list of (subject, body, to_address). Sent after the current transaction commits."""
    batch = [(s[:200], b, to) for s, b, to in batch if to]
    if not batch:
        return

    def go():
        if background and getattr(settings, "EMAIL_ASYNC", False):
            threading.Thread(target=_send, args=(batch,), daemon=True).start()
        else:
            _send(batch)

    transaction.on_commit(go)
