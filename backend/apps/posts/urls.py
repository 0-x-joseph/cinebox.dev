from django.urls import path

from apps.posts import views

app_name = "posts"

urlpatterns = [
    path("", views.create_post_view, name="create-post"),
    path("me/", views.my_posts_view, name="my-posts"),
    path("<int:post_id>/", views.post_detail_view, name="detail"),
    path("<int:post_id>/edit/", views.update_post_view, name="update"),
    path("<int:post_id>/delete/", views.delete_post_view, name="delete"),
    path("<int:post_id>/reply/", views.reply_view, name="reply"),
    path("<int:post_id>/thread/", views.thread_view, name="thread"),
    path("media/<str:media_id>/feed/", views.feed_view, name="feed"),
    path(
        "user/<str:username>/movies/",
        views.user_movie_posts_view,
        name="user-movie-posts",
    ),
]
