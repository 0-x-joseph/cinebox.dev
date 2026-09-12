from django.urls import path
from apps.social.views import (
    follower_list,
    followers_count,
    following_count,
    following_list,
    toggle_follow,
)

urlpatterns = [
    path("toggle-follow/<str:user_id>/", toggle_follow, name="toggle-follow"),
    path("followers/<str:username>/", follower_list, name="follower-list"),
    path("followings/<str:username>/", following_list, name="following-list"),
    path("followers/<str:username>/count/", followers_count, name="follwers-count"),
    path("following/<str:username>/count/", following_count, name="following-count"),
]
