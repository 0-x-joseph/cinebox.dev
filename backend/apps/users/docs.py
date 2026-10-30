from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    inline_serializer,
)
from rest_framework import serializers

from apps.users.serializers import (
    AvatarUploadSerializer,
    UserMeSerializer,
    UserPublicSerializer,
    UserUpdateResponseSerializer,
    UserUpdateSerializer,
)

TAGS = ["Users"]


def _response(name, data):
    return inline_serializer(
        name=name,
        fields={
            "success": serializers.BooleanField(),
            "status_code": serializers.IntegerField(),
            "message": serializers.CharField(),
            "data": data,
            "errors": serializers.JSONField(allow_null=True),
            "meta": serializers.DictField(),
        },
    )


USER_ME_RESPONSE = _response("UserMeResponse", UserMeSerializer())
USER_PUBLIC_RESPONSE = _response("UserPublicResponse", UserPublicSerializer())
USER_UPDATE_RESPONSE = _response("UserUpdateEnvelope", UserUpdateResponseSerializer())
USER_ERROR_RESPONSE = _response(
    "UserErrorResponse", serializers.JSONField(allow_null=True)
)
UNAUTHORIZED = OpenApiResponse(
    USER_ERROR_RESPONSE,
    description="Sign-in required, or supplied credentials are invalid or expired.",
)
FORBIDDEN = OpenApiResponse(USER_ERROR_RESPONSE, description="CSRF validation failed.")
VALIDATION_ERROR = OpenApiResponse(
    USER_ERROR_RESPONSE, description="Validation failed."
)
SERVER_ERROR = OpenApiResponse(
    USER_ERROR_RESPONSE, description="Unexpected server error."
)


me_get_schema = extend_schema(
    methods=["GET"],
    tags=TAGS,
    summary="Get current user profile",
    description="Returns the authenticated user's full profile.",
    responses={200: USER_ME_RESPONSE, 401: UNAUTHORIZED, 500: SERVER_ERROR},
)

me_patch_schema = extend_schema(
    methods=["PATCH"],
    tags=TAGS,
    summary="Update current user profile",
    description=(
        "Partially updates the authenticated user's editable profile fields. "
        "Read-only fields such as id, email, is_verified and the counters are ignored."
    ),
    request=UserUpdateSerializer,
    responses={
        200: USER_UPDATE_RESPONSE,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        500: SERVER_ERROR,
    },
)

avatar_upload_schema = extend_schema(
    methods=["POST"],
    tags=TAGS,
    summary="Upload the current user's avatar",
    description=(
        "POST accepts a multipart upload in the `file` field. The image is "
        "decoded and re-encoded before storage, which discards EXIF metadata "
        "(including GPS coordinates), so the stored file is not the bytes that "
        "were sent. The key is random per upload, so a replaced avatar gets a "
        "new URL and cannot be served from cache. The path uses the first half "
        "of the user's UUID and a random filename. Uploads must be JPEG, PNG, "
        "or WebP, at most 5 MB and 4096 × 4096 pixels in total. The response "
        "carries the same profile shape as GET /users/me/."
    ),
    request={"multipart/form-data": AvatarUploadSerializer},
    responses={
        200: USER_ME_RESPONSE,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        500: SERVER_ERROR,
    },
)

avatar_delete_schema = extend_schema(
    methods=["DELETE"],
    tags=TAGS,
    summary="Remove the avatar",
    description=(
        "Clears the uploaded avatar and schedules object cleanup after commit. "
        "A legacy social-login avatar URL is used when available. "
        "Returns the current user's profile even when no upload exists."
    ),
    request=None,
    responses={
        200: USER_ME_RESPONSE,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        500: SERVER_ERROR,
    },
)

get_user_schema = extend_schema(
    tags=TAGS,
    summary="Get a user profile",
    description=(
        "Public accounts are accessible without authentication. Any authenticated "
        "user can view an existing public or private account. Anonymous requests "
        "for private accounts return 401. Both account types return the same "
        "profile fields, without email or account settings. This endpoint does "
        "not grant access to protected posts or watchlists. Responses use the "
        "standard JSON envelope and must not be stored in HTTP caches."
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
        200: USER_PUBLIC_RESPONSE,
        401: UNAUTHORIZED,
        404: OpenApiResponse(
            USER_ERROR_RESPONSE, description="No account found with this username"
        ),
        500: SERVER_ERROR,
    },
)
