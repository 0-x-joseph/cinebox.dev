---
type: reference
title: "API Reference: Chat, AI Gateway, and GDPR"
description: Endpoint reference for chat REST/WebSocket, Django AI gateway, direct FastAPI AI routes, GDPR exports, SSE frames, and the gateway-vs-direct auth matrix.
tags: [api, chat, websocket, ai-gateway, gdpr, sse, reference]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T23:48:54.228Z
sources:
  - id: openwiki-source-9bae5801e394745d85aede4a
    resource: repo://apps/ai/app/api/routes/analytics.py
  - id: openwiki-source-fa83d3cd5ddfecf4cca77f3e
    resource: repo://apps/ai/app/api/routes/data_transfer.py
  - id: openwiki-source-4340059ae3aeedb03a4cb82f
    resource: repo://apps/ai/app/api/routes/recommendations.py
  - id: openwiki-source-0c6475ac3178a8e65415807d
    resource: repo://apps/ai/app/core/auth.py
  - id: openwiki-source-07640f2bf2964ae3c6e47607
    resource: repo://backend/apps/ai_gateway/services/chat.py
  - id: openwiki-source-9aabeaee17d04a67b1c4feca
    resource: repo://backend/apps/ai_gateway/services/proxy.py
  - id: openwiki-source-2b84e37648dc40c7141deb6a
    resource: repo://backend/apps/ai_gateway/token.py
  - id: openwiki-source-b4f5a088702085bf2e781478
    resource: repo://backend/apps/ai_gateway/urls.py
  - id: openwiki-source-5336b6f28771ec0a92534b87
    resource: repo://backend/apps/ai_gateway/views.py
  - id: openwiki-source-038cf686e3fec5a5250a4f97
    resource: repo://backend/apps/chat/consumers.py
  - id: openwiki-source-95b448254fe546d1ba9c9ca4
    resource: repo://backend/apps/chat/middleware.py
  - id: openwiki-source-c4162a1e4c532860dc2bb7b4
    resource: repo://backend/apps/chat/routing.py
  - id: openwiki-source-94fac86a66c8be4849af2ca3
    resource: repo://backend/apps/chat/serializers.py
  - id: openwiki-source-e81e3c78fdc09b61f3cedbe4
    resource: repo://backend/apps/chat/services.py
  - id: openwiki-source-1d83b3b3ed21434cda12d7e7
    resource: repo://backend/apps/chat/urls.py
  - id: openwiki-source-6d32ba01d1d1506fed501b36
    resource: repo://backend/apps/chat/views.py
  - id: openwiki-source-938b8c71f455f109611c72e1
    resource: repo://backend/apps/gdpr/exceptions.py
  - id: openwiki-source-504b73cbcf0644cedaf61e89
    resource: repo://backend/apps/gdpr/serializers.py
  - id: openwiki-source-1685d1330867ef1d8f0797dc
    resource: repo://backend/apps/gdpr/urls.py
  - id: openwiki-source-2afd0fd08a8b88fc010382b7
    resource: repo://backend/apps/gdpr/views.py
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# API Reference: Chat, AI Gateway, and GDPR

Base: `/api/v1/` for Django. The FastAPI service is internal (`ai-api:8000`, paths `/ai/...`). User auth is the
`access-token` cookie/bearer JWT; AI service auth is `X-Internal-Auth`.

## Chat REST

Mounted at `/api/v1/chat/`; all require authentication.

| Method | Path | Body/query | Success |
|---|---|---|---|
| GET | `conversations/` | — | 200 `{count,results}` (renderer unwraps results) |
| POST | `conversations/direct/` | `{user_id}` | 201 new / 200 reused |
| POST | `conversations/group/` | `{name, member_ids:[uuid,...]}` | 201 |
| GET | `conversations/<id>/messages/` | `limit` 1–100 (default 30), `offset` ≥0 | 200 `{count,results}` |
| GET | `presence/online/` | `ids=<uuid,...>` up to 200 | 200 `{results:[{user_id,online}]}` |

Conversation payload: id, kind, name, members `[{id,username}]`, last_message, unread_count, created_at, updated_at.
Message payload: id, conversation, sender (UUID or null), sender_username, body, created_at.

