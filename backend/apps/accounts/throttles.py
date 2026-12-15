"""Rate limits for the auth endpoints (rates: REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]).

IP-based throttles limit one client; email-based throttles limit attempts against one
account. Email throttles key on a hash of the *normalised* email, and they apply equally to
emails that do not exist, so a 429 never reveals whether an account exists.
"""
import hashlib

from rest_framework.throttling import SimpleRateThrottle

from .managers import UserManager


class IPThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class EmailThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        email = UserManager.normalize_email(str(request.data.get("email", "")))
        if not email:
            return None  # validation will reject the request anyway
        ident = hashlib.sha256(email.encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident}


class LoginIPThrottle(IPThrottle):
    scope = "login"


class LoginEmailThrottle(EmailThrottle):
    scope = "login_email"


class RegisterIPThrottle(IPThrottle):
    scope = "register"


class PasswordResetIPThrottle(IPThrottle):
    scope = "password_reset"


class ForgotEmailBurstThrottle(EmailThrottle):
    scope = "forgot_email_burst"


class ForgotEmailSustainedThrottle(EmailThrottle):
    scope = "forgot_email_sustained"


class EmailConfirmIPThrottle(IPThrottle):
    scope = "email_confirm"


class VerificationResendIPThrottle(IPThrottle):
    scope = "verify_resend"


class VerificationResendEmailThrottle(EmailThrottle):
    scope = "verify_resend_email"
