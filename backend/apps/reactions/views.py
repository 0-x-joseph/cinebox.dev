from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from apps.media.models import Media

from .models import Reaction
from apps.reactions.docs import (
    bulk_media_reactions_schema,
    downvote_schema,
    media_reaction_state_schema,
    react_to_media_schema,
    remove_vote_schema,
    set_vote_schema,
    upvote_schema,
    vote_state_schema,
)
from apps.reactions.exceptions import InvalidVoteError
from apps.reactions.services import (
    PostVoteService,
    react,
    get_reaction_counts,
    get_user_reaction,
    get_bulk_user_reactions,
    get_bulk_reaction_counts,
)
from apps.reactions.serializers import (
    ReactionInputSerializer,
    VoteInputSerializer,
    VoteStateSerializer,
)


@react_to_media_schema
@api_view(["POST", "DELETE"])
@permission_classes([IsAuthenticated])
def react_to_media(request, media_id):
    """
    Toggle-style reaction.
    POST /api/reactions/media/<media_id>/
    DELETE /api/reactions/media/<media_id>/
    Body: {"kind": "like" | "dislike"}

    Returns the full updated state (counts + current user reaction).
    """
    media = get_object_or_404(Media, id=media_id)

    serializer = ReactionInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    kind = serializer.validated_data["kind"]

    reaction, created, changed = react(request.user, media, kind)

    counts = get_reaction_counts(media)
    user_reaction = reaction.kind if reaction else None

    return Response(
        {
            "media_id": media.id,
            "counts": {
                "like": counts.get(Reaction.Kind.LIKE, 0),
                "dislike": counts.get(Reaction.Kind.DISLIKE, 0),
            },
            "user_reaction": user_reaction,
        },
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@media_reaction_state_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_media_reactions(request, media_id):
    """
    Get reaction state for a media for the current user.
    GET /api/reactions/media/<media_id>/
    """
    media = get_object_or_404(Media, id=media_id)

    counts = get_reaction_counts(media)
    user_reaction = get_user_reaction(request.user, media)

    return Response(
        {
            "media_id": media.id,
            "counts": {
                "like": counts.get(Reaction.Kind.LIKE, 0),
                "dislike": counts.get(Reaction.Kind.DISLIKE, 0),
            },
            "user_reaction": user_reaction,
        }
    )


@bulk_media_reactions_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bulk_media_reactions(request):
    """
    Get reaction state for many media at once — use this on list pages.
    POST /api/reactions/bulk/
    Body: {"media_ids": [1, 2, 3, ...]}

    Returns: {"results": [{media_id, like_count, dislike_count, user_reaction}, ...]}
    """
    media_ids = request.data.get("media_ids", [])
    if not isinstance(media_ids, list) or not media_ids:
        return Response(
            {"error": "media_ids must be a non-empty list"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if len(media_ids) > 200:
        return Response(
            {"error": "Cannot request more than 200 media at once"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        media_ids = list({str(mid) for mid in media_ids})
    except (ValueError, TypeError):
        return Response(
            {"error": "media_ids must be a list of strings"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    counts_map = get_bulk_reaction_counts(media_ids)
    user_map = get_bulk_user_reactions(request.user, media_ids)

    results = []
    for mid in media_ids:
        counts = counts_map.get(mid, {})
        results.append(
            {
                "media_id": mid,
                "like_count": counts.get(Reaction.Kind.LIKE, 0),
                "dislike_count": counts.get(Reaction.Kind.DISLIKE, 0),
                "user_reaction": user_map.get(mid),
            }
        )

    return Response({"results": results})


def _get_post_or_404(post_id):
    from apps.posts.models import Post

    return get_object_or_404(Post, pk=post_id)


def _vote_state_payload(request, post):
    counts = PostVoteService.get_counts(post)
    return {
        "post_id": post.id,
        "upvotes": counts["upvotes"],
        "downvotes": counts["downvotes"],
        "score": counts["score"],
        "user_vote": PostVoteService.get_user_vote(request.user, post),
    }


def _vote_state_response(request, post, action=None):
    payload = _vote_state_payload(request, post)
    code = status.HTTP_200_OK
    if action == "created":
        code = status.HTTP_201_CREATED
    return Response(VoteStateSerializer(payload).data, status=code)


@upvote_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def upvote_view(request, post_id):
    post = _get_post_or_404(post_id)
    _, action = PostVoteService.upvote(request.user, post)
    return _vote_state_response(request, post, action)


@downvote_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def downvote_view(request, post_id):
    post = _get_post_or_404(post_id)
    _, action = PostVoteService.downvote(request.user, post)
    return _vote_state_response(request, post, action)


@set_vote_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def set_vote_view(request, post_id):
    post = _get_post_or_404(post_id)
    serializer = VoteInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        _, action = PostVoteService.set_vote(
            request.user, post, serializer.validated_data["value"]
        )
    except InvalidVoteError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    return _vote_state_response(request, post, action)


@remove_vote_schema
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def remove_vote_view(request, post_id):
    post = _get_post_or_404(post_id)
    PostVoteService.remove_vote(request.user, post)
    return _vote_state_response(request, post)


@vote_state_schema
@api_view(["GET"])
@permission_classes([])
def vote_state_view(request, post_id):
    post = _get_post_or_404(post_id)
    return _vote_state_response(request, post)
