"""
Authentication API (Phase 2) — mounted at /api/v1/auth/.

CSRF: DRF views are CSRF-exempt by default and SessionAuthentication enforces CSRF only for
users who are *already* logged in. Login, registration, logout and the password endpoints
are therefore wrapped in csrf_protect explicitly (prevents login CSRF). The frontend first
calls GET auth/session/ (or auth/csrf/), which sets the csrftoken cookie.
"""
from django.contrib.auth import logout as django_logout
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import frontend
from apps.core.audit import audit
from apps.core.models import AuditLog
from apps.core.services import get_platform_settings

from . import services, services_profile
from .models import UserPreferences
from .serializers import (
    DeleteAccountSerializer, EmailChangeSerializer, EmailConfirmSerializer, ForgotPasswordSerializer, LoginSerializer,
    PasswordChangeSerializer, PreferencesSerializer, ProfileUpdateSerializer, RegisterSerializer, ResetPasswordSerializer,
    UserSerializer, VerificationResendSerializer, validate_new_password,
)
from .throttles import (
    EmailConfirmIPThrottle, ForgotEmailBurstThrottle, ForgotEmailSustainedThrottle, LoginEmailThrottle, LoginIPThrottle,
    PasswordResetIPThrottle, RegisterIPThrottle, VerificationResendEmailThrottle, VerificationResendIPThrottle,
)

csrf_protected = method_decorator(csrf_protect, name="dispatch")
no_cache = method_decorator(never_cache, name="dispatch")

DetailSchema = inline_serializer("Detail", {"detail": serializers.CharField(), "redirect_to": serializers.CharField(required=False)})
SessionSchema = inline_serializer("Session", {"authenticated": serializers.BooleanField(), "user": UserSerializer(allow_null=True),
                                              "site": serializers.DictField()})


def site_info():
    """Branding every page applies after boot (Phase 14): name, logo, default language for new visitors."""
    ps = get_platform_settings()
    return {"name": ps.site_name, "logo_url": ps.logo.url if ps.logo else None, "default_language": ps.default_language,
            "support_email": ps.support_email}
LoginSchema = inline_serializer("LoginResult", {"user": UserSerializer(), "redirect_to": serializers.CharField(), "detail": serializers.CharField()})


def error_response(exc: services.AuthError):
    # "code" lets a page react to the kind of failure (e.g. link_expired, email_unverified); detail is for people.
    return Response({"detail": exc.message, "code": exc.code, "errors": {}}, status=exc.status)


@no_cache
@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    """Sets the csrftoken cookie."""

    permission_classes = [AllowAny]

    @extend_schema(responses=DetailSchema)
    def get(self, request):
        return Response({"detail": "CSRF cookie set."})


@no_cache
@method_decorator(ensure_csrf_cookie, name="dispatch")
class SessionView(APIView):
    """Who am I? Always 200 (also for visitors), and sets the CSRF cookie. Used by LMS.boot()."""

    permission_classes = [AllowAny]

    @extend_schema(responses=SessionSchema)
    def get(self, request):
        user = request.user if request.user.is_authenticated else None
        return Response({"authenticated": user is not None, "user": UserSerializer(user).data if user else None,
                         "site": site_info()})


@no_cache
@csrf_protected
class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []  # a login request never needs to be authenticated itself
    throttle_classes = [LoginIPThrottle, LoginEmailThrottle]

    @extend_schema(request=LoginSerializer, responses=LoginSchema)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            user = services.login_user(request, data["email"], data["password"], remember=data["remember"])
        except services.AuthError as exc:
            return error_response(exc)
        return Response({
            "detail": "Login successful.",
            "user": UserSerializer(user).data,
            "redirect_to": services.safe_redirect_path(request, user, data.get("next")),
        })


@no_cache
@csrf_protected
class LogoutView(APIView):
    permission_classes = [AllowAny]  # logging out twice is harmless

    @extend_schema(request=None, responses=DetailSchema)
    def post(self, request):
        if request.user.is_authenticated:
            audit(AuditLog.Action.LOGOUT, request=request, actor=request.user, target=request.user)
        django_logout(request)  # flushes the session (server side) and rotates the CSRF token
        return Response({"detail": "You have been logged out.", "redirect_to": frontend.LOGIN_PAGE})


