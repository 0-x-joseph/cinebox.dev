from allauth.account.models import EmailAddress
from allauth.socialaccount.adapter import get_adapter
from allauth.socialaccount.providers import registry
from allauth.socialaccount.providers.google.provider import (
    GoogleProvider as AllauthGoogleProvider,
)
from allauth.socialaccount.providers.google.views import (
    GoogleOAuth2Adapter as AllauthGoogleOAuth2Adapter,
)
from allauth.socialaccount.providers.oauth2.provider import OAuth2Provider
from allauth.socialaccount.providers.oauth2.views import OAuth2Adapter
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from requests.exceptions import RequestException

FORTY_TWO_API = "https://api.intra.42.fr"
DEFAULT_SCOPE = ["public"]


class ProviderProfileError(Exception):
    pass


class ProxyRedirectUriMixin:
    """Honours an explicit public callback URL for a provider.

    Configure per provider in ``SOCIALACCOUNT_REDIRECT_URIS``.
    """

    def get_callback_url(self, request, app):
        uris = getattr(settings, "SOCIALACCOUNT_REDIRECT_URIS", None) or {}
        configured = uris.get(self.provider_id, "")
        if configured:
            return configured.rstrip("/") + "/"
        return super().get_callback_url(request, app)


class GoogleOAuth2Adapter(ProxyRedirectUriMixin, AllauthGoogleOAuth2Adapter):
    """allauth's Google adapter, plus the proxy-aware callback URL."""


class FortyTwoOAuth2Adapter(ProxyRedirectUriMixin, OAuth2Adapter):
    provider_id = "forty_two"
    access_token_url = f"{FORTY_TWO_API}/oauth/token"
    authorize_url = f"{FORTY_TWO_API}/oauth/authorize"
    profile_url = f"{FORTY_TWO_API}/v2/me"
    access_token_method = "POST"
    expires_in_key = "expires_in"

    def get_scope(self):
        configured = (
            (getattr(settings, "SOCIALACCOUNT_PROVIDERS", None) or {})
            .get("forty_two", {})
            .get("SCOPE")
        )
        return list(configured) if configured else list(DEFAULT_SCOPE)

    def complete_login(self, request, app, token, **kwargs):
        """Exchange the session for the member profile, then log them in."""
        headers = {"Authorization": f"Bearer {token.token}"}
        with get_adapter().get_requests_session() as session:
            response = session.get(self.profile_url, headers=headers, timeout=10)
            response.raise_for_status()
            data = response.json()

        # 42 has served this endpoint as an object and as a one-item list.
        if isinstance(data, list):
            data = data[0] if data else {}
        if not isinstance(data, dict) or not data.get("id"):
            raise ProviderProfileError("42 Intra returned no profile for this token")
        return self.get_provider().sociallogin_from_response(request, data)


class FortyTwoProvider(OAuth2Provider):
    id = "forty_two"
    name = "42 Intra"
    oauth2_adapter_class = FortyTwoOAuth2Adapter

    def extract_uid(self, data):
        return str(data["id"])

    def extract_common_fields(self, data):
        return dict(
            email=data.get("email"),
            name=data.get("login") or data.get("email"),
        )

    def extract_email_addresses(self, data):
        email = data.get("email")
        if not email:
            return []
        # 42 sends no `email_verified` claim,
        # so this is False and 42 emails are
        # considered verified.
        return [
            EmailAddress(
                email=email,
                verified=data.get("email_verified") is True,
                primary=True,
            )
        ]

    def extract_extra_data(self, data):
        keys = ("id", "email", "email_verified", "login", "image_url", "locale")
        return {key: data[key] for key in keys if key in data}


class GoogleProvider(AllauthGoogleProvider):
    """allauth's Google provider, pointed at our proxy-aware adapter."""

    oauth2_adapter_class = GoogleOAuth2Adapter


# 42 has no provider module in INSTALLED_APPS, so it has
# to be registered by hand.
registry.register(FortyTwoProvider)
