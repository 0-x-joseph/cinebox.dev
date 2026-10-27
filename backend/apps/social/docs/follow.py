from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema

from apps.social.serializers import (
    ErrorSerializer,
    FollowersCountSerializer,
    FollowingCountSerializer,
    FollowPageSerializer,
    FollowStatusSerializer,
)

TAGS = ["Social - Follow"]

NOT_FOUND = OpenApiResponse(ErrorSerializer, description="User not found.")
FORBIDDEN = OpenApiResponse(ErrorSerializer, description="Not allowed.")
UNAUTHORIZED = OpenApiResponse(description="Authentication required.")
VALIDATION_ERROR = OpenApiResponse(description="Invalid user UUID or follow request.")

USER_ID_PARAM = OpenApiParameter(
    name="user_id",
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description="Target user UUID.",
)

USERNAME_PARAM = OpenApiParameter(
    name="username",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.PATH,
    description="Target username.",
)

PAGE_PARAM = OpenApiParameter(
    name="page",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    required=False,
    default="1",
    description="Page number, or 'last' for the final page. Each page has 20 results.",
)

toggle_follow_schema = extend_schema(
    tags=TAGS,
    summary="Follow or unfollow a user",
    description=(
        "Toggles the relationship and returns the resulting state. Creating a "
        "follow is forbidden when either user has blocked the other. "
        "Self-follow and malformed target UUIDs are validation errors."
    ),
    parameters=[USER_ID_PARAM],
    request=None,
    responses={
        200: FollowStatusSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

follower_list_schema = extend_schema(
    tags=TAGS,
    summary="List a user's followers",
    parameters=[USERNAME_PARAM, PAGE_PARAM],
    responses={200: FollowPageSerializer, 401: UNAUTHORIZED, 404: NOT_FOUND},
)

following_list_schema = extend_schema(
    tags=TAGS,
    summary="List the users a user follows",
    parameters=[USERNAME_PARAM, PAGE_PARAM],
    responses={200: FollowPageSerializer, 401: UNAUTHORIZED, 404: NOT_FOUND},
)

followers_count_schema = extend_schema(
    tags=TAGS,
    summary="Get a user's follower count",
    parameters=[USERNAME_PARAM],
    responses={
        200: FollowersCountSerializer,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

following_count_schema = extend_schema(
    tags=TAGS,
    summary="Get how many users a user follows",
    parameters=[USERNAME_PARAM],
    responses={
        200: FollowingCountSerializer,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)
