from django.urls import path
from apps.reactions.views import (
    bulk_media_reactions,
    downvote_view,
    react_to_media,
    get_media_reactions,
    remove_vote_view,
    set_vote_view,
    upvote_view,
    vote_state_view,
)

app_name = "apps.reactions"

urlpatterns = [
    path("bulk/", bulk_media_reactions, name="bulk"),
    path("media/<str:media_id>/", react_to_media, name="react"),
    path("media/<str:media_id>/state/", get_media_reactions, name="state"),
    path("posts/<int:post_id>/upvote/", upvote_view, name="post-upvote"),
    path("posts/<int:post_id>/downvote/", downvote_view, name="post-downvote"),
    path("posts/<int:post_id>/vote/", set_vote_view, name="post-set-vote"),
    path("posts/<int:post_id>/vote/remove/", remove_vote_view, name="post-vote-remove"),
    path("posts/<int:post_id>/vote/state/", vote_state_view, name="post-vote-state"),
]
