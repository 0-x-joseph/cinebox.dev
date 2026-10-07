import uuid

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
    MessageSerializer,
    OnlineStatusSerializer,
)
from apps.chat.services import HISTORY_MAX_LIMIT, ChatService, PresenceService

User = get_user_model()


def _serialize_conversation(conv, user):
    return ConversationSerializer(ChatService.conversation_detail(conv, user)).data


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
        _serialize_conversation(conv, request.user),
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
        _serialize_conversation(conv, request.user),
        status=status.HTTP_201_CREATED,
    )


@message_history_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def message_history_view(request, conversation_id):
    try:
        limit = int(request.query_params.get("limit", 30))
        offset = int(request.query_params.get("offset", 0))
    except (TypeError, ValueError):
        return Response(
            {"error": "limit and offset must be integers."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not 1 <= limit <= HISTORY_MAX_LIMIT:
        return Response(
            {"error": f"limit must be between 1 and {HISTORY_MAX_LIMIT}."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if offset < 0:
        return Response(
            {"error": "offset must be >= 0."}, status=status.HTTP_400_BAD_REQUEST
        )
    try:
        items, total = ChatService.history(
            request.user, conversation_id, limit=limit, offset=offset
        )
    except ConversationNotFound as e:
        return Response({"error": str(e)}, status=status.HTTP_404_NOT_FOUND)
    except NotParticipantError as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    return Response({"count": total, "results": MessageSerializer(items, many=True).data})


@presence_online_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def presence_online_view(request):
    raw = (request.query_params.get("ids") or "").strip()
    if not raw:
        return Response({"results": []})
    try:
        user_ids = [uuid.UUID(p.strip()) for p in raw.split(",") if p.strip()]
    except ValueError:
        return Response(
            {"error": "ids must be a comma-separated list of user UUIDs."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if len(user_ids) > 200:
        return Response(
            {"error": "Cannot check more than 200 users at once."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    status_map = PresenceService.online_map(user_ids)
    payload = [
        {"user_id": uid, "online": status_map.get(uid, False)} for uid in user_ids
    ]
    return Response(
        {"results": OnlineStatusSerializer(payload, many=True).data}
    )
