from django.urls import path

from apps.media import views

urlpatterns = [
    path("movies/<int:tmdb_id>/", views.get_movie, name="get-movie"),
    path("tv/<int:tmdb_id>/", views.get_tvshow, name="get-tvshow"),
    path("search/<str:query>/", views.search, name="search"),
    path("search/movies/<str:query>/", views.search_movie, name="search-movie"),
    path("search/tv/<str:query>/", views.search_tv, name="search-tv"),
    path("discover/movies/", views.discover_movies, name="discover-movie"),
    path("discover/tv/", views.discover_tv, name="discover-tv"),
    path("trending/", views.trending, name="trending"),
    path("genres/", views.genres, name="genres"),
]
