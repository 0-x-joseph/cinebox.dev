from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.media.models import Media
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
from apps.reactions.serializers import (
    BulkMediaReactionInputSerializer,
    BulkMediaReactionResponseSerializer,
    MediaReactionStateSerializer,
    ReactionInputSerializer,
    VoteInputSerializer,
    VoteStateSerializer,
)
from apps.reactions.services import PostVoteService, ReactionService


@react_to_media_schema
@api_view(["POST", "DELETE"])
@permission_classes([IsAuthenticated])
def react_to_media(request, media_id):
    media = get_object_or_404(Media, id=media_id)

    serializer = ReactionInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    state, created = ReactionService.toggle(
        request.user, media, **serializer.validated_data
    )

    return Response(
        MediaReactionStateSerializer(state).data,
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@media_reaction_state_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_media_reactions(request, media_id):
    media = get_object_or_404(Media, id=media_id)

    state = ReactionService.get_state(request.user, media)
    return Response(MediaReactionStateSerializer(state).data)


@bulk_media_reactions_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bulk_media_reactions(request):
    serializer = BulkMediaReactionInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    results = ReactionService.get_bulk_states(request.user, **serializer.validated_data)
    return Response(BulkMediaReactionResponseSerializer({"results": results}).data)


def _get_post_or_404(post_id):
    from apps.posts.models import Post

    return get_object_or_404(Post, pk=post_id)


def _vote_state_response(request, post, action=None):
    payload = PostVoteService.get_state(request.user, post)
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
    _, action = PostVoteService.set_vote(
        request.user, post, **serializer.validated_data
    )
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
