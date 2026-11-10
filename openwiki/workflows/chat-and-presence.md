---
type: workflow
title: Chat and Presence
description: Conversation and message REST APIs, WebSocket frame protocol, participant and block authorization, message persistence and ordering, Redis-backed presence, and frontend messaging behavior.
tags: [chat, websocket, presence, redis, messaging, channels]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T22:11:38.356Z
sources:
  - id: openwiki-source-038cf686e3fec5a5250a4f97
    resource: repo://backend/apps/chat/consumers.py
  - id: openwiki-source-67ee0a0f63d3e5aedab6ab56
    resource: repo://backend/apps/chat/managers.py
  - id: openwiki-source-95b448254fe546d1ba9c9ca4
    resource: repo://backend/apps/chat/middleware.py
  - id: openwiki-source-d403a1c6c11aaa5b313c50b1
    resource: repo://backend/apps/chat/models.py
  - id: openwiki-source-94fac86a66c8be4849af2ca3
    resource: repo://backend/apps/chat/serializers.py
  - id: openwiki-source-e81e3c78fdc09b61f3cedbe4
    resource: repo://backend/apps/chat/services.py
  - id: openwiki-source-1d83b3b3ed21434cda12d7e7
    resource: repo://backend/apps/chat/urls.py
  - id: openwiki-source-6d32ba01d1d1506fed501b36
    resource: repo://backend/apps/chat/views.py
  - id: openwiki-source-d35d049f2c9cc3ba7bcd6dc6
    resource: repo://backend/core/asgi.py
  - id: openwiki-source-d92a3f9339907da814df59d3
    resource: repo://front-end/lib/messaging-api.ts
  - id: openwiki-source-d112bcd20e4607c36f11a079
    resource: repo://front-end/lib/messaging-socket.ts
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---

# Chat and Presence

User-to-user messaging lives in `apps.chat` and uses Django Channels over the same ASGI process as the REST API. The
AI chat at `/chat` is a different feature (SSE to the AI service); this page covers `/chat-user` messaging. Messages are
persisted in PostgreSQL, fanned out through `redis-channels`, and presence is a Redis set of active connection ids.

## Data model

| Model | Fields | Constraints |
|---|---|---|
| `Conversation` | `kind` (`direct`/`group`), `name` (group), `created_by` (`SET_NULL`), timestamps | Index on `updated_at`; no unique pair constraint |
| `ConversationParticipant` | `conversation`, `user`, `joined_at`, `last_read_at` | Unique `(conversation, user)`; index `(user, -joined_at)` |
| `Message` | `conversation`, nullable `sender` (`SET_NULL`), `body`, `created_at`, nullable `edited_at` | Indexes `(conversation, -created_at)` and `(conversation, -id)`; ordering `-created_at` |

Direct conversations are reused when an existing direct conversation has exactly the two participants. There is no
database constraint preventing duplicate direct pairs, so the service is the invariant owner.

## REST endpoints

All require authentication.

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/v1/chat/conversations/` | Cached list of the caller's conversations with members, last message, unread count |
| POST | `/api/v1/chat/conversations/direct/` | Body `{user_id}`; creates or reuses a direct conversation; `201` new, `200` reused |
| POST | `/api/v1/chat/conversations/group/` | Body `{name, member_ids}` (1–200 others); creator is added automatically |
| GET | `/api/v1/chat/conversations/<id>/messages/` | `limit` 1–100 (default 30), `offset` ≥0; newest first; advances read marker |
| GET | `/api/v1/chat/presence/online/?ids=<uuid,...>` | Up to 200 comma-separated UUIDs; returns `{user_id, online}` rows |

Creation rules:

- Direct: rejects self-conversation (`400`), checks blocks in both directions (`403`), locks the user pair, and reuses a
  qualifying existing conversation.
- Group: rejects empty names, empty member lists, unknown user ids, and more than 200 invitees; name is truncated to 255
  characters by the model/serializer.
- History: a non-participant gets `403`; a missing conversation gets `404`.

Unread count is computed in the participant queryset: messages in the conversation not sent by the user and created after
`last_read_at` (or a fixed 2026 floor when never read). Sending a message and fetching history both advance
`last_read_at`.

## WebSocket entry

`core/asgi.py` routes `websocket` through:

```text
AllowedHostsOriginValidator
  → JWTAuthMiddleware
    → URLRouter(
        ws/chat/<int:conversation_id>/ → ChatConsumer
        ws/presence/                  → PresenceConsumer
      )
