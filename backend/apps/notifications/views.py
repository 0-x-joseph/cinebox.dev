from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.notifications.docs import (
    notification_legacy_list_schema,
    notification_legacy_read_schema,
    notification_list_schema,
    notification_read_all_schema,
    notification_read_schema,
    notification_unread_count_schema,
)
from apps.notifications.pagination import NotificationPagination
from apps.notifications.serializers import (
    NotificationReadRequestSerializer,
    NotificationReadSerializer,
    NotificationSerializer,
    NotificationsReadAllSerializer,
    NotificationUnreadCountSerializer,
)
from apps.notifications.services import NotificationService


@notification_list_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_notifications(request):
    return _inbox_response(request)


def _inbox_response(request, username=None):
    inbox = NotificationService.inbox(request.user, username=username)
    paginator = NotificationPagination()
    page = paginator.paginate_queryset(inbox, request)
    NotificationService.hydrate_subjects(page)
    response = paginator.get_paginated_response(
        NotificationSerializer(page, many=True).data
    )
    response["Cache-Control"] = "private, no-store"
    return response


@notification_legacy_list_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def legacy_get_notifications(request, username):
    return _inbox_response(request, username=username)


@notification_unread_count_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def unread_count(request):
    serializer = NotificationUnreadCountSerializer(
        {"unread_count": NotificationService.unread_count(request.user)}
    )
    response = Response(serializer.data)
    response["Cache-Control"] = "private, no-store"
    return response


@notification_read_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def mark_read(request, pk):
    notification = NotificationService.mark_read(request.user, pk)
    return Response(NotificationReadSerializer(notification).data)


@notification_read_all_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def mark_all_read(request):
    updated = NotificationService.mark_all_read(request.user)
    return Response(NotificationsReadAllSerializer({"updated": updated}).data)


@notification_legacy_read_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def toggle_read(request):
    serializer = NotificationReadRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    notification = NotificationService.mark_read(
        request.user, serializer.validated_data["id"]
    )
    return Response(NotificationReadSerializer(notification).data)
