from rest_framework.serializers import ModelSerializer
from .models import User


class UserRegisterSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = [
            "username",
            "email",
            "password",
        ]
        extra_kwargs = {"password": {"write_only": True}}

    def create(self, validated_data):
        user = User(**validated_data)
        user.set_password(validated_data["password"])
        return user


class UserPublicSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = [
            "username",
            "display_name",
            "avatar",
            "bio",
            "followers_count",
            "following_count",
            "location",
            "timezone",
        ]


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
