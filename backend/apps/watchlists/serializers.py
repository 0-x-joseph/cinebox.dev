from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination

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


class WatchlistPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    next = serializers.URLField(read_only=True, allow_null=True)
    previous = serializers.URLField(read_only=True, allow_null=True)

    @classmethod
    def paginate(cls, queryset, request):
        paginator = PageNumberPagination()
        paginator.page_size = 20
        paginator.page_size_query_param = "page_size"
        paginator.max_page_size = 100
        page = paginator.paginate_queryset(queryset, request)
        return cls(
            {
                "count": paginator.page.paginator.count,
                "next": paginator.get_next_link(),
                "previous": paginator.get_previous_link(),
                "results": page,
            },
            context={"request": request},
        ).data


class PublicUserWatchlistsPageSerializer(WatchlistPageSerializer):
    results = WatchlistSerializer(many=True, read_only=True)


class WatchlistItemsPageSerializer(WatchlistPageSerializer):
    results = WatchlistItemSerializer(many=True, read_only=True)


class CreateWatchlistSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, trim_whitespace=False)
    description = serializers.CharField(
        default="", allow_blank=True, allow_null=True, trim_whitespace=False
    )
    visibility = serializers.ChoiceField(
        choices=Watchlist.Visibility.choices, default=Watchlist.Visibility.PRIVATE
    )


class UpdateWatchlistSerializer(serializers.Serializer):
    name = serializers.CharField(
        max_length=100, required=False, allow_null=True, trim_whitespace=False
    )
    description = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, trim_whitespace=False
    )
    visibility = serializers.ChoiceField(
        choices=Watchlist.Visibility.choices, required=False, allow_null=True
    )


class AddWatchlistItemSerializer(serializers.Serializer):
    media_id = serializers.CharField()
    status = serializers.ChoiceField(
        choices=WatchlistItem.Status.choices, default=WatchlistItem.Status.PLAN_TO_WATCH
    )


class UpdateWatchlistItemStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=WatchlistItem.Status.choices)


class MoveWatchlistItemSerializer(serializers.Serializer):
    from_watchlist_id = serializers.IntegerField(min_value=1)
    to_watchlist_id = serializers.IntegerField(min_value=1)


class ToggleWatchlistItemSerializer(serializers.Serializer):
    watchlist_id = serializers.IntegerField(required=False, allow_null=True)
    status = serializers.ChoiceField(
        choices=WatchlistItem.Status.choices, default=WatchlistItem.Status.PLAN_TO_WATCH
    )


class DefaultPositiveIntegerField(serializers.IntegerField):
    def to_internal_value(self, data):
        try:
            value = int(data)
        except ValueError, TypeError, OverflowError:
            return self.get_default()
        return value if value > 0 else self.get_default()


class PublicWatchlistsQuerySerializer(serializers.Serializer):
    limit = DefaultPositiveIntegerField(default=50)


class TrendingWatchlistsQuerySerializer(serializers.Serializer):
    days = DefaultPositiveIntegerField(default=7)
    limit = DefaultPositiveIntegerField(default=20)


class WatchlistItemsQuerySerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=WatchlistItem.Status.choices, required=False, allow_blank=True
    )


class SearchWatchlistsQuerySerializer(serializers.Serializer):
    q = serializers.CharField()


class AddWatchlistItemResponseSerializer(serializers.Serializer):
    item = WatchlistItemSerializer()
    created = serializers.BooleanField()


class WatchlistMediaStateSerializer(serializers.Serializer):
    in_watchlist = serializers.BooleanField()
    status = serializers.ChoiceField(
        choices=WatchlistItem.Status.choices, allow_null=True
    )
    watchlist_id = serializers.IntegerField(allow_null=True)
    item_id = serializers.IntegerField(required=False)


class ToggleWatchlistItemResponseSerializer(serializers.Serializer):
    in_watchlist = serializers.BooleanField()
    item_id = serializers.IntegerField(required=False)


class WatchlistStatsSerializer(serializers.Serializer):
    plan_to_watch = serializers.IntegerField()
    watching = serializers.IntegerField()
    completed = serializers.IntegerField()
    dropped = serializers.IntegerField()
    total = serializers.IntegerField()
