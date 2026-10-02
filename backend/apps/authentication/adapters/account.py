"""allauth adapters for the social (IdP) login flow."""

import re

from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.conf import settings
from django.contrib.auth import get_user_model

User = get_user_model()

MAX_USERNAME_LENGTH = 150
_USERNAME_STRIP = re.compile(r"[^a-zA-Z0-9_.-]+")
# 42 calls it image_url, the OAuth/OIDC providers say picture.
_PICTURE_KEYS = ("picture", "avatar_url", "image_url", "logo_url")


def trusted_email_providers() -> set[str]:
    return {
        provider
        for provider in getattr(settings, "TRUSTED_EMAIL_PROVIDERS", ())
        if provider
    }


class TranscendenceAccountAdapter(DefaultAccountAdapter):
    """Normalises the email so uniqueness is case-insensitive in practice."""

    def clean_email(self, email):
        email = super().clean_email(email)
        return email.lower() if email else email

    def _after_social_login(self, request):
        """Where a 42/Google login must send the browser, or None."""
        if "/social/" in request.path:
            return settings.SOCIAL_LOGIN_REDIRECT_URL
        return None

    def get_login_redirect_url(self, request):
        return self._after_social_login(request) or super().get_login_redirect_url(
            request
        )

    def get_signup_redirect_url(self, request):
        return self._after_social_login(request) or super().get_signup_redirect_url(
            request
        )


class TranscendenceSocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_email_verified(self, provider, email):
        if getattr(provider, "id", None) in trusted_email_providers():
            return True
        return super().is_email_verified(provider, email)

    def populate_user(self, request, sociallogin, data, *args, **kwargs):
        user = super().populate_user(request, sociallogin, data, *args, **kwargs)
        extra = sociallogin.account.extra_data or {}

        if user.email:
            user.email = user.email.lower()

        user.username = self._unique_username(
            data.get("username")
            or data.get("name")
            or (user.email or "").partition("@")[0]
            or "user"
        )
        display_name = (data.get("name") or extra.get("login") or "").strip()
        if display_name and not user.display_name:
            user.display_name = display_name[:50]
        if not user.avatar:
            user.avatar = self._picture(extra)
        return user

    @staticmethod
    def _picture(extra_data):
        for key in _PICTURE_KEYS:
            value = extra_data.get(key)
            if isinstance(value, str) and value.startswith(("http://", "https://")):
                return value[:500]
        return None

    @staticmethod
    def _unique_username(candidate: str) -> str:
        base = _USERNAME_STRIP.sub("_", (candidate or "").strip().lower())[
            :MAX_USERNAME_LENGTH
        ]
        base = base.strip("_.-") or "user"
        if not User.objects.filter(username__iexact=base).exists():
            return base
        for suffix in range(1, 1000):
            tail = str(suffix)
            attempt = f"{base[: MAX_USERNAME_LENGTH - len(tail)]}{tail}"
            if not User.objects.filter(username__iexact=attempt).exists():
                return attempt
        import uuid

        return f"user_{uuid.uuid4().hex[:12]}"
