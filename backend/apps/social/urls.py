from django.urls import path

from apps.social.views import block, follow

urlpatterns = [
    # Follow
    path("toggle-follow/<str:user_id>/", follow.toggle_follow, name="toggle-follow"),
    path("followers/<str:username>/", follow.follower_list, name="follower-list"),
    path("followings/<str:username>/", follow.following_list, name="following-list"),
    path(
        "followers/<str:username>/count/",
        follow.followers_count,
        name="follwers-count",
    ),
    path(
        "following/<str:username>/count/",
        follow.following_count,
        name="following-count",
    ),
    # Block
    path("blocks/", block.block_user_view, name="block-user"),
    path("blocks/<uuid:user_id>/", block.unblock_user_view, name="unblock-user"),
    path(
        "blocks/<uuid:user_id>/status/",
        block.block_status_view,
        name="block-status",
    ),
    path("blocks/list/", block.list_blocked_view, name="list-blocked"),
    path("blocks/blockers/", block.list_blockers_view, name="list-blockers"),
]
