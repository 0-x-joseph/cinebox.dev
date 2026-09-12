from rest_framework.serializers import (
    CharField,
    IntegerField,
    ModelSerializer,
    Serializer,
    SerializerMethodField,
)
from drf_spectacular.utils import extend_schema_field
from apps.reviews.models import Review


class ReviewWriteSerializer(ModelSerializer):
    class Meta:
        model = Review
        fields = ["media", "rating", "content"]


class ReviewUserSerializer(Serializer):
    id = IntegerField(help_text="User ID")
    username = CharField(help_text="Username")
    avatar = CharField(allow_null=True, help_text="Avatar image URL")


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

    @extend_schema_field(ReviewUserSerializer)
    def get_user(self, obj):
        return {
            "id": obj.user.id,
            "username": obj.user.username,
            "avatar": obj.user.avatar.url if obj.user.avatar else None,
        }


class ReviewPageSerializer(Serializer):
    """Paginated list of reviews."""

    count = IntegerField(help_text="Total number of reviews")
    next = CharField(allow_null=True, help_text="URL of the next page, if any")
    previous = CharField(allow_null=True, help_text="URL of the previous page, if any")
    results = ReviewSerializer(many=True)
