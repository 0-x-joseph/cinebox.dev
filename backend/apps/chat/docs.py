from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from drf_spectacular_websocket.decorators import extend_ws_schema

from apps.chat.serializers import (
    ChatErrorEventSerializer,
    ChatMessageEventSerializer,
    ChatSendFrameSerializer,
    ConversationListSerializer,
    ConversationSerializer,
    CreateDirectSerializer,
    CreateGroupSerializer,
    ErrorSerializer,
    MessageHistorySerializer,
    OnlineStatusResponseSerializer,
    PresenceEventSerializer,
    PresenceHeartbeatAckSerializer,
    PresenceHeartbeatFrameSerializer,
)

TAGS = ["Chat"]


# Reusable responses
NOT_FOUND = OpenApiResponse(description="Resource not found.")
FORBIDDEN = OpenApiResponse(
    description="You do not have permission to perform this action."
)
UNAUTHORIZED = OpenApiResponse(
    description="Authentication credentials were not provided or are invalid."
)
VALIDATION_ERROR = OpenApiResponse(description="Validation error.")


# Reusable parameters
CONVERSATION_ID_PARAM = OpenApiParameter(
    name="conversation_id",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.PATH,
    description="ID of the conversation.",
)

LIMIT_PARAM = OpenApiParameter(
    name="limit",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    default=30,
    description="Max number of messages to return (1-100).",
)

OFFSET_PARAM = OpenApiParameter(
    name="offset",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    default=0,
    description="Number of messages to skip (newest first).",
)

USER_IDS_PARAM = OpenApiParameter(
    name="ids",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    required=False,
    description="Comma-separated user UUIDs, e.g. '?ids=<uuid1>,<uuid2>' (max 200).",
)


list_conversations_schema = extend_schema(
    tags=TAGS,
    summary="List my conversations",
    description="Ordered by recent activity, with last message and unread count.",
    responses={
        200: ConversationListSerializer,
        401: UNAUTHORIZED,
    },
)

create_direct_schema = extend_schema(
    tags=TAGS,
    summary="Get or create a direct conversation",
    description=(
        "Returns the existing conversation if these two users already have "
        "one. Refused when either user blocked the other."
    ),
    request=CreateDirectSerializer,
    responses={
        200: ConversationSerializer,
        201: ConversationSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

create_group_schema = extend_schema(
    tags=TAGS,
    summary="Create a group conversation",
    request=CreateGroupSerializer,
    responses={
        201: ConversationSerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        404: NOT_FOUND,
    },
)

message_history_schema = extend_schema(
    tags=TAGS,
    summary="Message history (newest first)",
    description="Reading history marks fetched messages as read.",
    parameters=[CONVERSATION_ID_PARAM, LIMIT_PARAM, OFFSET_PARAM],
    responses={
        200: MessageHistorySerializer,
        400: VALIDATION_ERROR,
        401: UNAUTHORIZED,
        403: FORBIDDEN,
        404: NOT_FOUND,
    },
)

presence_online_schema = extend_schema(
    tags=TAGS,
    summary="Online status for up to 200 users",
    parameters=[USER_IDS_PARAM],
    responses={
        200: OnlineStatusResponseSerializer,
        400: OpenApiResponse(ErrorSerializer, description="Invalid ids parameter."),
        401: UNAUTHORIZED,
    },
)


def _ws_schema(**kwargs):
    """Build an extend_ws_schema decorator (partial() would collide on `type`)."""

    def decorator(func):
        return extend_ws_schema(**kwargs)(func)

    return decorator


WS_TAGS = ["Chat - WebSocket"]

WS_HANDSHAKE = (
    "Authenticate the handshake with the `access-token` HttpOnly cookie; "
    "no subprotocol is negotiated. Tokens in the query string are rejected."
)

chat_receive_schema = _ws_schema(
    type="send",
    tags=WS_TAGS,
    summary="Send a message over the socket",
    description=(
        "Client -> server frame. `action` is `send` (with `body`) or `ping`. "
        "The persisted message is broadcast to the conversation group and "
        "echoed to the sender with the `client_msg_id` it sent. "
        "Close codes: 4401 unauthenticated, 4403 not a participant, "
        "4404 conversation not found; 1011 broadcast failure "
        "(message remains in history). " + WS_HANDSHAKE
    ),
    parameters=[CONVERSATION_ID_PARAM],
    request=ChatSendFrameSerializer,
    responses={
        200: OpenApiResponse(
            ChatMessageEventSerializer, description="Message accepted and broadcast."
        ),
        400: OpenApiResponse(
            ChatErrorEventSerializer,
            description="Frame refused (invalid_message, blocked).",
        ),
    },
)

chat_message_schema = _ws_schema(
    type="receive",
    tags=WS_TAGS,
    summary="Message pushed by the server",
    description=(
        "Server -> client frame for every message in the conversation, "
        "including the sender's own echo. Messages from users who blocked "
        "the recipient are not delivered. " + WS_HANDSHAKE
    ),
    parameters=[CONVERSATION_ID_PARAM],
    responses={200: ChatMessageEventSerializer},
)

presence_receive_schema = _ws_schema(
    type="send",
    tags=WS_TAGS,
    summary="Keep the presence entry alive",
    description=(
        "Client -> server heartbeat frame. The server answers with the "
        "caller's online state and refreshes the entry TTL (120s). " + WS_HANDSHAKE
    ),
    request=PresenceHeartbeatFrameSerializer,
    responses={200: PresenceHeartbeatAckSerializer},
)

presence_event_schema = _ws_schema(
    type="receive",
    tags=WS_TAGS,
    summary="Online/offline event pushed by the server",
    description=(
        "Server -> client frame broadcast to every presence socket when a "
        "user's first connection opens or their last one closes. " + WS_HANDSHAKE
    ),
    responses={200: PresenceEventSerializer},
)

__all__ = [
    "list_conversations_schema",
    "create_direct_schema",
    "create_group_schema",
    "message_history_schema",
    "presence_online_schema",
    "chat_receive_schema",
    "chat_message_schema",
    "presence_receive_schema",
    "presence_event_schema",
]
