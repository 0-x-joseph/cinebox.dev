from drf_spectacular.utils import OpenApiResponse, extend_schema

from apps.authentication.views import social as social_views

AUTH_TAG = ["auth"]

extend_schema(
    tags=AUTH_TAG,
    summary="Start a 42 Intra login",
    description=(
        "Redirects to 42 Intra with `scope=public`. The registered callback is "
        "`<this host>/api/v1/auth/social/42/login/callback/`, so always browse to "
        "`localhost` and not `127.0.0.1` — the redirect URI is built from the "
        "host and a mismatch is rejected by 42. Answers `503 "
        "provider_not_configured` when the client id/secret are unset."
    ),
    request=None,
    responses={
        302: OpenApiResponse(description="Redirect to 42 Intra"),
        503: OpenApiResponse(description="FORTY_TWO_CLIENT_ID/SECRET not set"),
    },
)(social_views.forty_two_login)

extend_schema(
    tags=AUTH_TAG,
    summary="42 Intra redirect target",
    description=(
        "allauth exchanges the authorization code (the client secret stays on "
        "the server), creates or links the account, starts a Django session and "
        "redirects to SOCIAL_LOGIN_REDIRECT_URL."
    ),
    request=None,
    responses={
        302: OpenApiResponse(
            description="Session started, browser sent to the frontend"
        ),
        400: OpenApiResponse(description="Provider could not complete the login"),
    },
)(social_views.forty_two_callback)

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
)(social_views.social_signup_notice)

extend_schema(
    tags=AUTH_TAG,
    summary="Start a Google login",
    description=(
        "Redirects to Google with `scope=profile email`. Register the callback "
        "`<public host>/api/v1/auth/social/google/login/callback/` in the Google "
        "Cloud console on a **Web application** client — a Desktop client cannot "
        "take arbitrary redirect URIs. Answers `503 provider_not_configured` when "
        "the client id/secret are unset."
    ),
    request=None,
    responses={
        302: OpenApiResponse(description="Redirect to Google"),
        503: OpenApiResponse(description="GOOGLE_CLIENT_ID/SECRET not set"),
    },
)(social_views.google_login)

extend_schema(
    tags=AUTH_TAG,
    summary="Google redirect target",
    description=(
        "allauth exchanges the authorization code (the client secret stays on "
        "the server), creates or links the account, starts a Django session and "
        "redirects to SOCIAL_LOGIN_REDIRECT_URL. Because Google's address is verified, "
        "a Google login whose email matches an existing local account is "
        "connected to it rather than creating a second user "
        "(SOCIALACCOUNT_EMAIL_AUTHENTICATION). No tokens are placed in the URL."
    ),
    request=None,
    responses={
        302: OpenApiResponse(
            description="Session started, browser sent to the frontend"
        ),
        400: OpenApiResponse(description="Provider could not complete the login"),
    },
)(social_views.google_callback)
