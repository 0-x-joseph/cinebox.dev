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
            "avatar",
            "bio",
        ]


class UserMeSerializer(ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "avatar",
            "bio",
            "is_private",
            "created_at",
            "updated_at",
        ]
