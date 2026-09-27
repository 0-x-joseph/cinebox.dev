from rest_framework.serializers import ModelSerializer

from .models import User


class UserPublicSerializer(ModelSerializer):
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
        ]
        read_only_fields = ["id"]


class UserMeSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "display_name",
            "email",
            "first_name",
            "last_name",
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
            "first_name",
            "last_name",
            "is_verified",
            "followers_count",
            "following_count",
            "last_active",
            "created_at",
            "updated_at",
        ]
