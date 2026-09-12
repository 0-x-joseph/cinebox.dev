from django.http import Http404
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination

from apps.notifications.models import Notification
from apps.notifications.serializers import NotificationSerializer

User = get_user_model()


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_notifications(request, username):
    try:
        user = get_object_or_404(User, username=username)

        if request.user != user:
            return Response(
                {"error": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED
            )

        notifications = Notification.objects.filter(recipient=user).order_by(
            "-timestamp"
        )
        paginator = PageNumberPagination()
        paginator.page_size = 20
        result_page = paginator.paginate_queryset(notifications, request)

        if result_page:
            serializer = NotificationSerializer(result_page, many=True)
        else:
            serializer = NotificationSerializer(notifications, many=True)
        return paginator.get_paginated_response(serializer.data)
        # return Response({"results": serializer.data}, status=status.HTTP_200_OK)

    except Http404:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )

    except:
        return Response(
            {"error": "Internal Server Error - Sorry!"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def toggle_read(request):
    try:
        notification_id = request.data.get("id")
        if not notification_id:
            return Response({"error": "missing id"}, status=status.HTTP_400_BAD_REQUEST)

        notification = Notification.objects.filter(id=notification_id).first()
        if notification is None:
            return Response(
                {"error": "Notification does not exist"},
                status=status.HTTP_404_NOT_FOUND,
            )

        if request.user != notification.recipient:
            return Response(
                {"error": "Unauthorized"}, status=status.HTTP_401_UNAUTHORIZED
            )

        notification.read = not notification.read
        notification.save()
        return Response({"read": notification.read}, status=status.HTTP_200_OK)
    except:
        return Response(
            {"error": "Internal Server Error - Sorry?"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
