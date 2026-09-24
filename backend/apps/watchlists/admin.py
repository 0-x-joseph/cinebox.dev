from django.contrib import admin
from apps.watchlists.models import Watchlist, WatchlistItem


@admin.register(Watchlist)
class WatchlistAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "name", "visibility", "is_default", "created_at"]
    list_filter = ["visibility", "is_default", "created_at"]
    search_fields = ["name", "user__username"]
    raw_id_fields = ["user"]


@admin.register(WatchlistItem)
class WatchlistItemAdmin(admin.ModelAdmin):
    list_display = ["id", "watchlist", "media", "status", "added_at"]
    list_filter = ["status", "added_at"]
    search_fields = ["watchlist__name", "media__title"]
    raw_id_fields = ["watchlist", "media"]

