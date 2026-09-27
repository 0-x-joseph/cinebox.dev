from dj_rest_auth.registration.views import (
    RegisterView,
    ResendEmailVerificationView,
    VerifyEmailView,
)
from dj_rest_auth.views import (
    LogoutView,
    PasswordResetConfirmView,
    PasswordResetView,
    # UserDetailsView,
)
from django.urls import path
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

from . import docs  # noqa: F401
from apps.authentication.views import (
    csrf,
    email_confirm_redirect,
    email_verification_sent,
    forty_two_callback,
    forty_two_login,
    google_callback,
    google_login,
    password_reset_confirm_redirect,
    password_reset_from_key,
    password_reset_requested,
    social_signup_notice,
    social_token_exchange,
)

urlpatterns = [
    path("register/", RegisterView.as_view(), name="register"),
    path(
        "register/verify-email/",
        VerifyEmailView.as_view(),
        name="verify-email",
    ),
    path(
        "register/resend-email/",
        ResendEmailVerificationView.as_view(),
        name="resend-email",
    ),
    path(
        "account-confirm-email/<str:key>/",
        email_confirm_redirect,
        name="account_confirm_email",
    ),
    path(
        "account-confirm-email/",
        email_verification_sent,
        name="account_email_verification_sent",
    ),
    path("token/", TokenObtainPairView.as_view(), name="token"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("token/verify/", TokenVerifyView.as_view(), name="token-verify"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path(
        "password/reset/",
        PasswordResetView.as_view(),
        name="password-reset",
    ),
    path(
        "password/reset/confirm/<str:uidb64>/<str:token>/",
        password_reset_confirm_redirect,
        name="password_reset_confirm",
    ),
    path(
        "password/reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="password-reset-confirm",
    ),
    path(
        "account/password/reset/",
        password_reset_requested,
        name="account_reset_password",
    ),
    path(
        "account/password/reset/key/<str:uidb36>-<str:key>/",
        password_reset_from_key,
        name="account_reset_password_from_key",
    ),
    # path("user/", UserDetailsView.as_view(), name="user-details"),
    path("social/csrf/", csrf, name="csrf"),
    path("social/42/login/", forty_two_login, name="forty_two_login"),
    path("social/42/login/callback/", forty_two_callback, name="forty_two_callback"),
    path("social/google/login/", google_login, name="google_login"),
    path("social/google/login/callback/", google_callback, name="google_callback"),
    path("social/token/", social_token_exchange, name="social-token"),
    path("social/signup/", social_signup_notice, name="socialaccount_signup"),
    path(
        "social/account/email-verification-sent/",
        email_verification_sent,
        name="account_email_verification_sent",
    ),
]
