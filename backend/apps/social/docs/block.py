from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema

from apps.social.serializers import (
    BlockedUserSerializer,
    BlockerUserSerializer,
    BlockSerializer,
    BlockStatusSerializer,
    CreateBlockSerializer,
    ErrorSerializer,
)

TAGS = ["Social - Blocks"]

UNAUTHORIZED = OpenApiResponse(description="Authentication required.")
NOT_FOUND = OpenApiResponse(ErrorSerializer, description="User not found.")
CONFLICT = OpenApiResponse(ErrorSerializer, description="Block already exists.")
VALIDATION_ERROR = OpenApiResponse(ErrorSerializer, description="Invalid request.")

USER_ID_PARAM = OpenApiParameter(
    name="user_id",
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    description="Target user UUID.",
)

PAGE_PARAM = OpenApiParameter(
    name="page",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    default=1,
)
PAGE_SIZE_PARAM = OpenApiParameter(
    name="page_size",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    default=20,
)


block_user_schema = extend_schema(
    tags=TAGS,
    summary="Block a user",
    description=(
        "Creates a directional block from the authenticated user to `user_id`. "
        "The reason is a private note visible only to its author. Existing follow "
        "relationships in both directions are removed."
    ),
    request=CreateBlockSerializer,
    responses={
        201: BlockSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
        409: CONFLICT,
    },
)

unblock_user_schema = extend_schema(
    tags=TAGS,
    summary="Unblock a user",
    parameters=[USER_ID_PARAM],
    responses={
        204: OpenApiResponse(description="Unblocked."),
        401: UNAUTHORIZED,
        404: OpenApiResponse(ErrorSerializer, description="Block not found."),
    },
)

list_blocked_schema = extend_schema(
    tags=TAGS,
    summary="List users I have blocked",
    parameters=[PAGE_PARAM, PAGE_SIZE_PARAM],
    responses={200: BlockedUserSerializer(many=True), 401: UNAUTHORIZED},
)

list_blockers_schema = extend_schema(
    tags=TAGS,
    summary="List users who blocked me",
    parameters=[PAGE_PARAM, PAGE_SIZE_PARAM],
    description="Returns relationship metadata without other users' private notes.",
    responses={200: BlockerUserSerializer(many=True), 401: UNAUTHORIZED},
)

block_status_schema = extend_schema(
    tags=TAGS,
    summary="Get block status with a user",
    description="Returns bidirectional and directional block flags.",
    parameters=[USER_ID_PARAM],
    responses={200: BlockStatusSerializer, 401: UNAUTHORIZED, 404: NOT_FOUND},
)
