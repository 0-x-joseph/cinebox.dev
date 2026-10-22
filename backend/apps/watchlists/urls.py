from django.urls import path

from apps.watchlists import views

app_name = "watchlists"

urlpatterns = [
    path("public/", views.public_watchlists, name="public-watchlists"),
    path("trending/", views.trending_watchlists, name="trending-watchlists"),
    path(
        "by-media/<str:media_id>/",
        views.watchlists_containing_media,
        name="watchlist-by-media",
    ),
    path("mine/", views.my_watchlists, name="my-watchlists"),
    path(
        "user/<str:username>/",
        views.user_watchlists,
        name="user-watchlists",
    ),
    path(
        "user/<str:username>/public/",
        views.user_public_watchlists,
        name="user-public-watchlists",
    ),
    path(
        "user/<str:username>/search/",
        views.search_watchlists,
        name="search-user-watchlists",
    ),
    path(
        "<int:watchlist_id>/",
        views.watchlist_detail,
        name="watchlist-detail",
    ),
    path(
        "<int:watchlist_id>/set-default/",
        views.set_default_watchlist,
        name="watchlist-set-default",
    ),
    path(
        "<int:watchlist_id>/items/",
        views.watchlist_items,
        name="watchlist-items",
    ),
    path(
        "<int:watchlist_id>/items/add/",
        views.add_item,
        name="watchlist-add-item",
    ),
    path(
        "<int:watchlist_id>/items/<str:media_id>/",
        views.remove_item,
        name="watchlist-remove-item",
    ),
    path(
        "<int:watchlist_id>/items/<str:media_id>/status/",
        views.update_item_status,
        name="watchlist-update-status",
    ),
    path(
        "move/<str:media_id>/",
        views.move_item,
        name="watchlist-move-item",
    ),
    path(
        "<int:watchlist_id>/stats/",
        views.watchlist_stats,
        name="watchlist-stats",
    ),
    path(
        "<int:watchlist_id>/search/",
        views.search_in_watchlist,
        name="watchlist-search-in-watchlist",
    ),
    path(
        "toggle/<str:media_id>/",
        views.toggle_watchlist_item,
        name="watchlist-toggle-item",
    ),
]
