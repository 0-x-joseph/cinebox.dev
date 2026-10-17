"""Refresh the JWT cookies.

WORKAROUND — the library's refresh view leaks token material into the body.
=======================================================================

``dj_rest_auth.jwt_auth.get_refresh_view()`` reads the refresh token from its
cookie, rotates, and sets fresh cookies — but it leaves ``access`` (and
``refresh_expiration``) in the JSON body. That defeats the point of
``JWT_AUTH_HTTPONLY``: login and MFA hand back only ``{"user": …}`` while the
token rides in an ``HttpOnly`` cookie, and the refresh path would then leak the
access token straight back into JavaScript on every rotation.

``CookiesOnlyTokenRefreshView`` delegates cookie creation to the library, then
strips the body so it matches the login contract. It also enforces CSRF without
access-cookie authentication and validates the refresh token's password binding.

Remove this once dj-rest-auth applies the same redaction to its refresh
response; watch for it on the next upgrade, alongside the other two
documented workarounds in this package.
"""

from dj_rest_auth.jwt_auth import get_refresh_view
from rest_framework import status

from apps.authentication.serializers.jwt import (
    PasswordBoundCookieTokenRefreshSerializer,
)
from apps.authentication.views.cookies import CookieIssuingCSRFMixin


class CookiesOnlyTokenRefreshView(CookieIssuingCSRFMixin, get_refresh_view()):
    """Refresh password-bound cookies, with CSRF even if access has expired."""

    serializer_class = PasswordBoundCookieTokenRefreshSerializer

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK and isinstance(
            response.data, dict
        ):
            for key in ("access", "refresh", "access_expiration", "refresh_expiration"):
                response.data.pop(key, None)
        return response
