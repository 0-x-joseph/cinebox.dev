from rest_framework import serializers

from apps.watchlists.models import Watchlist, WatchlistItem


class WatchlistItemSerializer(serializers.ModelSerializer):
    media_title = serializers.CharField(source="media.title", read_only=True)
    media_poster = serializers.CharField(
        source="media.poster_path", read_only=True, allow_null=True
    )
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = WatchlistItem
        fields = [
            "id",
            "media",
            "media_title",
            "media_poster",
            "status",
            "status_label",
            "added_at",
            "updated_at",
        ]
        read_only_fields = ["id", "added_at", "updated_at"]


class WatchlistSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(source="user.username", read_only=True)
    item_count = serializers.IntegerField(read_only=True)
    visibility_label = serializers.CharField(
        source="get_visibility_display", read_only=True
    )

    class Meta:
        model = Watchlist
        fields = [
            "id",
            "name",
            "description",
            "visibility",
            "visibility_label",
            "owner_username",
            "item_count",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_default", "created_at", "updated_at"]


class WatchlistDetailSerializer(WatchlistSerializer):
    items = WatchlistItemSerializer(many=True, read_only=True)

    class Meta(WatchlistSerializer.Meta):
        fields = WatchlistSerializer.Meta.fields + ["items"]


class PublicUserWatchlistsPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    next = serializers.URLField(read_only=True, allow_null=True)
    previous = serializers.URLField(read_only=True, allow_null=True)
    results = WatchlistSerializer(many=True, read_only=True)
