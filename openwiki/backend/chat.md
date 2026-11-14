---
type: reference
title: Chat Backend
description: Django chat models/managers, direct/group creation, access control, message persistence and unread math, WebSocket frames/close codes, presence Redis sets, signals, and known gaps.
tags: [backend, chat, websocket, presence, channels, redis]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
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
  - id: openwiki-source-4db23cc93d7606cd591fbfad
    resource: repo://backend/apps/chat/signals.py
  - id: openwiki-source-1d83b3b3ed21434cda12d7e7
    resource: repo://backend/apps/chat/urls.py
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# Chat Backend

`apps.chat` implements user-to-user messaging over REST and Django Channels. Messages persist in PostgreSQL; group
fan-out uses `redis-channels`; presence is a Redis set of active connection ids. The AI chat at `/chat` is a separate SSE
feature and is not part of this app.

## Models and managers

| Model | Fields | Constraints |
|---|---|---|
| `Conversation` | `kind` (`direct`/`group`), `name` (group), `created_by` (`SET_NULL`), `created_at`, `updated_at` | Index on `updated_at`; no unique direct-pair constraint |
| `ConversationParticipant` | `conversation`, `user`, `joined_at`, `last_read_at` | Unique `(conversation, user)`; index `(user, -joined_at)` |
| `Message` | `conversation`, nullable `sender` (`SET_NULL`), `body`, `created_at`, `edited_at` | Indexes `(conversation, -created_at)`, `(conversation, -id)`; ordering `-created_at` |

Manager behavior:

- `ConversationQuerySet.direct_between(user, other)` filters direct conversations containing both users.
- `with_last_message_id()` subqueries the newest message id; `recently_active()` orders `-updated_at`.
- `ParticipantQuerySet.with_unread_count()` counts non-own messages after `last_read_at`, or after a fixed
  `2026-01-01` floor when never read.
- `advance_read_marker(timestamp)` advances only if `last_read_at` is null or older.
- `MessageQuerySet.newest()` orders `-id` (not `-created_at`).

## REST endpoints

