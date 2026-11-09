from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.chat.docs import (
    create_direct_schema,
    create_group_schema,
    list_conversations_schema,
    message_history_schema,
    presence_online_schema,
)
from apps.chat.exceptions import (
    BlockedUserError,
    ConversationNotFound,
    InvalidConversationError,
    NotParticipantError,
)
from apps.chat.serializers import (
    ConversationSerializer,
    CreateDirectSerializer,
    CreateGroupSerializer,
    MessageHistoryQuerySerializer,
    MessageSerializer,
    OnlineStatusSerializer,
    PresenceQuerySerializer,
)
from apps.chat.services import ChatService, PresenceService

User = get_user_model()


@list_conversations_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_conversations_view(request):
    items = ChatService.list_conversations(request.user)
    return Response(
        {"count": len(items), "results": ConversationSerializer(items, many=True).data}
    )


@create_direct_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_direct_view(request):
    serializer = CreateDirectSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    other = get_object_or_404(User, pk=serializer.validated_data["user_id"])
    try:
        conv, created = ChatService.create_direct(request.user, other)
    except InvalidConversationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    except BlockedUserError as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    return Response(
        ConversationSerializer(
            ChatService.conversation_detail(conv, request.user)
        ).data,
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@create_group_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_group_view(request):
    serializer = CreateGroupSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        conv = ChatService.create_group(
            request.user,
            name=serializer.validated_data["name"],
            member_ids=serializer.validated_data["member_ids"],
        )
    except InvalidConversationError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(
        ConversationSerializer(
            ChatService.conversation_detail(conv, request.user)
        ).data,
        status=status.HTTP_201_CREATED,
    )


@message_history_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def message_history_view(request, conversation_id):
    query = MessageHistoryQuerySerializer(data=request.query_params)
    if not query.is_valid():
        return Response(query.errors, status=status.HTTP_400_BAD_REQUEST)
    try:
        items, total = ChatService.history(
            request.user, conversation_id, **query.validated_data
        )
    except ConversationNotFound as e:
        return Response({"error": str(e)}, status=status.HTTP_404_NOT_FOUND)
    except NotParticipantError as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    return Response(
        {"count": total, "results": MessageSerializer(items, many=True).data}
    )


@presence_online_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def presence_online_view(request):
    query = PresenceQuerySerializer(data=request.query_params)
    if not query.is_valid():
        return Response(
            query.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )
    user_ids = query.validated_data["user_ids"]
    status_map = PresenceService.online_map(user_ids)
    payload = [
        {"user_id": uid, "online": status_map.get(uid, False)} for uid in user_ids
    ]
    return Response({"results": OnlineStatusSerializer(payload, many=True).data})
