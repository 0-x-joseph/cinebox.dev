"""Login response shape for cookie-based JWT.

``JWT_AUTH_HTTPONLY`` only blanks ``refresh`` in the response body; ``access``
is still returned, which would leave the token available to JavaScript and
invite the frontend to store it. Since the tokens are delivered as HTTP-only
cookies, the body carries just the user.
"""

from dj_rest_auth.jwt_auth import CookieTokenRefreshSerializer
from dj_rest_auth.serializers import JWTSerializer
from rest_framework_simplejwt.authentication import JWTAuthentication


class CookiesOnlyJWTSerializer(JWTSerializer):
    """The user payload without any token material."""

    def to_representation(self, instance):
        return {
            "user": self.get_user(instance),
        }


class PasswordBoundCookieTokenRefreshSerializer(CookieTokenRefreshSerializer):
    """Apply account/revocation checks before issuing new cookies.

    SimpleJWT's refresh serializer checks activity, but does not apply its
    CHECK_REVOKE_TOKEN password-hash check. Use the same user validation as REST
    and WebSocket authentication so recovery cannot be undone by an old refresh.
    """

    def validate(self, attrs):
        refresh = self.token_class(self.extract_refresh_token())
        JWTAuthentication().get_user(refresh)
        return super().validate(attrs)
