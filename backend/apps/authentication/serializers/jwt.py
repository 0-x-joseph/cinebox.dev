from dj_rest_auth.app_settings import api_settings
from dj_rest_auth.jwt_auth import CookieTokenRefreshSerializer
from dj_rest_auth.serializers import JWTSerializer
from drf_spectacular.utils import extend_schema_field, extend_schema_serializer
from rest_framework_simplejwt.authentication import JWTAuthentication


@extend_schema_serializer(exclude_fields=("access", "refresh"))
class CookiesOnlyJWTSerializer(JWTSerializer):
    def to_representation(self, instance):
        return {"user": self.get_user(instance)}

    @extend_schema_field(api_settings.USER_DETAILS_SERIALIZER)
    def get_user(self, obj):
        return super().get_user(obj)


class PasswordBoundCookieTokenRefreshSerializer(CookieTokenRefreshSerializer):
    def validate(self, attrs):
        refresh = self.token_class(self.extract_refresh_token())
        JWTAuthentication().get_user(refresh)
        return super().validate(attrs)