@no_cache
@csrf_protected
class RegisterView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [RegisterIPThrottle]

    @extend_schema(request=RegisterSerializer, responses={201: LoginSchema})
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            user = services.register_user(
                email=data["email"], password=data["password"], first_name=data["first_name"],
                last_name=data["last_name"], role=data["role"], phone=data.get("phone", ""), request=request,
            )
        except services.AuthError as exc:
            return error_response(exc)

        # user is None: the address already has an account (U127). The answer below is then exactly the one a new
        # account with this role would get, so the form never reveals who is registered.
        verify = get_platform_settings().require_email_verification
        applying = data["role"] == "instructor" and (user.status == user.Status.PENDING if user else
                                                     get_platform_settings().instructor_approval_required)
        if user is not None and user.status == user.Status.ACTIVE and not services_profile.verification_required(user):
            services.start_session(request, user, remember=True)  # verification switched off: signed in straight away
            return Response({
                "detail": "Your account has been created.",
                "user": UserSerializer(user).data,
                "redirect_to": frontend.ROLE_DASHBOARDS[user.role],
            }, status=status.HTTP_201_CREATED)
        address = data["email"]
        confirm = f"We sent a confirmation link to {address}: open it to confirm your email address." if verify else ""
        if applying:  # confirming the email never approves an instructor: an administrator still decides
            detail = " ".join(filter(None, ["Your instructor application has been submitted.", confirm,
                                            "You can sign in once an administrator approves your application."]))
        else:
            detail = f"Your account has been created. {confirm} Then sign in."
        return Response({"detail": detail, "user": None, "redirect_to": frontend.LOGIN_PAGE,
                         "verification_sent": verify}, status=status.HTTP_201_CREATED)


@no_cache
class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(request=ProfileUpdateSerializer, responses=UserSerializer)
    def patch(self, request):
        serializer = ProfileUpdateSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        instructor = {f: data.pop(f) for f in services_profile.INSTRUCTOR_FIELDS if f in data}
        services_profile.update_profile(request.user, data, instructor, request=request)
        return Response(UserSerializer(request.user).data)


# --- Phase 14: photo, preferences, email confirmation/change, deleting one's account ---------------------------------

UPLOAD_SCHEMA = {"multipart/form-data": {"type": "object", "properties": {"file": {"type": "string", "format": "binary"}}}}


@no_cache
class AvatarView(APIView):
    """POST multipart {file}: square, re-encoded profile photo (JPEG/PNG/WebP, 5 MB, ≥ 64 px) / DELETE."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "profile_upload"

    def get_throttles(self):
        return super().get_throttles() if self.request.method == "POST" else []

    @extend_schema(operation_id="auth_me_avatar_upload", request=UPLOAD_SCHEMA, responses=UserSerializer)
    def post(self, request):
        upload = request.FILES.get("file")
        if upload is None:
            raise serializers.ValidationError({"file": ["Choose an image to upload."]})
        services_profile.set_avatar(request.user, upload, request=request)
        return Response(UserSerializer(request.user).data)

    @extend_schema(operation_id="auth_me_avatar_remove", responses=UserSerializer)
    def delete(self, request):
        services_profile.remove_avatar(request.user, request=request)
        return Response(UserSerializer(request.user).data)


@no_cache
class PreferencesView(APIView):
    permission_classes = [IsAuthenticated]

    def _prefs(self, request):
        return UserPreferences.objects.get_or_create(user=request.user)[0]

    @extend_schema(operation_id="auth_me_preferences", responses=PreferencesSerializer)
    def get(self, request):
        return Response(PreferencesSerializer(self._prefs(request)).data)

    @extend_schema(operation_id="auth_me_preferences_update", request=PreferencesSerializer, responses=PreferencesSerializer)
    def patch(self, request):
        serializer = PreferencesSerializer(self._prefs(request), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


@no_cache
@csrf_protected
class EmailChangeView(APIView):
    """POST {newEmail, currentPassword}: a confirmation link goes to the new address; nothing changes until it is opened."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "account_email"

    @extend_schema(operation_id="auth_email_change", request=EmailChangeSerializer, responses=DetailSchema)
    def post(self, request):
        serializer = EmailChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        address = services_profile.request_email_change(
            request.user, serializer.validated_data["new_email"], serializer.validated_data["current_password"], request=request)
        return Response({"detail": f"We sent a confirmation link to {address}. Your email changes when you open it; "
                                   "until then, keep signing in with your current address."})