```

`JWTAuthMiddleware`:

- Extracts the `access-token` HttpOnly cookie and validates it with SimpleJWT.
- Rejects credentials in the query string (`token`/`access`) and closes with `4401`.
- Closes unauthenticated/invalid connections with `4401`.
- Sets `scope["user"]` for the consumer.

Nginx forwards `Sec-WebSocket-Protocol`, but the middleware reads the cookie; the handshake does **not** carry a bearer
token in a subprotocol. The frontend uses a same-origin `WebSocket` and never sees the JWT.

## ChatConsumer protocol

Close codes:

| Code | Meaning |
|---|---|
| `4401` | Missing/invalid/expired authentication |
| `4403` | Authenticated but not a participant |
| `4404` | Conversation not found |
| `1011` | Group broadcast failed |

On connect the consumer parses `conversation_id`, loads the conversation, requires participant membership, joins the
group `chat_<id>`, and accepts. A failure closes with the code above.

Client → server frames:

```json
{"action": "send", "body": "hello", "client_msg_id": "optional-id"}
{"action": "ping"}
```

Server → client frames:

```json
{"type": "message", "message": {"id": 42, "conversation": 7, "sender": "uuid", "sender_username": "alice", "body": "hello", "created_at": "..."}, "client_msg_id": "optional-id"}
{"type": "error", "code": "invalid_message", "detail": "Message body must not be empty."}
{"action": "pong"}
```

Validation and behavior:

- `ChatSendFrameSerializer` accepts only `send`/`ping`; unknown actions return `unknown_action`.
- Invalid JSON → `invalid_json`; non-object JSON → `invalid_frame`.
- Body is stripped, must be non-empty, and must be at most 2000 characters (`invalid_message`).
- A direct conversation checks blocks before persisting; a block returns `blocked` and the frame is not saved.
- `ChatService.send_message` verifies membership under a row lock, creates the `Message`, advances the sender's read
  marker, updates `Conversation.updated_at`, invalidates the conversation-list cache, and returns the message payload.
- The consumer sends the message to `chat_<id>`; every connected consumer re-validates authentication and membership
  before forwarding. `client_msg_id` is echoed only to the sender's own socket (matched by sender id).
- A broadcast exception closes the socket with `1011`.
- On every receive and every broadcast, `require_current_authentication` revalidates the cookie and
  `require_current_membership` re-checks the participant row. Token revocation or removal from the conversation ends the
  stream even if the socket stays open.

## Presence

Presence is connection-count based, not heartbeat-TTL based:

- `PresenceService` stores one Redis set per user: `chat:presence:user:<uuid>:connections`, whose members are channel
  names. `PRESENCE_REDIS_URL` defaults to `REDIS_CHANNEL_URL` (the `redis-channels` instance).
- On connect, the consumer joins the `presence` group, accepts, adds its channel name, and if this is the user's first
  connection broadcasts `{type: "presence", event: "online", user_id}`.
- On disconnect it removes the channel name and, when the set becomes empty, broadcasts `offline`.
- Heartbeat: client sends `{"action": "heartbeat"}` every 25 seconds; the server re-adds the connection id and replies
  `{"action": "heartbeat_ack", "online": true/false}`. The heartbeat does **not** set or refresh a Redis TTL.
- The online REST query returns a map for up to 200 supplied UUIDs; it does not restrict the query to a caller's
  followers/conversations. The frontend only asks about members of the current conversation/list.
- `PresenceService.force_offline` exists but has no caller. There is no TTL cleanup, so an abruptly killed process can
  leave a stale connection id in the set and make that user appear online until the set is cleared.

Presence events are best-effort: if Redis is unavailable the service logs and returns `False`/empty, and the UI treats
unknown presence as neutral rather than offline.

## Frontend messaging

`/chat-user` renders `MessagingExperience`; `lib/messaging-api.ts` wraps the REST endpoints and
`lib/messaging-socket.ts` owns the WebSocket lifecycle.

- `connectMessagingSocket(path, ...)` builds `wss://` or `ws://` from the current location, opens the socket, sends a
  heartbeat every 25 seconds (`heartbeat` on `/ws/presence/`, `ping` on chat), and reconnects with exponential backoff
  from 1 s up to 15 s.
- Close codes `4403`/`4404` stop reconnection; `4401`/browser `1006` triggers a `users/me/` probe before retrying.
- `send()` returns `false` when the socket is not open; the UI keeps the draft and reports “delivery not confirmed.”
- Incoming chat frames are validated (`type`, message object, matching conversation id) and merged by message id, then
  sorted ascending for display. The thread loads older pages via `limit=30&offset=N`; live messages are appended.
- The presence socket updates a per-conversation online map; the conversation list shows an online indicator for direct
  conversations and the header shows “You’re online” only after the presence socket connects.
- Group creation uses the same REST API; the UI shows group membership and suppresses presence for groups.

## Known limitations

- No group membership management endpoints (add/remove/leave/rename/delete a group) and no conversation deletion.
- No message edit/delete endpoints despite the `edited_at` column.
- No read-receipt events or typing indicators; unread counts are derived from `last_read_at`.
- No attachments or rich media messages.
- Presence has no TTL/cleanup and an unbounded connection set per user; stale entries are possible after a hard process
  death.
- `GET /chat/presence/online/` is not relationship-scoped; any authenticated caller can probe arbitrary user UUIDs
  (capped at 200).
- The consumer revalidates auth/membership per frame, which is safe but adds a database lookup per message/broadcast.

## Related pages

- [Accounts, Profiles, and Social Graph](accounts-and-profiles.md) — block behavior and profile visibility.
- [Django Backend Architecture](../architecture/backend.md#asgi-and-websockets) — ASGI routing and middleware.
- [Security and Authentication Model](../architecture/security.md) — JWT cookie plane.
- [Data Model Reference](../reference/data-model.md) — chat constraints and indexes.
