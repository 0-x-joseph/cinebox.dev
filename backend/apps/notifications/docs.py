from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    inline_serializer,
)
from rest_framework import serializers

from apps.notifications.serializers import (
    NotificationReadRequestSerializer,
    NotificationReadSerializer,
    NotificationSerializer,
    NotificationsReadAllSerializer,
    NotificationUnreadCountSerializer,
)

TAGS = ["Notifications"]


def _response(name, data, meta=None):
    return inline_serializer(
        name=name,
        fields={
            "success": serializers.BooleanField(),
            "status_code": serializers.IntegerField(),
            "message": serializers.CharField(),
            "data": data,
            "errors": serializers.JSONField(allow_null=True),
            "meta": meta if meta is not None else serializers.DictField(),
        },
    )


LIST_META = inline_serializer(
    name="NotificationListMeta",
    fields={
        "api_version": serializers.CharField(),
        "request_id": serializers.CharField(),
        "timestamp": serializers.DateTimeField(),
        "pagination": inline_serializer(
            name="NotificationPagination",
            fields={
                "count": serializers.IntegerField(min_value=0),
                "next": serializers.URLField(allow_null=True),
                "previous": serializers.URLField(allow_null=True),
            },
        ),
    },
)
LIST_RESPONSE = _response(
    "NotificationListResponse", NotificationSerializer(many=True), LIST_META
)
COUNT_RESPONSE = _response(
    "NotificationUnreadCountResponse", NotificationUnreadCountSerializer()
)
READ_RESPONSE = _response("NotificationReadResponse", NotificationReadSerializer())
READ_ALL_RESPONSE = _response(
    "NotificationsReadAllResponse", NotificationsReadAllSerializer()
)
ERROR_RESPONSE = _response(
    "NotificationErrorResponse", serializers.JSONField(allow_null=True)
)
UNAUTHORIZED = OpenApiResponse(
    ERROR_RESPONSE, description="Authentication is required."
)
FORBIDDEN = OpenApiResponse(ERROR_RESPONSE, description="CSRF validation failed.")
NOT_FOUND = OpenApiResponse(
    ERROR_RESPONSE, description="Notification not found in the caller's visible inbox."
)
PAGE_NOT_FOUND = OpenApiResponse(ERROR_RESPONSE, description="Invalid or missing page.")
SERVER_ERROR = OpenApiResponse(ERROR_RESPONSE, description="Unexpected server error.")
PAGE = OpenApiParameter(
    "page",
    type={
        "oneOf": [
            {"type": "integer", "minimum": 1},
            {"type": "string", "enum": ["last"]},
        ]
    },
    description="Page number or 'last'. Defaults to 1, with 20 items per page.",
)


notification_list_schema = extend_schema(
    operation_id="notifications_list",
    tags=TAGS,
    summary="List my notifications",
    description=(
        "Newest first, 20 per page. Includes current actor identity and "
        "user/post/media/export summaries without navigation URLs. Blocked actors are "
        "excluded. Events are follow, upvote, downvote, reply, post_updated, "
        "post_deleted and export_link_emailed. New votes and direction switches "
        "notify the post/reply author once per actor, target and vote direction. "
        "Vote removal does not create an alert. Post edits/deletions notify the parent "
        "author and "
        "authors of replies beneath that post, once per action. @username text "
        "does not create a notification. Deleted posts "
        "have no title or excerpt; removed or unsupported targets are unavailable. "
        "System notifications have a null actor. export_link_emailed confirms that "
        "the email service accepted the export email, not delivery to the inbox. "
        "It is deduplicated per export. Export subjects expose only the owner's "
        "UUID, availability, status, and expiry; signed URLs and storage keys "
        "are never included. Expired or revoked exports are unavailable. "
        "The standard JSON envelope contains the notification array in data and "
        "pagination in meta.pagination. Responses are private and must not be cached."
    ),
    parameters=[PAGE],
    responses={
        200: LIST_RESPONSE,
        401: UNAUTHORIZED,
        404: PAGE_NOT_FOUND,
        500: SERVER_ERROR,
    },
)

notification_legacy_list_schema = extend_schema(
    tags=TAGS,
    operation_id="notifications_legacy_list",
    deprecated=True,
    summary="List my notifications using the legacy username route",
    description=(
        "Uses the same inbox and pagination as the canonical route. The username "
        "must match the authenticated user; another username returns 404."
    ),
    parameters=[PAGE],
    responses={
        200: LIST_RESPONSE,
        401: UNAUTHORIZED,
        404: OpenApiResponse(
            ERROR_RESPONSE, description="Username does not match or page is invalid."
        ),
        500: SERVER_ERROR,
    },
)

notification_unread_count_schema = extend_schema(
    tags=TAGS,
    summary="Get my unread notification count",
    description="Counts only the caller's visible unread notifications. Not cacheable.",
    responses={200: COUNT_RESPONSE, 401: UNAUTHORIZED, 500: SERVER_ERROR},
)

notification_read_schema = extend_schema(
    tags=TAGS,
    summary="Mark a notification read",
    description=(
        "Recipient only, excluding blocked actors. Repeating the request keeps "
        "the notification read. No request body is required."
    ),
    request=None,
    responses={
        200: READ_RESPONSE,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
        500: SERVER_ERROR,
    },
)

notification_read_all_schema = extend_schema(
    tags=TAGS,
    summary="Mark my visible inbox read",
    description=(
        "Updates only the caller's visible unread notifications. Returns the number "
        "changed; repeating the request without new notifications returns zero. "
        "No request body is required."
    ),
    request=None,
    responses={
        200: READ_ALL_RESPONSE,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        500: SERVER_ERROR,
    },
)

notification_legacy_read_schema = extend_schema(
    tags=TAGS,
    summary="Mark read using the legacy endpoint",
    deprecated=True,
    description=(
        "Requires a positive notification id in the request body. Uses the same "
        "ownership and visibility rules as the canonical read route. "
        "It sets read=True and never toggles it off."
    ),
    request=NotificationReadRequestSerializer,
    responses={
        200: READ_RESPONSE,
        400: OpenApiResponse(
            ERROR_RESPONSE, description="Missing or invalid notification id."
        ),
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
        500: SERVER_ERROR,
    },
)
