from dj_rest_auth.jwt_auth import get_refresh_view
from rest_framework import status

from apps.authentication.docs import cookie_refresh_schema
from apps.authentication.serializers.jwt import (
    PasswordBoundCookieTokenRefreshSerializer,
)
from apps.authentication.views.cookies import CookieIssuingCSRFMixin


@cookie_refresh_schema
class CookiesOnlyTokenRefreshView(CookieIssuingCSRFMixin, get_refresh_view()):
    serializer_class = PasswordBoundCookieTokenRefreshSerializer

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK and isinstance(
            response.data, dict
        ):
            for key in ("access", "refresh", "access_expiration", "refresh_expiration"):
                response.data.pop(key, None)
        return response
