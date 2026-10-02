"""Refresh the JWT cookies.

WORKAROUND — the library's refresh view leaks token material into the body.
=======================================================================

``dj_rest_auth.jwt_auth.get_refresh_view()`` reads the refresh token from its
cookie, rotates, and sets fresh cookies — but it leaves ``access`` (and
``refresh_expiration``) in the JSON body. That defeats the point of
``JWT_AUTH_HTTPONLY``: login and MFA hand back only ``{"user": …}`` while the
token rides in an ``HttpOnly`` cookie, and the refresh path would then leak the
access token straight back into JavaScript on every rotation.

``CookiesOnlyTokenRefreshView`` delegates to the library view for the actual
refresh, then strips the body so it matches the login contract. The cookies are
untouched, so behaviour is otherwise identical.

Remove this once dj-rest-auth applies the same redaction to its refresh
response; watch for it on the next upgrade, alongside the other two
documented workarounds in this package.
"""

from dj_rest_auth.jwt_auth import get_refresh_view
from rest_framework.response import Response
from rest_framework import status


class CookiesOnlyTokenRefreshView(get_refresh_view()):
    """Rotate the JWT cookies without returning the token in the body."""

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK and isinstance(
            response.data, dict
        ):
            for key in ("access", "refresh", "access_expiration", "refresh_expiration"):
                response.data.pop(key, None)
        return response
