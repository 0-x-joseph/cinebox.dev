from allauth.socialaccount.providers.oauth2.views import (
    OAuth2CallbackView,
    OAuth2LoginView,
)
from django.conf import settings
from requests.exceptions import RequestException
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.authentication.docs import (
    forty_two_callback_schema,
    forty_two_login_schema,
    google_callback_schema,
    google_login_schema,
    social_signup_schema,
)
from apps.authentication.providers import (
    FortyTwoOAuth2Adapter,
    GoogleOAuth2Adapter,
    ProviderProfileError,
)


def _provider_login(request, adapter, provider_name, env_keys):
    providers = getattr(settings, "SOCIALACCOUNT_PROVIDERS", None) or {}
    app = (providers.get(adapter.provider_id) or {}).get("APP") or {}
    if not app.get("client_id") or not app.get("secret"):
        return Response(
            {
                "error": "provider_not_configured",
                "detail": (
                    f"{provider_name} login is not configured on this server yet. "
                    f"Set {', '.join(env_keys)} and restart the api container."
                ),
                "missing_settings": list(env_keys),
            },
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return OAuth2LoginView.adapter_view(adapter)(request)


def _provider_callback(request, adapter, provider_name, start_path):
    try:
        response = OAuth2CallbackView.adapter_view(adapter)(request)
    except RequestException:
        return Response(
            {
                "error": "identity_provider_unreachable",
                "detail": (
                    f"{provider_name} could not be reached from the server. "
                    "This is a network or DNS problem on our side, not a "
                    "problem with your login."
                ),
            },
            status=status.HTTP_502_BAD_GATEWAY,
        )
    except ProviderProfileError as exc:
        return Response(
            {"error": "social_login_failed", "detail": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if 300 <= response.status_code < 400:
        return response
    if response.get("Content-Type", "").startswith("text/html"):
        return Response(
            {
                "error": "social_login_rejected",
                "detail": (
                    f"{provider_name} did not complete the login: it was "
                    "cancelled, the code was refused, or it could not be "
                    f"reached. Start again from {start_path}."
                ),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    return response


@forty_two_login_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def forty_two_login(request):
    return _provider_login(
        request,
        FortyTwoOAuth2Adapter,
        "42 Intra",
        ("FORTY_TWO_CLIENT_ID", "FORTY_TWO_CLIENT_SECRET"),
    )


@forty_two_callback_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def forty_two_callback(request):
    return _provider_callback(
        request, FortyTwoOAuth2Adapter, "42 Intra", "/api/v1/auth/social/42/login/"
    )


@google_login_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def google_login(request):
    return _provider_login(
        request,
        GoogleOAuth2Adapter,
        "Google",
        ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
    )


@google_callback_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def google_callback(request):
    return _provider_callback(
        request, GoogleOAuth2Adapter, "Google", "/api/v1/auth/social/google/login/"
    )


@social_signup_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def social_signup_notice(request):
    return Response(
        {
            "error": "social_signup_required",
            "detail": (
                "This provider did not return a usable email address, so the "
                "account cannot be created or linked automatically. Register with "
                "POST /api/v1/auth/register/ and sign in with your password."
            ),
        },
        status=status.HTTP_400_BAD_REQUEST,
    )
