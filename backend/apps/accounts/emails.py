"""Outgoing account emails.

Emails are sent on a background thread when settings.EMAIL_ASYNC is True (dev/prod), so the
forgot-password response takes the same time whether or not the account exists. Tests use
EMAIL_ASYNC=False so mail.outbox can be inspected.
"""
import logging
import threading

from django.conf import settings
from django.core.mail import send_mail

from .models import PasswordResetCode

logger = logging.getLogger(__name__)


def _dispatch(send):
    def run():
        try:
            send()
        except Exception:  # never crash the request because of email delivery
            logger.exception("Sending account email failed")

    if getattr(settings, "EMAIL_ASYNC", True):
        threading.Thread(target=run, daemon=True).start()
    else:
        run()


def send_password_reset_code(user, code: str, reset_url: str):
    subject = "Your EduNova password reset code"
    body = (
        f"Hello {user.first_name or 'there'},\n\n"
        f"Your password reset code is: {code}\n\n"
        f"It expires in {PasswordResetCode.LIFETIME_MINUTES} minutes and can be used once.\n"
        f"Enter it here: {reset_url}\n\n"
        "If you did not ask to reset your password, you can ignore this email. "
        "Your password has not been changed.\n\n— EduNova"
    )
    _dispatch(lambda: send_mail(subject, body, None, [user.email]))


def send_invitation(user, set_password_url: str):
    """Invitation for an account an administrator created (Phase 11). It carries no password or code:
    the person asks for a reset code on the "Forgot password" page and chooses their own password."""
    subject = "You have been invited to EduNova"
    body = (
        f"Hello {user.first_name or 'there'},\n\n"
        f"An administrator created an EduNova account for you ({user.email}).\n\n"
        "To choose your password, open the page below, enter this email address and follow the steps:\n"
        f"{set_password_url}\n\n"
        "If you were not expecting this email, you can ignore it.\n\n— EduNova"
    )
    _dispatch(lambda: send_mail(subject, body, None, [user.email]))


def send_email_confirmation(user, address: str, url: str, hours: int, change: bool):
    """Phase 14: confirm the account's email (after sign-up) or a new address (email change)."""
    if change:
        subject = "Confirm your new EduNova email address"
        intro = (f"You asked to change the email address of your EduNova account to {address}.\n\n"
                 "Open this link to confirm the change (until then, keep signing in with your current address):\n")
    else:
        subject = "Confirm your EduNova email address"
        intro = "Please confirm that this is your email address by opening this link:\n"
    body = (
        f"Hello {user.first_name or 'there'},\n\n{intro}{url}\n\n"
        f"The link expires in {hours} hours. If you did not ask for this, you can ignore this email.\n\n— EduNova"
    )
    _dispatch(lambda: send_mail(subject, body, None, [address]))


def send_email_change_notice(user, old_address: str, new_address: str, done: bool):
    """Security notice to the OLD address when a change is requested and when it is completed."""
    if done:
        subject = "Your EduNova email address was changed"
        what = f"The email address of your EduNova account was changed to {new_address}."
    else:
        subject = "Email change requested on your EduNova account"
        what = (f"Someone signed in to your EduNova account asked to change its email address to {new_address}. "
                "Nothing changes until the new address is confirmed.")
    body = (
        f"Hello {user.first_name or 'there'},\n\n{what}\n\n"
        "If this was not you, reset your password now and contact support.\n\n— EduNova"
    )
    _dispatch(lambda: send_mail(subject, body, None, [old_address]))
