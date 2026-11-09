import json
import logging
import uuid

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from apps.chat.docs import (
    chat_message_schema,
    chat_receive_schema,
    presence_event_schema,
    presence_receive_schema,
)
from apps.chat.exceptions import (
    BlockedUserError,
    ConversationNotFound,
    InvalidMessageError,
    NotParticipantError,
)
from apps.chat.middleware import _get_user, extract_ws_token
from apps.chat.serializers import ChatSendFrameSerializer
from apps.chat.services import (
    ChatService,
    ConversationAccessService,
    PresenceService,
)

logger = logging.getLogger("trans")

CLOSE_UNAUTHORIZED = 4401
CLOSE_FORBIDDEN = 4403
CLOSE_NOT_FOUND = 4404

CHAT_GROUP = "chat_{conversation_id}"
PRESENCE_GROUP = "presence"


def _json_default(value):
    if isinstance(value, uuid.UUID):
        return str(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


class ChatConsumer(AsyncWebsocketConsumer):
    """
    Client frames (JSON):
      {"action": "send", "body": "...", "client_msg_id": "..." (optional)}
      {"action": "ping"}

    Server frames:
      {"type": "message", "message": {...}, "client_msg_id": ...}
      {"type": "error", "code": "...", "detail": "..."}
      {"action": "pong"}
    """

    async def connect(self):
        user = self.scope.get("user")
        if user is None or getattr(user, "is_anonymous", False):
            await self.close(code=CLOSE_UNAUTHORIZED)
            return
        try:
            conversation_id = int(self.scope["url_route"]["kwargs"]["conversation_id"])
        except KeyError, TypeError, ValueError:
            await self.close(code=CLOSE_NOT_FOUND)
            return

        try:
            conversation = await database_sync_to_async(ChatService.get_conversation)(
                conversation_id
            )
            await database_sync_to_async(ConversationAccessService.require_participant)(
                user, conversation
            )
        except ConversationNotFound:
            await self.close(code=CLOSE_NOT_FOUND)
            return
        except NotParticipantError:
            await self.close(code=CLOSE_FORBIDDEN)
            return

        self.conversation_id = conversation_id
        self.group_name = CHAT_GROUP.format(conversation_id=conversation_id)
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        group = getattr(self, "group_name", None)
        if group:
            try:
                await self.channel_layer.group_discard(group, self.channel_name)
            except Exception:
                pass

    @chat_receive_schema
    async def receive(self, text_data=None, bytes_data=None):
        if not await self.require_current_authentication():
            return
        if not await self.require_current_membership():
            return
        try:
            payload = json.loads(text_data or "")
        except TypeError, ValueError:
            await self._send_error("invalid_json", "Frame must be JSON.")
            return
        if not isinstance(payload, dict):
            await self._send_error("invalid_frame", "Frame must be a JSON object.")
            return

        serializer = ChatSendFrameSerializer(data=payload)
        if not serializer.is_valid():
            await self._send_error(
                serializer.errors["code"], serializer.errors["detail"]
            )
            return
        payload = serializer.validated_data
        action = payload["action"]
        if action == "ping":
            await self.send_json({"action": "pong"})
            return

        user = self.scope.get("user")
        try:
            message = await database_sync_to_async(ChatService.send_message)(
                user, self.conversation_id, payload.get("body", "")
            )
        except NotParticipantError:
            await self.close(code=CLOSE_FORBIDDEN)
            return
        except ConversationNotFound:
            await self.close(code=CLOSE_NOT_FOUND)
            return
        except BlockedUserError as e:
            await self._send_error("blocked", str(e))
            return
        except InvalidMessageError as e:
            await self._send_error("invalid_message", str(e))
            return

        try:
            await self.channel_layer.group_send(
                self.group_name,
                {
                    "type": "chat.message",
                    "message": message,
                    "client_msg_id": payload.get("client_msg_id"),
                },
            )
        except Exception:
            logger.exception(
                "Chat broadcast failed", extra={"conversation_id": self.conversation_id}
            )
            await self.close(code=1011)

    @chat_message_schema
    async def chat_message(self, event):
        if not await self.require_current_authentication():
            return
        if not await self.require_current_membership():
            return
        user = self.scope.get("user")
        if await database_sync_to_async(ConversationAccessService.is_blocked)(
            user, event["message"]["sender"]
        ):
            return
        frame = {"type": "message", "message": event["message"]}
        if user is not None and str(user.id) == str(event["message"]["sender"]):
            frame["client_msg_id"] = event.get("client_msg_id")
        await self.send_json(frame)

    async def require_current_membership(self):
        try:
            await database_sync_to_async(ConversationAccessService.require_access)(
                self.scope.get("user"), self.conversation_id
            )
        except ConversationNotFound:
            await self.close(code=CLOSE_NOT_FOUND)
            return False
        except NotParticipantError:
            await self.close(code=CLOSE_FORBIDDEN)
            return False
        return True

    async def require_current_authentication(self):
        if getattr(self, "authentication_revoked", False):
            return False
        user = await _get_user(extract_ws_token(self.scope))
        if user is None:
            self.authentication_revoked = True
            await self.close(code=CLOSE_UNAUTHORIZED)
            return False
        self.scope["user"] = user
        return True

    async def send_json(self, data):
        await self.send(text_data=json.dumps(data, default=_json_default))

    async def _send_error(self, code, detail):
        await self.send_json({"type": "error", "code": code, "detail": detail})


class PresenceConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if user is None or getattr(user, "is_anonymous", False):
            await self.close(code=CLOSE_UNAUTHORIZED)
            return
        await self.channel_layer.group_add(PRESENCE_GROUP, self.channel_name)
        self.presence_user = user
        await self.accept()
        became_online = await database_sync_to_async(PresenceService.connect)(
            user, self.channel_name
        )
        if became_online:
            await self.channel_layer.group_send(
                PRESENCE_GROUP,
                {
                    "type": "presence.event",
                    "event": "online",
                    "user_id": str(user.id),
                },
            )

    async def disconnect(self, code):
        user = getattr(self, "presence_user", None)
        if user is None:
            return
        try:
            await self.channel_layer.group_discard(PRESENCE_GROUP, self.channel_name)
        except Exception:
            pass
        if user is not None and not getattr(user, "is_anonymous", False):
            became_offline = await database_sync_to_async(PresenceService.disconnect)(
                user, self.channel_name
            )
            if became_offline:
                try:
                    await self.channel_layer.group_send(
                        PRESENCE_GROUP,
                        {
                            "type": "presence.event",
                            "event": "offline",
                            "user_id": str(user.id),
                        },
                    )
                except Exception:
                    pass

    @presence_receive_schema
    async def receive(self, text_data=None, bytes_data=None):
        if not await self.require_current_authentication():
            return
        try:
            payload = json.loads(text_data or "")
        except TypeError, ValueError:
            return
        if not isinstance(payload, dict) or payload.get("action") != "heartbeat":
            return
        online = await database_sync_to_async(PresenceService.heartbeat)(
            self.scope.get("user"), self.channel_name
        )
        await self.send(
            text_data=json.dumps(
                {"action": "heartbeat_ack", "online": online}, default=_json_default
            )
        )

    @presence_event_schema
    async def presence_event(self, event):
        if not await self.require_current_authentication():
            return
        await self.send(
            text_data=json.dumps(
                {
                    "type": "presence",
                    "event": event["event"],
                    "user_id": event["user_id"],
                },
                default=_json_default,
            )
        )

    async def require_current_authentication(self):
        if getattr(self, "authentication_revoked", False):
            return False
        user = await _get_user(extract_ws_token(self.scope))
        if user is None:
            self.authentication_revoked = True
            await self.close(code=CLOSE_UNAUTHORIZED)
            return False
        self.scope["user"] = user
        return True
