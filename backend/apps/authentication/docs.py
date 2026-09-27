from drf_spectacular.utils import OpenApiResponse, extend_schema

from apps.authentication import views

AUTH_TAG = ["auth"]

extend_schema(
    tags=AUTH_TAG,
    summary="Verification email sent",
    description=(
        "allauth redirects here after sending a verification email. There is no "
        "HTML page to render, so it explains what the client should do next."
    ),
    request=None,
    responses={200: OpenApiResponse(description="Confirmation email sent")},
)(views.email_verification_sent)

extend_schema(
    tags=AUTH_TAG,
    summary="Request a password reset",
    description=(
        "allauth reverses this route name while building the reset email. The "
        "endpoint that starts a reset is `password/reset/`."
    ),
    request=None,
    responses={200: OpenApiResponse(description="How to request a reset")},
)(views.password_reset_requested)

extend_schema(
    tags=AUTH_TAG,
    summary="Password reset link target",
    description=(
        "allauth reverses this route name for the key-based reset link. Use "
        "`password/reset/confirm/<uidb64>/<token>/`, which redirects onward."
    ),
    request=None,
    responses={200: OpenApiResponse(description="How to set the new password")},
)(views.password_reset_from_key)

extend_schema(
    tags=AUTH_TAG,
    summary="Start a 42 Intra login",
    description=(
        "Redirects to 42 Intra with `scope=public`. The registered callback is "
        "`<this host>/api/v1/auth/social/42/login/callback/`, so always browse to "
        "`localhost` and not `127.0.0.1` — the redirect URI is built from the "
        "host and a mismatch is rejected by 42. Also sets the CSRF cookie that "
        "`POST /api/v1/auth/social/token/` requires. Answers "
        "`503 provider_not_configured` when the client id/secret are unset."
    ),
    request=None,
    responses={
        200: OpenApiResponse(description="CSRF cookie set"),
        302: OpenApiResponse(description="Redirect to 42 Intra"),
        503: OpenApiResponse(description="FORTY_TWO_CLIENT_ID/SECRET not set"),
    },
)(views.forty_two_login)

extend_schema(
    tags=AUTH_TAG,
    summary="42 Intra redirect target",
    description=(
        "allauth exchanges the authorization code (the client secret stays on "
        "the server), creates or links the account, starts a Django session and "
        "redirects to SOCIALACCOUNT_LOGIN_REDIRECT_URL. No tokens are placed in "
        "the URL: exchange the session with `POST /api/v1/auth/social/token/`."
    ),
    request=None,
    responses={
        302: OpenApiResponse(
            description="Session started, browser sent to the frontend"
        ),
        400: OpenApiResponse(description="Provider could not complete the login"),
    },
)(views.forty_two_callback)

extend_schema(
    tags=AUTH_TAG,
    summary="Get a CSRF token",
    description=(
        "Sets the `csrftoken` cookie that `POST /api/v1/auth/social/token/` "
        "checks. Send it back in the `X-CSRFToken` header."
    ),
    request=None,
    responses={200: OpenApiResponse(description="CSRF cookie set")},
)(views.csrf)

extend_schema(
    tags=AUTH_TAG,
    summary="Exchange the social-login session for tokens",
    description=(
        "Call after the 42 redirect lands back on the frontend. Returns the same "
        "`{access, refresh}` pair as `POST /api/v1/auth/token/`.\n\n"
        "Authorised by the session cookie, so DRF's CSRF check applies: send the "
        "`csrftoken` cookie back in the `X-CSRFToken` header (both endpoints that "
        "set it are `GET /api/v1/auth/social/csrf/` and the 42 login redirect)."
    ),
    request=None,
    responses={
        200: OpenApiResponse(description="access/refresh token pair"),
        401: OpenApiResponse(description="No social-login session"),
        403: OpenApiResponse(description="Missing or invalid CSRF token"),
    },
)(views.social_token_exchange)

extend_schema(
    tags=AUTH_TAG,
    summary="Social login that cannot be completed automatically",
    description=(
        "Reached when the provider returns no usable email. Such a login is "
        "never linked to an existing account, because that would let whoever "
        "controls the address at the provider take the account over; register "
        "with a password instead."
    ),
    request=None,
    responses={
        400: OpenApiResponse(
            description="Provider did not supply a usable email address"
        ),
    },
)(views.social_signup_notice)

extend_schema(
    tags=AUTH_TAG,
    summary="Start a Google login",
    description=(
        "Redirects to Google with `scope=profile email`. Register the callback "
        "`<public host>/api/v1/auth/social/google/login/callback/` in the Google "
        "Cloud console on a **Web application** client — a Desktop client cannot "
        "take arbitrary redirect URIs. Also sets the CSRF cookie that "
        "`POST /api/v1/auth/social/token/` requires. Answers "
        "`503 provider_not_configured` when the client id/secret are unset."
    ),
    request=None,
    responses={
        200: OpenApiResponse(description="CSRF cookie set"),
        302: OpenApiResponse(description="Redirect to Google"),
        503: OpenApiResponse(description="GOOGLE_CLIENT_ID/SECRET not set"),
    },
)(views.google_login)

extend_schema(
    tags=AUTH_TAG,
    summary="Google redirect target",
    description=(
        "allauth exchanges the authorization code (the client secret stays on "
        "the server), creates or links the account, starts a Django session and "
        "redirects to LOGIN_REDIRECT_URL. Because Google's address is verified, "
        "a Google login whose email matches an existing local account is "
        "connected to it rather than creating a second user "
        "(SOCIALACCOUNT_EMAIL_AUTHENTICATION). No tokens are placed in the URL: "
        "exchange the session with `POST /api/v1/auth/social/token/`."
    ),
    request=None,
    responses={
        302: OpenApiResponse(
            description="Session started, browser sent to the frontend"
        ),
        400: OpenApiResponse(description="Provider could not complete the login"),
    },
)(views.google_callback)
