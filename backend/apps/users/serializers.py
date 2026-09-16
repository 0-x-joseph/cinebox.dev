from rest_framework.serializers import (
    CharField,
    EmailField,
    ModelSerializer,
    Serializer,
)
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
        user.save()
        return user


class LogoutSerializer(Serializer):
    refresh = CharField(help_text="The refresh token to blacklist")


class ForgotPasswordSerializer(Serializer):
    email = EmailField(help_text="Email of the account requesting a password reset")


class ResetPasswordSerializer(Serializer):
    reset_token = CharField(help_text="Token returned by the forgot-password endpoint")
    password = CharField(write_only=True, help_text="New password")
    confirm_password = CharField(write_only=True, help_text="New password, repeated")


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