Errors: 400 self-conversation/group validation/history params; 401; 403 blocked/non-participant; 404 conversation/user;
405 wrong method.

## Chat WebSocket

Routes (ASGI, not under `/api`):

| Path | Consumer |
|---|---|
| `/ws/chat/<conversation_id>/` | `ChatConsumer` |
| `/ws/presence/` | `PresenceConsumer` |

Auth: `access-token` HttpOnly cookie. Query-string `token`/`access` is rejected; close `4401` for auth failure, `4403`
non-participant, `4404` missing conversation, `1011` broadcast failure.

Client frames:

```json
{"action":"send","body":"hello","client_msg_id":"optional-id"}
{"action":"ping"}
{"action":"heartbeat"}
```

Server frames:

```json
{"type":"message","message":{"id":42,"conversation":7,"sender":"uuid","sender_username":"alice","body":"hello","created_at":"…"},"client_msg_id":"optional-id"}
{"type":"error","code":"invalid_json|invalid_frame|unknown_action|invalid_message|blocked","detail":"…"}
{"action":"pong"}
{"action":"heartbeat_ack","online":true}
{"type":"presence","event":"online|offline","user_id":"uuid"}
```

Body: stripped, nonempty, ≤2000 chars. Direct sends recheck blocks. Every receive/broadcast revalidates auth and
membership; blocked sender frames are dropped.

## Django AI gateway

Mounted at `/api/v1/ai/`. See [AI Gateway Backend](../backend/ai-gateway.md) for internals.

| Method | Path | Auth | Upstream |
|---|---|---|---|
| POST | `chat/` | User | `POST /ai/chat` (SSE) |
| POST | `interactions/` | User | `POST /ai/interactions` |
| GET | `recommend/for-you/` | User | `GET /ai/recommend/for-you` |
| POST | `recommend/by-description/` | Public | `POST /ai/recommend/by-description` |
| POST | `recommend/by-cast/` | Public | `POST /ai/recommend/by-cast` |
| POST | `recommend/by-covers/` | Public | `POST /ai/recommend/by-covers` |
| GET | `analytics/catalog/` | User | `GET /ai/analytics/catalog` |
| GET | `analytics/catalog/export/` | User | `GET /ai/analytics/catalog/export` |
| GET | `analytics/operations/` | User | `GET /ai/analytics/operations` |
| GET | `analytics/overview/` | User | `GET /ai/analytics/overview` |
| GET | `analytics/users/me/` | User | `GET /ai/analytics/users/me` |
| GET/POST/PUT/DELETE | `<path>` fallback | `AllowAny` at DRF; allowlist enforced | matching path |

Query/body validation:

- Recommendations: `limit` 1–50, `offset` ≥0; request `{tmdb_id>0, content_type? movie|tv, title?, overview?,
  genre_ids?, poster_path?, release_date?}`.
- Covers: `{items:[{tmdb_id>0, content_type?, poster_path?}]}`, 1–3 distinct.
- Interaction: `{tmdb_id>0, content_type?, action, rating_value?}`; rating only for `rate`, 0–10.
- Analytics: `content_type`, `start_year`/`end_year` 1900–2100, `min_votes` ≥0; export `format=json|csv`.
- Chat: `{message nonblank, conversation_id?: UUID}`.

Gateway chat success is `text/event-stream` with:

```text
event: conversation_id
data: {"conversation_id":"uuid"}

event: sources
data: [{"tmdb_id":27205,"content_type":"movie","title":"Inception"}]

event: message
data: {"token":"…"}
```

No `done` event is emitted by the backend.

### Gateway error/status behavior

- Validator failures (`is_valid(raise_exception=True)`) use the standard DRF envelope (400).
- `AIGatewayError` and upstream non-2xx responses return **bare** `{"detail": ...}` (not the envelope):
  - 401 unauthenticated private route
  - 404 unknown/traversal path
  - 405 wrong method (`Allow` header)
  - 429 chat rate limit (`Retry-After`)
  - 502 unreachable/non-SSE/upstream failure
- Successful upstream JSON is passed through unwrapped; cache-control is `private, no-store` for authenticated calls.
- Path traversal/encoded separators/backslashes/empty segments are rejected before forwarding.

