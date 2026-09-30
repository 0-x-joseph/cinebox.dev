"""WebSocket consumers for chat and presence.

Auth is enforced by JWTAuthMiddleware (scope["user"]); consumers only
re-check it defensively. All DB/cache work goes through services, called
via database_sync_to_async so model instances never cross threads —
services return plain dicts.
"""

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
from apps.chat.middleware import WS_AUTH_SUBPROTOCOL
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


def _subprotocol(scope) -> str | None:
    offered = scope.get("subprotocols") or []
    return WS_AUTH_SUBPROTOCOL if WS_AUTH_SUBPROTOCOL in offered else None


def _json_default(value):
    """Render UUIDs (user ids) as strings in WebSocket frames."""
    if isinstance(value, uuid.UUID):
        return str(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _dumps(data) -> str:
    return json.dumps(data, default=_json_default)


class ChatConsumer(AsyncWebsocketConsumer):
    """One socket per open conversation: ws/chat/<conversation_id>/.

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
        except (KeyError, TypeError, ValueError):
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
        await self.accept(subprotocol=_subprotocol(self.scope))

    async def disconnect(self, code):
        group = getattr(self, "group_name", None)
        if group:
            try:
                await self.channel_layer.group_discard(group, self.channel_name)
            except Exception:
                pass

    @chat_receive_schema
    async def receive(self, text_data=None, bytes_data=None):
        try:
            payload = json.loads(text_data or "")
        except (TypeError, ValueError):
            await self._send_error("invalid_json", "Frame must be JSON.")
            return
        if not isinstance(payload, dict):
            await self._send_error("invalid_frame", "Frame must be a JSON object.")
            return

        action = payload.get("action", "send")
        if action == "ping":
            await self.send_json({"action": "pong"})
            return
        if action != "send":
            await self._send_error("unknown_action", f"Unknown action: {action}.")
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

        await self.channel_layer.group_send(
            self.group_name,
            {
                "type": "chat.message",
                "message": message,
                "client_msg_id": payload.get("client_msg_id"),
            },
        )

    @chat_message_schema
    async def chat_message(self, event):
        user = self.scope.get("user")
        if await database_sync_to_async(self._is_blocked)(
            user, event["message"]["sender"]
        ):
            return
        frame = {"type": "message", "message": event["message"]}
        if user is not None and str(user.id) == str(event["message"]["sender"]):
            frame["client_msg_id"] = event.get("client_msg_id")
        await self.send_json(frame)

    @staticmethod
    def _is_blocked(user, sender_id) -> bool:
        from django.contrib.auth import get_user_model

        from apps.social.services.block import BlockService

        if user is None or sender_id is None or str(user.id) == str(sender_id):
            return False
        return BlockService.is_blocked(user, get_user_model()(id=sender_id))

    async def send_json(self, data):
        await self.send(text_data=_dumps(data))

    async def _send_error(self, code, detail):
        await self.send_json({"type": "error", "code": code, "detail": detail})


class PresenceConsumer(AsyncWebsocketConsumer):
    """Online/offline tracking: ws/presence/."""

    async def connect(self):
        user = self.scope.get("user")
        if user is None or getattr(user, "is_anonymous", False):
            await self.close(code=CLOSE_UNAUTHORIZED)
            return
        await self.channel_layer.group_add(PRESENCE_GROUP, self.channel_name)
        await self.accept(subprotocol=_subprotocol(self.scope))
        became_online = await database_sync_to_async(PresenceService.connect)(user)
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
        user = self.scope.get("user")
        try:
            await self.channel_layer.group_discard(PRESENCE_GROUP, self.channel_name)
        except Exception:
            pass
        if user is not None and not getattr(user, "is_anonymous", False):
            became_offline = await database_sync_to_async(PresenceService.disconnect)(
                user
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
        try:
            payload = json.loads(text_data or "")
        except (TypeError, ValueError):
            return
        if not isinstance(payload, dict) or payload.get("action") != "heartbeat":
            return
        online = await database_sync_to_async(PresenceService.heartbeat)(
            self.scope.get("user")
        )
        await self.send(
            text_data=_dumps({"action": "heartbeat_ack", "online": online})
        )

    @presence_event_schema
    async def presence_event(self, event):
        await self.send(
            text_data=_dumps(
                {
                    "type": "presence",
                    "event": event["event"],
                    "user_id": event["user_id"],
                }
            )
        )