All require authentication (`IsAuthenticated`).

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/v1/chat/conversations/` | Cached list with members, last message, unread count |
| POST | `/api/v1/chat/conversations/direct/` | Body `{user_id}`; create/reuse a direct conversation |
| POST | `/api/v1/chat/conversations/group/` | Body `{name, member_ids}`; 1–200 other members |
| GET | `/api/v1/chat/conversations/<id>/messages/` | `limit` 1–100 default 30, `offset` ≥0; newest first |
| GET | `/api/v1/chat/presence/online/?ids=a,b` | Up to 200 comma-separated UUIDs; online flags |

### Direct conversations

`ChatService.create_direct(user, other_user)`:

1. Rejects self-conversation (`InvalidConversationError`, 400).
2. Locks the user pair with `lock_user_pair` (sorted by pk).
3. Calls `ConversationAccessService.require_unblocked`; either-direction block → `BlockedUserError` (403).
4. Searches existing direct conversations; reuses one whose participant ids exactly equal the two sorted ids.
5. Otherwise creates the conversation and bulk-creates both participant rows.

The view returns 201 when created, 200 when reused. There is no unique DB constraint on a direct pair, so the service is
the invariant owner; a race that creates two direct rows would leave the first reusable one ambiguous.

### Group conversations

`create_group(user, name, member_ids)`:

- Requires a nonempty trimmed name; stores `name[:255]`.
- Deduplicates and removes the creator from `member_ids`; requires at least one other member.
- Converts ids to UUIDs; any unknown user id raises `InvalidConversationError` with the missing ids.
- Creates the conversation and bulk-creates participants (creator first).
- There is no update/leave/remove-member API.

### History and unread

`ChatService.history(user, conversation_id, limit=30, offset=0)`:

1. `require_access` loads the conversation and checks participant membership.
2. Clamps limit to 1–100 and offset ≥0.
3. Counts all messages, then fetches `newest()[offset:offset+limit]` (id-descending).
4. Advances the caller's `last_read_at` to the newest fetched `created_at` and bumps the list cache if changed.
5. Returns message payloads (id, conversation, sender id, sender username, body, created_at) and total count.

Sending a message also advances the sender's read marker to `now`. Unread counts therefore exclude the reader's own
messages and anything at/before the marker. There is no per-message read receipt or cursor pagination.

### Message validation

`_validate_body`:

- `None` becomes `""`.
- Non-string → `InvalidMessageError`.
- Strips whitespace; empty → invalid.
- Length >2000 → invalid.

For direct conversations, send re-checks block state under the user-pair lock before the participant lock and insert.

### Presence REST

`GET /chat/presence/online/?ids=...` parses 1–200 UUIDs, deduplicates, and returns
`{"results":[{"user_id":..., "online":bool}]}`. It does not scope the query to the caller's relationships; any
authenticated user can probe arbitrary UUIDs.

## WebSocket middleware and routing

`apps/chat/routing.py`:

- `^ws/chat/(?P<conversation_id>\d+)/$` → `ChatConsumer`
- `^ws/presence/$` → `PresenceConsumer`

`apps/chat/middleware.py::JWTAuthMiddleware`:

- Reads the `access-token` HttpOnly cookie.
- Rejects query-string credentials (`token`/`access`) and logs the client/UA; closes 4401.
- Validates with SimpleJWT `AccessToken` and loads the user; missing/invalid → 4401.
- Sets `scope["user"]` and `scope["user_id"]`.

`core/asgi.py` adds `AllowedHostsOriginValidator` around the URL router. Nginx forwards `Sec-WebSocket-Protocol`, but the
middleware does not read a token from it; only the cookie is used.

## ChatConsumer frames

Close codes: `4401` unauthenticated, `4403` authenticated non-participant, `4404` conversation missing, `1011` broadcast
failure.

Connect:

1. Requires `scope["user"]`; otherwise close 4401.
2. Parses `conversation_id`; KeyError/TypeError/ValueError → 4404.
3. Loads conversation + `require_participant`; missing → 4404, non-participant → 4403.
4. Joins group `chat_<id>` and accepts.

Client → server:

```json
{"action":"send","body":"hello","client_msg_id":"optional-id"}
{"action":"ping"}
```

Server → client:

```json
{"type":"message","message":{"id":42,"conversation":7,"sender":"uuid","sender_username":"alice","body":"hello","created_at":"..."},"client_msg_id":"optional-id"}
{"type":"error","code":"invalid_message","detail":"Message body must not be empty."}
{"action":"pong"}
```

Behavior:

- Every `receive` and every `chat_message` broadcast revalidates authentication (`_get_user` on the cookie) and
  membership (`require_access`). A revoked token or removed membership closes the socket.
- Invalid JSON → `{"type":"error","code":"invalid_json"}`; non-object → `invalid_frame`.
- `ChatSendFrameSerializer` accepts `send`/`ping`; unknown action → `unknown_action`; invalid body → `invalid_message`.
- `send_message` creates the row, advances read marker, updates `Conversation.updated_at` if older, invalidates list
  caches, and returns the payload.
- The consumer group-sends `chat.message`; each consumer checks block state against the sender and drops the frame if
  blocked. `client_msg_id` is included only when the receiving user is the sender.
- Group broadcast exception → log `Chat broadcast failed`, close 1011.
- `send_json` serializes UUIDs via a default handler.

## PresenceConsumer and Redis

Presence is **connection-count** based, not TTL based:

- Key: `chat:presence:user:<user_id>:connections` (a Redis set of channel names).
- `PresenceService.connect`: `SADD`, `SCARD`; returns true only when the first connection appears.
- `PresenceService.disconnect`: `SREM`, `SCARD`; returns true only when the last disappears.
- `heartbeat`: `SADD` again and return count >0.
- Presence group: `presence`; on first/last connection, group-sends
  `{"type":"presence","event":"online"|"offline","user_id":...}`.

Frames:

```json
{"action":"heartbeat"}
{"action":"heartbeat_ack","online":true}
{"type":"presence","event":"online","user_id":"uuid"}
```

There is **no Redis TTL** and no stale-connection sweep. A hard process death can leave a channel name in the set,
showing the user online indefinitely. `PresenceService.force_offline` exists but has no caller. Redis errors log and
return false/empty; presence is best-effort.

## Signals and caches

`apps/chat/signals.py`:

- `pre_save`/`post_save`/`post_delete` on `ConversationParticipant` invalidate affected users' conversation-list
  namespaces (including the previous conversation on a move).
- `pre_delete` on `Conversation` invalidates the conversation list for its participants.
- `pre_delete` on `User` invalidates lists for conversations where the user participated, sent messages, or created the
  conversation.

`ChatService.list_conversations` caches `user:<id>:conversations` for 30 seconds via `cached_namespace`. The loader
computes members, last message, and unread counts; on a cache hit it still filters the cached rows against current
participant rows, so a removed member does not see stale conversations. The returned list is deep-copied.

## Known gaps

- No group member add/remove/leave, rename, or delete endpoints.
- No conversation deletion endpoint.
- No message edit/delete endpoint despite `edited_at`.
- No read receipts, typing indicators, or attachments.
- Presence has no TTL/cleanup and can report stale online state.
- Presence REST is not relationship-scoped (any authenticated user can query up to 200 UUIDs).
- A direct conversation pair has no DB uniqueness constraint; reuse relies on the service.
- Chat list/history unread math uses a fixed 2026 floor for never-read participants.

## Tests

`apps/chat/tests.py` is the main suite (95 test methods). It covers direct reuse/self/block, group validation, participant
access, message validation/ordering, unread counts, history pagination, presence service behavior, consumers/frames/close
codes, reauthentication, block drops, cache invalidation, and signals. Caches use LocMem and Channels uses the in-memory
layer under test settings.

## Related pages

- [Chat and Presence](../workflows/chat-and-presence.md) — user-facing behavior and frontend.
- [Social Graph Backend](social.md) — block semantics.
- [Frontend Chat and Messaging UI](../frontend/chat-messaging-ui.md) — WebSocket client/UI.
- [API Reference: Chat, AI Gateway, and GDPR](../reference/api-chat-ai-gdpr.md) — route details.