## Direct FastAPI AI routes

Internal base: `http://ai-api:8000`; paths are not under `/api/v1`.

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/` | Public | service/status |
| GET | `/metrics` | Public/internal | Prometheus |
| GET | `/health/live`, `/health/ready`, `/ai/health` | Public | readiness |
| GET | `/ai/recommend/for-you` | Internal JWT | limit/offset |
| POST | `/ai/recommend/by-description` | Public | limit/offset |
| POST | `/ai/recommend/by-cast` | Public | limit/offset |
| POST | `/ai/recommend/by-covers` | Public | 1–3 seeds |
| POST | `/ai/chat` | Internal JWT | SSE |
| POST | `/ai/interactions` | Internal JWT | 12 actions |
| GET | `/ai/analytics/catalog` | Public | filters |
| GET | `/ai/analytics/catalog/export` | Public | json/csv |
| GET | `/ai/analytics/operations` | Public | telemetry |
| GET | `/ai/analytics/overview` | Public | overview |
| GET | `/ai/analytics/users/me` | Internal JWT | taste profile |
| GET | `/ai/data/export` | Internal JWT | 1000 rows/type; json/csv/xml |
| POST | `/ai/data/import` | Internal JWT | json/csv/xml; user override |

Internal JWT: HS256 `AI_SERVICE_SECRET`, claims `user_id`, `iat`, `exp` (60 s), header `X-Internal-Auth`. Missing/expired/
invalid → 401. Body/query `user_id` is ignored for identity.

### Gateway vs direct auth

| Capability | Django gateway | AI direct |
|---|---|---|
| by-description/cast/covers | Public | Public |
| for-you/chat/interactions | User auth | Internal JWT |
| catalog/operations/overview analytics | User auth | Public |
| users/me analytics | User auth | Internal JWT |
| data export/import | Not exposed | Internal JWT |

## GDPR exports

Mounted at `/api/v1/gdpr/`; all require authentication and are owner-scoped.

| Method | Path | Body | Success |
|---|---|---|---|
| GET | `/` | — | 200 list of export metadata |
| POST | `/` | — | 202 pending export (deduplicated) |
| GET | `/<uuid>/` | — | 200 status |
| GET | `/<uuid>/download/` | — | 200 `application/gzip` attachment |
| POST | `/<uuid>/link/` | — | 202 `{detail,expires_in}` |
| DELETE | `/<uuid>/revoke/` | — | 204 |

Export metadata: id, status (`pending|ready|failed`), size_bytes, expires_at, created_at, completed_at. Storage key and
internal errors are not exposed.

Errors:

| Status | Meaning |
|---|---|
| 202 | Download/link while pending (message only) |
| 400 | Invalid UUID/request |
| 401 | Unauthenticated |
| 403 | CSRF failure |
| 404 | Another user's/unknown export |
| 409 | Build failed or account has no email |
| 410 | Export/file expired or missing |
| 503 | Storage/queue temporarily unavailable |

Archive lifetime: `GDPR_EXPORT_TTL_HOURS` from request (default 1 h); presigned link TTL is
`min(GDPR_PRESIGNED_URL_TTL, remaining)`. Download is `personal-data-<user>-<export>.json.gz`, `Cache-Control: no-store`.
The API never returns the presigned URL.

## WebSocket/SSE interaction summary

| Surface | Protocol | Frame/event types |
|---|---|---|
| Chat REST | JSON | conversation/message objects |
| Chat WS | JSON frames | send, ping, message, error, pong |
| Presence WS | JSON frames | heartbeat, heartbeat_ack, presence online/offline |
| AI gateway chat | SSE | conversation_id, sources, message |
| AI direct chat | SSE | same |

## Related pages

- [Chat Backend](../backend/chat.md)
- [AI Gateway Backend](../backend/ai-gateway.md)
- [AI Service Route Contracts](../ai/routes-and-contracts.md)
- [Privacy and GDPR Data Exports](../workflows/privacy-and-data-exports.md)
- [API Reference: Auth, Users, and Media](api-auth-users-media.md)
- [API Reference: Social, Posts, Reactions, Preferences, and Watchlists](api-social-posts-watchlists.md)
