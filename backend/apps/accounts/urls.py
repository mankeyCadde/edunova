"""Authentication API, mounted at /api/v1/auth/."""
from django.urls import path

from . import views

urlpatterns = [
    path("csrf/", views.CsrfView.as_view(), name="auth-csrf"),
    path("session/", views.SessionView.as_view(), name="auth-session"),
    path("login/", views.LoginView.as_view(), name="auth-login"),
    path("logout/", views.LogoutView.as_view(), name="auth-logout"),
    path("register/", views.RegisterView.as_view(), name="auth-register"),
    path("me/", views.MeView.as_view(), name="auth-me"),
    path("password/change/", views.PasswordChangeView.as_view(), name="auth-password-change"),
    path("me/avatar/", views.AvatarView.as_view(), name="auth-me-avatar"),
    path("me/preferences/", views.PreferencesView.as_view(), name="auth-me-preferences"),
    path("me/delete/", views.DeleteAccountView.as_view(), name="auth-me-delete"),
    path("email/change/", views.EmailChangeView.as_view(), name="auth-email-change"),
    path("email/resend/", views.EmailResendView.as_view(), name="auth-email-resend"),
    path("email/confirm/", views.EmailConfirmView.as_view(), name="auth-email-confirm"),
    path("email/verification/resend/", views.VerificationResendView.as_view(), name="auth-email-verification-resend"),
    path("password/forgot/", views.ForgotPasswordView.as_view(), name="auth-password-forgot"),
    path("password/reset/", views.ResetPasswordView.as_view(), name="auth-password-reset"),
]
