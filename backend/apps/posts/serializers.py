from rest_framework import serializers

from apps.posts.services import FEED_MAX_LIMIT, SORT_CHOICES


class PostPaginationQuerySerializer(serializers.BaseSerializer):
    def to_internal_value(self, data):
        try:
            return {
                "limit": int(data.get("limit", 20)),
                "offset": int(data.get("offset", 0)),
            }
        except TypeError, ValueError:
            raise serializers.ValidationError(
                {"error": "limit and offset must be integers."}
            )


class FeedQuerySerializer(PostPaginationQuerySerializer):
    def to_internal_value(self, data):
        attrs = super().to_internal_value(data)
        attrs["sort"] = data.get("sort", "hot")
        if attrs["sort"] not in SORT_CHOICES:
            raise serializers.ValidationError(
                {"error": "sort must be one of: hot, top, new."}
            )
        if not 1 <= attrs["limit"] <= FEED_MAX_LIMIT:
            raise serializers.ValidationError(
                {"error": f"limit must be between 1 and {FEED_MAX_LIMIT}."}
            )
        if attrs["offset"] < 0:
            raise serializers.ValidationError({"error": "offset must be >= 0."})
        return attrs


class PostSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    author = serializers.UUIDField(read_only=True)
    author_username = serializers.CharField(read_only=True, allow_null=True)
    media = serializers.CharField(read_only=True)
    parent = serializers.IntegerField(read_only=True, allow_null=True)
    root = serializers.IntegerField(read_only=True, allow_null=True)
    path = serializers.CharField(read_only=True)
    depth = serializers.IntegerField(read_only=True)
    title = serializers.CharField(read_only=True, allow_blank=True)
    body = serializers.CharField(read_only=True, allow_blank=True)
    is_deleted = serializers.BooleanField(read_only=True)
    upvotes = serializers.IntegerField(read_only=True)
    downvotes = serializers.IntegerField(read_only=True)
    score = serializers.IntegerField(read_only=True)
    hot = serializers.FloatField(read_only=True)
    my_vote = serializers.IntegerField(read_only=True, allow_null=True)
    replies_count = serializers.IntegerField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class PostPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    results = PostSerializer(many=True, read_only=True)


class CreatePostSerializer(serializers.Serializer):
    media = serializers.CharField()
    title = serializers.CharField(
        max_length=300, required=False, allow_blank=True, default=""
    )
    body = serializers.CharField(required=False, allow_blank=True, default="")


class UserMoviePostSerializer(PostSerializer):
    media_title = serializers.CharField(read_only=True)
    media_poster = serializers.CharField(read_only=True, allow_null=True)
    media_year = serializers.IntegerField(read_only=True, allow_null=True)
    tmdb_id = serializers.IntegerField(read_only=True)


class UserMoviePostsPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    results = UserMoviePostSerializer(many=True, read_only=True)


class UserMoviePostsQuerySerializer(serializers.Serializer):
    limit = serializers.IntegerField(default=10, min_value=1, max_value=100)
    offset = serializers.IntegerField(default=0, min_value=0)
    include_tv = serializers.BooleanField(default=False)


class ReplySerializer(serializers.Serializer):
    title = serializers.CharField(
        max_length=300, required=False, allow_blank=True, default=""
    )
    body = serializers.CharField(required=False, allow_blank=True, default="")


class UpdatePostSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=300, required=False, allow_blank=True)
    body = serializers.CharField(required=False, allow_blank=True)


class ErrorSerializer(serializers.Serializer):
    error = serializers.CharField()

    class Meta:
        ref_name = "PostError"
