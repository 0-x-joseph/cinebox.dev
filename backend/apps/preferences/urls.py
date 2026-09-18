from django.urls import path

from apps.preferences import views

app_name = "preferences"

urlpatterns = [
    path(
        "media/<str:media_id>/rate/",
        views.set_rate_view,
        name="set-rate",
    ),
    path(
        "media/<str:media_id>/rate/delete/",
        views.delete_rate_view,
        name="delete-rate",
    ),
    path(
        "media/<str:media_id>/my-rate/",
        views.my_rate_for_media_view,
        name="my-rate",
    ),
    path(
        "ratings/me/",
        views.my_ratings_view,
        name="my-ratings",
    ),
    path(
        "ratings/bulk/",
        views.bulk_set_rates_view,
        name="bulk-set-rates",
    ),
    path(
        "ratings/summary/",
        views.user_summary_view,
        name="user-summary",
    ),
    path(
        "media/<str:media_id>/stats/",
        views.media_rate_stats_view,
        name="media-stats",
    ),
    path(
        "media/top-rated/",
        views.top_rated_media_view,
        name="top-rated",
    ),
]
