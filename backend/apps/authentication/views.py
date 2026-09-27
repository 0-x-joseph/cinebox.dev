from django.conf import settings
from django.http import HttpResponseRedirect
from django.views.decorators.csrf import ensure_csrf_cookie
from allauth.socialaccount.providers.oauth2.views import (
    OAuth2CallbackView,
    OAuth2LoginView,
)
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from requests.exceptions import RequestException
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authentication.providers import (
    FortyTwoOAuth2Adapter,
    GoogleOAuth2Adapter,
    ProviderProfileError,
)


def _provider_app(provider_id):
    """The provider's SocialApp as built from settings, or None if unconfigured."""
    providers = getattr(settings, "SOCIALACCOUNT_PROVIDERS", None) or {}
    app = (providers.get(provider_id) or {}).get("APP") or {}
    return app if app.get("client_id") and app.get("secret") else None


def _provider_not_configured(provider_name, missing):
    return Response(
        {
            "error": "provider_not_configured",
            "detail": (
                f"{provider_name} login is not configured on this server yet. "
                f"Set {', '.join(missing)} and restart the api container."
            ),
            "missing_settings": list(missing),
        },
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


def provider_login_view(login_view, provider_id, provider_name, env_keys):
    """A provider's login view, refusing to start without credentials."""

    @ensure_csrf_cookie
    @api_view(["GET"])
    @permission_classes([AllowAny])
    def view(request):
        if _provider_app(provider_id) is None:
            return _provider_not_configured(provider_name, env_keys)
        return login_view(request)

    return view


def provider_callback_view(callback_view, provider_name, start_path):
    """A provider's redirect target, with its failures made legible."""

    @api_view(["GET"])
    @permission_classes([AllowAny])
    def view(request):
        try:
            response = callback_view(request)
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

    return view


_forty_two_login_view = OAuth2LoginView.adapter_view(FortyTwoOAuth2Adapter)
_forty_two_callback_view = OAuth2CallbackView.adapter_view(FortyTwoOAuth2Adapter)

forty_two_login = provider_login_view(
    lambda request: _forty_two_login_view(request),
    "forty_two",
    "42 Intra",
    ("FORTY_TWO_CLIENT_ID", "FORTY_TWO_CLIENT_SECRET"),
)
forty_two_callback = provider_callback_view(
    lambda request: _forty_two_callback_view(request),
    "42 Intra",
    "/api/v1/auth/social/42/login/",
)

_google_login_view = OAuth2LoginView.adapter_view(GoogleOAuth2Adapter)
_google_callback_view = OAuth2CallbackView.adapter_view(GoogleOAuth2Adapter)

google_login = provider_login_view(
    lambda request: _google_login_view(request),
    "google",
    "Google",
    ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
)
google_callback = provider_callback_view(
    lambda request: _google_callback_view(request),
    "Google",
    "/api/v1/auth/social/google/login/",
)


@ensure_csrf_cookie
@api_view(["GET"])
@permission_classes([AllowAny])
def csrf(request):
    """Hand out a CSRF cookie for ``POST /auth/social/token/``."""
    return Response({"detail": "CSRF cookie set."})


@api_view(["POST"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def social_token_exchange(request):
    user = request.user
    refresh = RefreshToken.for_user(user)
    return Response({"access": str(refresh.access_token), "refresh": str(refresh)})


def email_confirm_redirect(request, key):
    base = settings.EMAIL_CONFIRM_REDIRECT_BASE_URL.rstrip("/")
    return HttpResponseRedirect(f"{base}/{key}")


def password_reset_confirm_redirect(request, uidb64, token):
    base = settings.PASSWORD_RESET_CONFIRM_REDIRECT_BASE_URL.rstrip("/")
    return HttpResponseRedirect(f"{base}/{uidb64}/{token}")


@api_view(["GET"])
@permission_classes([AllowAny])
def email_verification_sent(request):
    return Response(
        {
            "status": "verification_sent",
            "detail": (
                "Check your inbox and POST the key from the link to "
                "/api/v1/auth/register/verify-email/."
            ),
        }
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def password_reset_requested(request):
    return Response(
        {
            "status": "password_reset_requested",
            "detail": (
                "POST email to /api/v1/auth/password/reset/ to receive a reset link."
            ),
        }
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def password_reset_from_key(request, uidb36, key):
    return Response(
        {
            "status": "password_reset",
            "detail": (
                "POST uid, token, new_password1 and new_password2 to "
                "/api/v1/auth/password/reset/confirm/ to set the new password."
            ),
        }
    )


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
