from rest_framework.serializers import ModelSerializer
from apps.social.models import Follow
from apps.users.serializers import UserPublicSerializer


class FollowSerializer(ModelSerializer):
    follower = UserPublicSerializer(read_only=True)
    following = UserPublicSerializer(read_only=True)

    class Meta:
        model = Follow
        fields = ["id", "follower", "following", "created_at"]
