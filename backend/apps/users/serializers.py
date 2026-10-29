from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.serializers import ModelSerializer

from apps.users.models import User
from core.storage import get_avatars_storage


@extend_schema_field(serializers.CharField(allow_null=True, read_only=True))
class AvatarField(serializers.Field):
    """The public avatar URL, read-only.

    Resolves in one of two ways, so the response shape never changes:

    * ``avatar_key`` set -> the object-storage URL for that key
    * otherwise            -> the legacy remote URL (e.g. from social sign-in)

    Upload goes through ``POST /users/me/avatar/``, not through this field.
    Writing ``avatar`` directly is refused: it accepted any URL string, which let
    a client point their own profile at an arbitrary host.
    """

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
        read_only_fields = ["id", "created_at"]


class UserMeSerializer(ModelSerializer):
    avatar = AvatarField()
    is_verified = serializers.BooleanField(source="is_email_verified", read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "display_name",
            "email",
            "avatar",
            "bio",
            "is_private",
            "is_verified",
            "language",
            "timezone",
            "followers_count",
            "following_count",
            "last_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "email",
            "followers_count",
            "following_count",
            "last_active",
            "created_at",
            "updated_at",
        ]
