"""Login response shape for cookie-based JWT.

``JWT_AUTH_HTTPONLY`` only blanks ``refresh`` in the response body; ``access``
is still returned, which would leave the token available to JavaScript and
invite the frontend to store it. Since the tokens are delivered as HTTP-only
cookies, the body carries just the user.
"""

from dj_rest_auth.serializers import JWTSerializer


class CookiesOnlyJWTSerializer(JWTSerializer):
    """The user payload without any token material."""

    def to_representation(self, instance):
        return {
            "user": self.get_user(instance),
        }
