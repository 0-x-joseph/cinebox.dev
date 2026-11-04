from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema

from apps.posts.common import (
    FORBIDDEN,
    LIMIT_PARAM,
    MEDIA_ID_PARAM,
    NOT_FOUND,
    OFFSET_PARAM,
    POST_ID_PARAM,
    SORT_PARAM,
    UNAUTHORIZED,
    VALIDATION_ERROR,
)
from apps.posts.serializers import (
    CreatePostSerializer,
    ErrorSerializer,
    PostPageSerializer,
    PostSerializer,
    ReplySerializer,
    UpdatePostSerializer,
    UserMoviePostsPageSerializer,
    UserMoviePostsQuerySerializer,
)

TAGS = ["Posts"]


create_post_schema = extend_schema(
    tags=TAGS,
    summary="Create a top-level post on a media",
    description=(
        "Top-level posts require a title. Placement in a thread comes only "
        "from tree metadata (parent/root/path/depth); ranking is derived "
        "from votes (score = upvotes - downvotes)."
    ),
    request=CreatePostSerializer,
    responses={
        201: PostSerializer,
        400: OpenApiResponse(ErrorSerializer, description="Invalid post data."),
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

reply_schema = extend_schema(
    tags=TAGS,
    summary="Reply to a post",
    description=(
        "Replies inherit the parent's media. Replies require a body. "
        "Max reply depth is 10."
    ),
    parameters=[POST_ID_PARAM],
    request=ReplySerializer,
    responses={
        201: PostSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

post_detail_schema = extend_schema(
    tags=TAGS,
    summary="Get a post with its vote metadata",
    description="Returns the post plus upvotes, downvotes, score, hot and my_vote.",
    parameters=[POST_ID_PARAM],
    responses={
        200: PostSerializer,
        404: NOT_FOUND,
    },
)

update_post_schema = extend_schema(
    tags=TAGS,
    summary="Edit a post (author only)",
    parameters=[POST_ID_PARAM],
    request=UpdatePostSerializer,
    responses={
        200: PostSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

delete_post_schema = extend_schema(
    tags=TAGS,
    summary="Soft-delete a post (author only)",
    description="Clears title/body but keeps the node so children stay attached.",
    parameters=[POST_ID_PARAM],
    responses={
        200: PostSerializer,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

thread_schema = extend_schema(
    tags=TAGS,
    summary="Get a whole thread as a flat path-ordered list",
    description=(
        "Returns the root post plus all descendants ordered by path. "
        "Each item carries depth/parent so clients can rebuild the tree."
    ),
    parameters=[POST_ID_PARAM],
    responses={
        200: PostSerializer(many=True),
        404: NOT_FOUND,
    },
)

feed_schema = extend_schema(
    tags=TAGS,
    summary="Ranked feed of top-level posts for a media",
    description=(
        "sort=hot uses log10(max(|score|,1))*sign(score) + epoch/45000; "
        "sort=top orders by score desc; sort=new orders by newest first."
    ),
    parameters=[MEDIA_ID_PARAM, SORT_PARAM, LIMIT_PARAM, OFFSET_PARAM],
    responses={
        200: PostPageSerializer,
        400: VALIDATION_ERROR,
        404: NOT_FOUND,
    },
)

my_posts_schema = extend_schema(
    tags=TAGS,
    summary="List the authenticated user's posts (newest first)",
    parameters=[
        OpenApiParameter(
            "limit",
            int,
            OpenApiParameter.QUERY,
            default=20,
            description="Results per page; zero uses 20, otherwise clamped to 1–100.",
        ),
        OpenApiParameter(
            "offset",
            int,
            OpenApiParameter.QUERY,
            default=0,
            description="Number of results to skip; negative values use zero.",
        ),
    ],
    responses={
        200: PostPageSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
    },
)

user_movie_posts_schema = extend_schema(
    tags=TAGS,
    summary="List a user's movie comments, newest first",
    description=(
        "Includes top-level posts and replies on movies, excluding deleted posts. "
        "Set include_tv=true to include TV posts and replies as well (default false). "
        "Each result adds media_title, media_poster, media_year "
        "(null when unknown), and tmdb_id. Public profiles allow anonymous reads; "
        "private profiles are owner-only and blocks in either direction deny access."
    ),
    parameters=[
        OpenApiParameter("username", str, OpenApiParameter.PATH),
        UserMoviePostsQuerySerializer,
    ],
    responses={
        200: UserMoviePostsPageSerializer,
        400: VALIDATION_ERROR,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)
