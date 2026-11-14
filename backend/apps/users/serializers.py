from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.serializers import ModelSerializer

from apps.users.models import User
from core.storage import get_avatars_storage


@extend_schema_field(serializers.CharField(allow_null=True, read_only=True))
class AvatarField(serializers.Field):
    def __init__(self, **kwargs):
        kwargs.setdefault("read_only", True)
        kwargs.setdefault("source", "*")
        super().__init__(**kwargs)

    def to_representation(self, user) -> str | None:
        if user.avatar_key:
            return get_avatars_storage().url(user.avatar_key)
        return user.avatar or None


class UserPublicSerializer(ModelSerializer):
    avatar = AvatarField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "display_name",
            "avatar",
            "bio",
            "followers_count",
            "following_count",
            "timezone",
            "created_at",
        ]
        read_only_fields = fields


class UserMeSerializer(ModelSerializer):
    avatar = AvatarField()
    is_verified = serializers.BooleanField(source="is_email_verified", read_only=True)
    has_password = serializers.BooleanField(
        source="has_usable_password", read_only=True
    )

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "display_name",
            "first_name",
            "last_name",
            "email",
            "avatar",
            "bio",
            "is_private",
            "is_verified",
            "language",
            "timezone",
            "has_password",
            "followers_count",
            "following_count",
            "last_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class UserUpdateSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = [
            "username",
            "display_name",
            "first_name",
            "last_name",
            "bio",
            "is_private",
            "language",
            "timezone",
        ]


@extend_schema_field(OpenApiTypes.BINARY)
class AvatarFileField(serializers.FileField):
    pass


class AvatarUploadSerializer(serializers.Serializer):
    file = AvatarFileField(error_messages={"required": "No file was uploaded."})


class UserUpdateResponseSerializer(serializers.Serializer):
    message = serializers.CharField(read_only=True)
