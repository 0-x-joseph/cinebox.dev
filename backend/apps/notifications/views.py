from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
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
from apps.notifications.models import Notification
from apps.notifications.serializers import (
    NotificationReadRequestSerializer,
    NotificationSerializer,
)
from apps.notifications.services import get_user_notifications, hydrate_subjects


@notification_list_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_notifications(request):
    return _inbox_response(request)


def _inbox_response(request):
    paginator = PageNumberPagination()
    paginator.page_size = 20
    page = paginator.paginate_queryset(get_user_notifications(request.user.pk), request)
    hydrate_subjects(page)
    response = paginator.get_paginated_response(
        NotificationSerializer(page, many=True).data
    )
    response["Cache-Control"] = "private, no-store"
    return response


@notification_legacy_list_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def legacy_get_notifications(request, username):
    if username != request.user.username:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    return _inbox_response(request)


@notification_unread_count_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def unread_count(request):
    response = Response(
        {
            "unread_count": get_user_notifications(request.user.pk)
            .filter(read=False)
            .count()
        }
    )
    response["Cache-Control"] = "private, no-store"
    return response


@notification_read_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def mark_read(request, pk):
    notification = get_object_or_404(get_user_notifications(request.user.pk), pk=pk)
    Notification.objects.filter(
        pk=notification.pk, recipient=request.user, read=False
    ).update(read=True)
    return Response({"id": notification.pk, "read": True})


@notification_read_all_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def mark_all_read(request):
    updated = (
        get_user_notifications(request.user.pk).filter(read=False).update(read=True)
    )
    return Response({"updated": updated})


@notification_legacy_read_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def toggle_read(request):
    serializer = NotificationReadRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    notification = get_object_or_404(
        get_user_notifications(request.user.pk), pk=serializer.validated_data["id"]
    )
    Notification.objects.filter(
        pk=notification.pk, recipient=request.user, read=False
    ).update(read=True)
    return Response({"id": notification.pk, "read": True})
