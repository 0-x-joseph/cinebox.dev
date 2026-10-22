from dj_rest_auth.registration.views import (
    ResendEmailVerificationView,
    VerifyEmailView,
)
from dj_rest_auth.views import (
    LogoutView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetView,
)
from django.urls import include, path, re_path

# Import applies OpenAPI annotations to the authentication views.
from apps.authentication import docs  # noqa: F401
from apps.authentication.views.cookies import (
    CookieMFALoginView,
    CookieMFAVerifyView,
    CookiePasskeyLoginBeginView,
    CookiePasskeyLoginCompleteView,
    CookieRegisterView,
)
from apps.authentication.views.email import (
    email_confirm_redirect,
    email_verification_sent,
    password_reset_confirm_redirect,
    password_reset_from_key,
    password_reset_requested,
)
from apps.authentication.views.mfa import UUIDSafeTOTPActivateView
from apps.authentication.views.refresh import CookiesOnlyTokenRefreshView
from apps.authentication.views.session import SessionLoginView
from apps.authentication.views.social import (
    forty_two_callback,
    forty_two_login,
    google_callback,
    google_login,
    social_signup_notice,
)

urlpatterns = [
    path("register/", CookieRegisterView.as_view(), name="register"),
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
    path("token/", CookieMFALoginView.as_view(), name="rest_login"),
    # Step 4 of the social flow: redeem the allauth session for the JWT cookies.
    path("session/", SessionLoginView.as_view(), name="rest_session_login"),
    # Cookie rotation. dj_rest_auth.urls provides this too, but this project
    # mounts routes individually so /auth/user/ stays unmounted.
    path(
        "token/refresh/",
        CookiesOnlyTokenRefreshView.as_view(),
        name="token_refresh",
    ),
    path("logout/", LogoutView.as_view(), name="rest_logout"),
    path(
        "password/change/",
        PasswordChangeView.as_view(),
        name="rest_password_change",
    ),
    path(
        "password/reset/",
        PasswordResetView.as_view(),
        name="rest_password_reset",
    ),
    path(
        "password/reset/confirm/<str:uidb64>/<str:token>/",
        password_reset_confirm_redirect,
        name="password_reset_confirm",
    ),
    path(
        "password/reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="rest_password_reset_confirm",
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
    # Declared before the include so it wins the match: the library's activation
    # view cannot round-trip this project's UUID primary key.
    re_path(
        r"^mfa/totp/activate/?$",
        UUIDSafeTOTPActivateView.as_view(),
        name="mfa_totp_activate",
    ),
    # Second factor: TOTP enrolment, recovery codes, and the login step.
    re_path(r"^mfa/verify/?$", CookieMFAVerifyView.as_view(), name="mfa_verify"),
    path("", include("dj_rest_auth.mfa.urls")),
    # Passwordless: passkey registration, login, list, rename, delete.
    re_path(
        r"^passkeys/login/begin/?$",
        CookiePasskeyLoginBeginView.as_view(),
        name="passkey_login_begin",
    ),
    re_path(
        r"^passkeys/login/complete/?$",
        CookiePasskeyLoginCompleteView.as_view(),
        name="passkey_login_complete",
    ),
    path("passkeys/", include("dj_rest_auth.passkeys.urls")),
    # allauth owns the OAuth2 redirect and callback; only these routes are ours.
    path("social/42/login/", forty_two_login, name="forty_two_login"),
    path("social/42/login/callback/", forty_two_callback, name="forty_two_callback"),
    path("social/google/login/", google_login, name="google_login"),
    path("social/google/login/callback/", google_callback, name="google_callback"),
    path("social/signup/", social_signup_notice, name="socialaccount_signup"),
    path(
        "social/account/email-verification-sent/",
        email_verification_sent,
        name="account_email_verification_sent",
    ),
]
