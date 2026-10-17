from rest_framework import serializers

from apps.social.models import Block, Follow
from apps.users.serializers import UserPublicSerializer


class FollowSerializer(serializers.ModelSerializer):
    follower = UserPublicSerializer(read_only=True)
    following = UserPublicSerializer(read_only=True)

    class Meta:
        model = Follow
        fields = ["id", "follower", "following", "created_at"]


class FollowStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["followed", "unfollowed"])


class FollowersCountSerializer(serializers.Serializer):
    followers = serializers.IntegerField()


class FollowingCountSerializer(serializers.Serializer):
    following = serializers.IntegerField()


class BlockSerializer(serializers.ModelSerializer):
    blocker_username = serializers.CharField(source="blocker.username", read_only=True)
    blocked_username = serializers.CharField(source="blocked.username", read_only=True)

    class Meta:
        model = Block
        fields = [
            "id",
            "blocker",
            "blocker_username",
            "blocked",
            "blocked_username",
            "reason",
            "created_at",
        ]
        read_only_fields = ["id", "blocker", "created_at"]


class CreateBlockSerializer(serializers.Serializer):
    user_id = serializers.UUIDField()
    reason = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        default="",
        help_text="Private note, visible only to the person creating the block.",
    )


class BlockStatusSerializer(serializers.Serializer):
    user_id = serializers.UUIDField()
    is_blocked = serializers.BooleanField()
    has_blocked = serializers.BooleanField()
    is_blocked_by = serializers.BooleanField()


class BlockedUserSerializer(serializers.Serializer):
    user_id = serializers.UUIDField()
    username = serializers.CharField()
    reason = serializers.CharField()
    created_at = serializers.CharField()


class BlockerUserSerializer(serializers.Serializer):
    """Public relationship metadata, never another user's private block note."""

    user_id = serializers.UUIDField()
    username = serializers.CharField()
    created_at = serializers.CharField()


class ErrorSerializer(serializers.Serializer):
    error = serializers.CharField()

    class Meta:
        ref_name = "SocialError"
