from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)

from apps.users.serializers import UserMeSerializer, UserPublicSerializer

TAGS = ["Users"]


me_get_schema = extend_schema(
    methods=["GET"],
    tags=TAGS,
    summary="Get current user profile",
    description="Returns the authenticated user's full profile.",
    responses={200: UserMeSerializer},
)

me_patch_schema = extend_schema(
    methods=["PATCH"],
    tags=TAGS,
    summary="Update current user profile",
    description=(
        "Partially updates the authenticated user's editable profile fields. "
        "Read-only fields such as id, email, is_verified and the counters are ignored."
    ),
    request=UserMeSerializer,
    responses={
        200: OpenApiResponse(description="User updated successfully"),
        400: OpenApiResponse(description="Validation error"),
    },
)

avatar_upload_schema = extend_schema(
    methods=["POST"],
    tags=TAGS,
    summary="Upload or remove the current user's avatar",
    description=(
        "POST accepts a multipart upload in the `file` field. The image is "
        "decoded and re-encoded before storage, which discards EXIF metadata "
        "(including GPS coordinates), so the stored file is not the bytes that "
        "were sent. The key is random per upload, so a replaced avatar gets a "
        "new URL and cannot be served from cache. "
        "DELETE removes the stored object. Either way the response carries the "
        "same profile shape as GET /users/me/."
    ),
    request={
        "multipart/form-data": {
            "type": "object",
            "properties": {"file": {"type": "string", "format": "binary"}},
        }
    },
    responses={
        200: UserMeSerializer,
        400: OpenApiResponse(
            description="Not an image, unsupported format, or too large"
        ),
    },
)

avatar_delete_schema = extend_schema(
    methods=["DELETE"],
    tags=TAGS,
    summary="Remove the avatar",
    responses={200: UserMeSerializer},
)

get_user_schema = extend_schema(
    tags=TAGS,
    summary="Get a public user profile",
    description=(
        "Returns a user's public profile, including read-only created_at for "
        "the account's membership date. "
        "Private accounts respond with 204 and no body."
    ),
    parameters=[
        OpenApiParameter(
            "username",
            type=str,
            location=OpenApiParameter.PATH,
            description="Username of the account to look up",
            examples=[OpenApiExample("alice", value="alice")],
        ),
    ],
    responses={
        200: UserPublicSerializer,
        204: OpenApiResponse(description="The account is private"),
        404: OpenApiResponse(description="No account found with this username"),
    },
)
