from dj_rest_auth.app_settings import api_settings
from dj_rest_auth.utils import jwt_encode
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.docs import session_login_schema


@session_login_schema
class SessionLoginView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_scope = "dj_rest_auth"

    def post(self, request, *args, **kwargs):
        access_token, refresh_token = jwt_encode(request.user)
        serializer = api_settings.JWT_SERIALIZER(
            instance={"user": request.user, "access": access_token, "refresh": ""},
            context={"request": request, "view": self},
        )
        response = Response(serializer.data, status=status.HTTP_200_OK)
        if api_settings.USE_JWT:
            from dj_rest_auth.jwt_auth import set_jwt_cookies

            set_jwt_cookies(response, access_token, refresh_token)
        return response
