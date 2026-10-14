from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    inline_serializer,
)
from rest_framework import serializers

from apps.notifications.serializers import (
    NotificationReadRequestSerializer,
    NotificationSerializer,
)

TAGS = ["Notifications"]
UNAUTHORIZED = OpenApiResponse(description="Authentication is required.")
NOT_FOUND = OpenApiResponse(description="Notification not found in the caller's inbox.")

notification_list_schema = extend_schema(
    operation_id="notifications_list",
    tags=TAGS,
    summary="List my notifications",
    description=(
        "Newest first, 20 per page. Includes current actor identity "
        "and user/post/media "
        "summaries without navigation URLs. Blocked actors are excluded. "
        "Deleted posts have no title or excerpt; removed targets are unavailable."
    ),
    parameters=[
        OpenApiParameter(
            "page", type=int, description="Page number (20 items per page)."
        )
    ],
    responses={
        200: NotificationSerializer(many=True),
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

notification_legacy_list_schema = extend_schema(
    tags=TAGS,
    operation_id="notifications_legacy_list",
    deprecated=True,
    summary="List my notifications using the legacy username route",
    parameters=[
        OpenApiParameter("page", type=int, description="Page number (20 per page).")
    ],
    responses={
        200: NotificationSerializer(many=True),
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

notification_unread_count_schema = extend_schema(
    tags=TAGS,
    summary="Get my unread notification count",
    responses={
        200: inline_serializer(
            name="NotificationUnreadCount",
            fields={"unread_count": serializers.IntegerField()},
        ),
        401: UNAUTHORIZED,
    },
)

notification_read_schema = extend_schema(
    tags=TAGS,
    summary="Mark a notification read",
    description="Recipient only. Repeating the request keeps the notification read.",
    request=None,
    responses={
        200: inline_serializer(
            name="NotificationRead",
            fields={
                "id": serializers.IntegerField(),
                "read": serializers.BooleanField(),
            },
        ),
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

notification_read_all_schema = extend_schema(
    tags=TAGS,
    summary="Mark my visible inbox read",
    request=None,
    responses={
        200: inline_serializer(
            name="NotificationsReadAll", fields={"updated": serializers.IntegerField()}
        ),
        401: UNAUTHORIZED,
    },
)

notification_legacy_read_schema = extend_schema(
    tags=TAGS,
    summary="Mark read using the legacy endpoint",
    deprecated=True,
    description="Compatibility endpoint. It sets read=True and never toggles it off.",
    request=NotificationReadRequestSerializer,
    responses={
        200: inline_serializer(
            name="LegacyNotificationRead",
            fields={
                "id": serializers.IntegerField(),
                "read": serializers.BooleanField(),
            },
        ),
        400: OpenApiResponse(description="Missing or invalid notification id."),
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)
