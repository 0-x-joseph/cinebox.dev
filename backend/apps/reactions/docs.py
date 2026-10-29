from drf_spectacular.utils import extend_schema

from apps.reactions.common import (
    FORBIDDEN,
    MEDIA_ID_PARAM,
    NOT_FOUND,
    POST_ID_PARAM,
    UNAUTHORIZED,
    VALIDATION_ERROR,
)
from apps.reactions.serializers import (
    BulkMediaReactionInputSerializer,
    BulkMediaReactionResponseSerializer,
    MediaReactionStateSerializer,
    ReactionInputSerializer,
    VoteInputSerializer,
    VoteStateSerializer,
)

TAGS = ["Reactions - Post Votes"]
MEDIA_TAGS = ["Reactions - Media"]


react_to_media_schema = extend_schema(
    tags=MEDIA_TAGS,
    summary="React to a media (toggle)",
    description=(
        "POST and legacy DELETE both require a kind and use toggle semantics. "
        "Repeating the current kind removes it; the other kind switches it. "
        "Either method returns 201 when creating a reaction, otherwise 200."
    ),
    parameters=[MEDIA_ID_PARAM],
    request=ReactionInputSerializer,
    responses={
        200: MediaReactionStateSerializer,
        201: MediaReactionStateSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

media_reaction_state_schema = extend_schema(
    tags=MEDIA_TAGS,
    summary="Get reaction state for a media",
    parameters=[MEDIA_ID_PARAM],
    responses={
        200: MediaReactionStateSerializer,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

bulk_media_reactions_schema = extend_schema(
    tags=MEDIA_TAGS,
    summary="Get reaction state for many media at once",
    description=(
        "Accepts 1 to 200 media IDs before deduplication. Numeric IDs are coerced "
        "to strings. Results retain first-occurrence order; unknown IDs return "
        "zero counts and no user reaction. Uses batch queries to avoid N+1."
    ),
    request=BulkMediaReactionInputSerializer,
    responses={
        200: BulkMediaReactionResponseSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
    },
)

VOTE_RESPONSES = {
    200: VoteStateSerializer,
    201: VoteStateSerializer,
    401: UNAUTHORIZED,
    403: FORBIDDEN,
    404: NOT_FOUND,
}

upvote_schema = extend_schema(
    tags=TAGS,
    summary="Upvote a post (+1)",
    description=(
        "Reddit-style toggle: upvoting twice removes the vote, "
        "upvoting a downvoted post switches it to +1."
    ),
    parameters=[POST_ID_PARAM],
    request=None,
    responses=VOTE_RESPONSES,
)

downvote_schema = extend_schema(
    tags=TAGS,
    summary="Downvote a post (-1)",
    description=(
        "Reddit-style toggle: downvoting twice removes the vote, "
        "downvoting an upvoted post switches it to -1."
    ),
    parameters=[POST_ID_PARAM],
    request=None,
    responses=VOTE_RESPONSES,
)

remove_vote_schema = extend_schema(
    tags=TAGS,
    summary="Remove the authenticated user's vote on a post",
    parameters=[POST_ID_PARAM],
    request=None,
    responses={
        200: VoteStateSerializer,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

vote_state_schema = extend_schema(
    tags=TAGS,
    summary="Get vote state for a post",
    description="Returns upvotes, downvotes, score and the caller's vote.",
    parameters=[POST_ID_PARAM],
    responses={
        200: VoteStateSerializer,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

set_vote_schema = extend_schema(
    tags=TAGS,
    summary="Set an explicit vote (+1 or -1) on a post",
    description="Same toggle semantics as upvote/downvote with an explicit value.",
    parameters=[POST_ID_PARAM],
    request=VoteInputSerializer,
    responses={
        **VOTE_RESPONSES,
        400: VALIDATION_ERROR,
    },
)
