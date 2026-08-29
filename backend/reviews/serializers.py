from rest_framework.serializers import ModelSerializer, SerializerMethodField
from reviews.models import Review


class ReviewWriteSerializer(ModelSerializer):
    class Meta:
        model = Review
        fields = ["media", "rating", "content"]


class ReviewSerializer(ModelSerializer):
    user = SerializerMethodField()

    class Meta:
        model = Review
        fields = [
            "id",
            "user",
            "media",
            "rating",
            "content",
            "created_at",
            "updated_at",
        ]

    def get_user(self, obj):
        return {
            "id": obj.user.id,
            "username": obj.user.username,
            "avatar": obj.user.avatar.url if obj.user.avatar else None,
        }