@no_cache
@csrf_protected
class EmailResendView(APIView):
    """POST: send a new confirmation link for the account's current address."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "account_email"

    @extend_schema(operation_id="auth_email_resend", request=None, responses=DetailSchema)
    def post(self, request):
        if not services_profile.send_verification(request.user, request):
            return Response({"detail": "Your email address is already confirmed."})
        return Response({"detail": f"We sent a confirmation link to {request.user.email}."})


@no_cache
@csrf_protected
class EmailConfirmView(APIView):
    """POST {token} from the emailed link (verify-email.html). No sign-in needed: the signed token is the proof."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [EmailConfirmIPThrottle]

    @extend_schema(operation_id="auth_email_confirm", request=EmailConfirmSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request):
        serializer = EmailConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            outcome = services_profile.confirm_email(serializer.validated_data["token"], request=request)
        except services.AuthError as exc:
            return error_response(exc)
        detail = {"verified": "Your email address is confirmed. You can now sign in.",
                  "changed": f"Your email address is now {outcome['email']}. Use it to sign in from now on.",
                  "already_confirmed": "This link has already been used: your email address is confirmed. "
                                       "You can sign in."}[outcome["result"]]
        return Response({**outcome, "detail": detail})


@no_cache
@csrf_protected
class VerificationResendView(APIView):
    """POST {email}: a new confirmation link for an account that can't sign in yet (U127). No sign-in needed;
    the answer is the same whether or not the account exists, and both the IP and the address are rate-limited."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [VerificationResendIPThrottle, VerificationResendEmailThrottle]

    @extend_schema(operation_id="auth_email_verification_resend", request=VerificationResendSerializer,
                   responses=DetailSchema)
    def post(self, request):
        serializer = VerificationResendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services_profile.request_verification_resend(serializer.validated_data["email"], request=request)
        return Response({"detail": services_profile.RESEND_RESPONSE})


@no_cache
@csrf_protected
class DeleteAccountView(APIView):
    """POST {currentPassword}: §4.12 — deleted when there is no history, otherwise anonymised; signed out."""

    permission_classes = [IsAuthenticated]

    @extend_schema(operation_id="auth_me_delete", request=DeleteAccountSerializer, responses=DetailSchema)
    def post(self, request):
        serializer = DeleteAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = services_profile.delete_own_account(request.user, serializer.validated_data["current_password"], request)
        detail = ("Your account has been deleted." if result == "deleted" else
                  "Your account has been closed and your personal details removed. Course records keep an anonymous entry.")
        return Response({"detail": detail, "result": result, "redirect_to": "/index.html"})


@no_cache
@csrf_protected
class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=PasswordChangeSerializer, responses=DetailSchema)
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        services.change_password(request, request.user, serializer.validated_data["new_password"])
        return Response({"detail": "Your password has been changed. Other devices have been signed out."})


@no_cache
@csrf_protected
class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PasswordResetIPThrottle, ForgotEmailBurstThrottle, ForgotEmailSustainedThrottle]

    @extend_schema(request=ForgotPasswordSerializer, responses=DetailSchema)
    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.request_password_reset(request, serializer.validated_data["email"])
        # Identical response whether or not the account exists (no enumeration).
        return Response({"detail": services.FORGOT_RESPONSE})


@no_cache
@csrf_protected
class ResetPasswordView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [PasswordResetIPThrottle]

    @extend_schema(request=ResetPasswordSerializer, responses=DetailSchema)
    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            user, reset_code = services.verify_reset_code(data["email"], data["code"], request=request)
            # The code was right; a weak password is reported without using the code up.
            validate_new_password(data["new_password"], user, field="new_password")
            services.complete_password_reset(user, reset_code, data["new_password"], request=request)
        except services.AuthError as exc:
            return error_response(exc)
        return Response({
            "detail": "Your password has been reset. Please log in with your new password.",
            "redirect_to": frontend.LOGIN_PAGE,
        })
