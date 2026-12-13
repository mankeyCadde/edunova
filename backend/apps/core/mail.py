"""Outgoing mail (Phase 14).

The Email tab of the settings page (SMTP host, port, username, "From" name) now drives delivery:
`SMTPBackend` takes those values from PlatformSettings when an SMTP host is set there, and falls back
to the DJANGO_EMAIL_* variables otherwise. The SMTP **password** and TLS flag always come from
backend/.env: a secret is never stored in the database or sent to the browser.

In development the console backend is used (emails are written to the server log); `delivery_mode()`
says which one is active so the UI can be honest about where a test email went.
"""
import smtplib
from email.utils import formataddr, parseaddr

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.core.mail.backends import smtp

from .services import get_platform_settings

SMTP_BACKENDS = {"django.core.mail.backends.smtp.EmailBackend", "apps.core.mail.SMTPBackend"}


class SMTPBackend(smtp.EmailBackend):
    def __init__(self, host=None, port=None, username=None, password=None, **kwargs):
        ps = get_platform_settings()
        if ps.smtp_host:
            host = host or ps.smtp_host
            port = port or ps.smtp_port
            if username is None:
                username = ps.smtp_username or settings.EMAIL_HOST_USER
        super().__init__(host=host, port=port, username=username, password=password, **kwargs)

    def send_messages(self, email_messages):
        name = get_platform_settings().smtp_from_name
        default_address = parseaddr(settings.DEFAULT_FROM_EMAIL)[1]
        for message in email_messages or []:
            address = parseaddr(message.from_email)[1]
            if name and address == default_address:  # only the platform's own sender gets the configured name
                message.from_email = formataddr((name, address))
        return super().send_messages(email_messages)


def delivery_mode() -> str:
    return "smtp" if settings.EMAIL_BACKEND in SMTP_BACKENDS else "development"


class DeliveryFailed(Exception):
    pass


def send_test_email(user) -> str:
    """Send one test message to `user` synchronously (so a failure can be reported). Returns the delivery mode."""
    ps = get_platform_settings()
    body = (
        f"Hello {user.first_name or 'there'},\n\n"
        f"This is a test email from {ps.site_name}. If you can read it, outgoing email works.\n\n"
        f"Sent from the Platform Settings page by {user.email}.\n\n— {ps.site_name}"
    )
    message = EmailMessage(f"{ps.site_name} test email", body, None, [user.email],
                           connection=get_connection(fail_silently=False, timeout=15))
    try:
        message.send()
    except (smtplib.SMTPException, OSError) as exc:
        # The class name is enough to act on (authentication, refused, unreachable); no server text or secrets.
        raise DeliveryFailed(type(exc).__name__) from exc
    return delivery_mode()
