from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiResponse,
    PolymorphicProxySerializer,
    extend_schema,
    extend_schema_view,
)

from apps.authentication.serializers.jwt import CookiesOnlyJWTSerializer
from apps.authentication.serializers.mfa import (
    MFAChallengeSerializer,
    TOTPActivationResponseSerializer,
)
from apps.authentication.serializers.responses import (
    AuthNoticeSerializer,
    AuthSocialErrorSerializer,
    ProviderNotConfiguredSerializer,
)

AUTH_TAG = ["auth"]
ERRORS = {
    code: OpenApiResponse(OpenApiTypes.OBJECT, description=description)
    for code, description in (
        (400, "Invalid request"),
        (401, "Authentication failed"),
        (403, "Permission or CSRF check failed"),
        (429, "Request throttled"),
    )
}

cookie_login_schema = extend_schema_view(
    post=extend_schema(
        tags=AUTH_TAG,
        summary="Sign in with a password",
        description=(
            "Requires CSRF. Sets HTTP-only JWT cookies and returns the user, "
            "or returns an MFA challenge without issuing cookies."
        ),
        responses={
            200: PolymorphicProxySerializer(
                component_name="CookieLoginResponse",
                serializers=[CookiesOnlyJWTSerializer, MFAChallengeSerializer],
                resource_type_field_name=None,
            ),
            **ERRORS,
        },
    )
)
mfa_verify_schema = extend_schema_view(
    post=extend_schema(
        tags=AUTH_TAG,
        summary="Complete an MFA login",
        description="Requires CSRF. Sets HTTP-only JWT cookies without body tokens.",
        responses={200: CookiesOnlyJWTSerializer, **ERRORS},
    )
)
totp_activation_schema = extend_schema_view(
    post=extend_schema(
        tags=AUTH_TAG,
        summary="Confirm TOTP activation",
        responses={200: TOTPActivationResponseSerializer, **ERRORS},
    )
)
session_login_schema = extend_schema_view(
    post=extend_schema(
        tags=AUTH_TAG,
        summary="Exchange an authenticated session for JWT cookies",
        description=(
            "Requires a Django session and CSRF. Returns the same user payload "
            "as password login, with no JWTs in the body. Does not re-challenge MFA."
        ),
        request=None,
        responses={200: CookiesOnlyJWTSerializer, **ERRORS},
    )
)
cookie_refresh_schema = extend_schema_view(
    post=extend_schema(
        tags=AUTH_TAG,
        summary="Refresh the HTTP-only JWT cookies",
        description=(
            "Requires CSRF and a password-bound refresh token. The token is read "
            "from the refresh cookie unless overridden in the request body. "
            "Returns an empty object; JWTs and token expirations stay out of the body."
        ),
        responses={
            200: {"type": "object", "properties": {}, "additionalProperties": False},
            **ERRORS,
        },
    )
)


def _social_login_schema(provider_name, credentials):
    return extend_schema(
        tags=AUTH_TAG,
        summary=f"Start a {provider_name} login",
        description=(
            "Allauth owns OAuth state and code exchange. The callback uses the "
            "configured public redirect URI, or the current request host. "
            f"Requires {credentials}."
        ),
        request=None,
        responses={
            302: OpenApiResponse(description=f"Redirect to {provider_name}"),
            503: ProviderNotConfiguredSerializer,
        },
    )


def _social_callback_schema(provider_name):
    return extend_schema(
        tags=AUTH_TAG,
        summary=f"{provider_name} redirect target",
        description=(
            "Allauth validates the callback, creates or links the account under "
            "the configured email-trust policy, starts a Django session and "
            "redirects to SOCIAL_LOGIN_REDIRECT_URL. Redeem that session through "
            "POST /api/v1/auth/session/. No JWTs are placed in the URL."
        ),
        request=None,
        responses={
            302: OpenApiResponse(description="Session started; redirect to frontend"),
            400: AuthSocialErrorSerializer,
            502: AuthSocialErrorSerializer,
        },
    )


forty_two_login_schema = _social_login_schema(
    "42 Intra", "FORTY_TWO_CLIENT_ID and FORTY_TWO_CLIENT_SECRET"
)
forty_two_callback_schema = _social_callback_schema("42 Intra")
google_login_schema = _social_login_schema(
    "Google", "GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET"
)
google_callback_schema = _social_callback_schema("Google")
social_signup_schema = extend_schema(
    tags=AUTH_TAG,
    summary="Social login that cannot be completed automatically",
    request=None,
    responses={400: AuthSocialErrorSerializer},
)
email_verification_sent_schema = extend_schema(
    tags=AUTH_TAG,
    summary="Explain how to confirm an email address",
    request=None,
    responses={200: AuthNoticeSerializer},
)
password_reset_requested_schema = extend_schema(
    tags=AUTH_TAG,
    summary="Explain how to request a password reset",
    request=None,
    responses={200: AuthNoticeSerializer},
)
password_reset_from_key_schema = extend_schema(
    tags=AUTH_TAG,
    summary="Explain how to confirm a password reset",
    request=None,
    responses={200: AuthNoticeSerializer},
)
