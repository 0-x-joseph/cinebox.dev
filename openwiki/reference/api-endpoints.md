---
type: reference
title: API Endpoint Reference
description: Cross-domain API conventions and route index, linking to the detailed auth/users/media, social/content, and chat/AI/GDPR endpoint pages.
tags: [api, endpoints, rest, websocket, reference]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-9bae5801e394745d85aede4a
    resource: repo://apps/ai/app/api/routes/analytics.py
  - id: openwiki-source-4e14da615245b5582bd80380
    resource: repo://apps/ai/app/api/routes/chat.py
  - id: openwiki-source-fa83d3cd5ddfecf4cca77f3e
    resource: repo://apps/ai/app/api/routes/data_transfer.py
  - id: openwiki-source-e072e8e4e8129b1d76a0c215
    resource: repo://apps/ai/app/api/routes/interactions.py
  - id: openwiki-source-4340059ae3aeedb03a4cb82f
    resource: repo://apps/ai/app/api/routes/recommendations.py
  - id: openwiki-source-55e52543178b89391e046016
    resource: repo://apps/ai/app/main.py
  - id: openwiki-source-9aabeaee17d04a67b1c4feca
    resource: repo://backend/apps/ai_gateway/services/proxy.py
  - id: openwiki-source-b4f5a088702085bf2e781478
    resource: repo://backend/apps/ai_gateway/urls.py
  - id: openwiki-source-5336b6f28771ec0a92534b87
    resource: repo://backend/apps/ai_gateway/views.py
  - id: openwiki-source-c88364de22de1dc700336fb1
    resource: repo://backend/apps/authentication/urls.py
  - id: openwiki-source-95b448254fe546d1ba9c9ca4
    resource: repo://backend/apps/chat/middleware.py
  - id: openwiki-source-c4162a1e4c532860dc2bb7b4
    resource: repo://backend/apps/chat/routing.py
  - id: openwiki-source-1d83b3b3ed21434cda12d7e7
    resource: repo://backend/apps/chat/urls.py
  - id: openwiki-source-2afd0fd08a8b88fc010382b7
    resource: repo://backend/apps/gdpr/views.py
  - id: openwiki-source-e71e0dfbf13125a8969c024b
    resource: repo://backend/apps/health/services.py
  - id: openwiki-source-7eefeafc7a12aa7aa947da4a
    resource: repo://backend/apps/health/urls.py
  - id: openwiki-source-e40a75bb94424c151919592f
    resource: repo://backend/apps/health/views.py
  - id: openwiki-source-032d15f3e4c6c2d2a4a42a09
    resource: repo://backend/apps/media/views.py
  - id: openwiki-source-e0ab9d54b3a0c945e536089a
    resource: repo://backend/apps/notifications/models.py
  - id: openwiki-source-c733d76f7f0369baa3d647e3
    resource: repo://backend/apps/notifications/services.py
  - id: openwiki-source-8d770df6915c4b622abcb55c
    resource: repo://backend/apps/notifications/views.py
  - id: openwiki-source-0be007e1c341e974c72f82c2
    resource: repo://backend/apps/social/views/follow.py
  - id: openwiki-source-1e3cdf6c43c5699a84df217c
    resource: repo://backend/apps/watchlists/managers.py
  - id: openwiki-source-399891f63011e52f4cdb331f
    resource: repo://backend/apps/watchlists/models.py
  - id: openwiki-source-11aa4ab3f8b71d8717a929a5
    resource: repo://backend/core/renderers.py
  - id: openwiki-source-a0923d381ba47c6090448508
    resource: repo://backend/core/urls.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# API Endpoint Reference

All Django routes are versioned under `/api/v1/`. Every DRF response uses `StandardJSONRenderer`; exceptions are noted
below. Detailed tables live on three pages:

| Domain | Page |
|---|---|
| Auth, users, media, health/docs | [API Reference: Auth, Users, and Media](api-auth-users-media.md) |
| Social, posts, reactions, preferences, watchlists | [API Reference: Social, Posts, Reactions, Preferences, and Watchlists](api-social-posts-watchlists.md) |
| Chat, AI gateway, direct AI, GDPR | [API Reference: Chat, AI Gateway, and GDPR](api-chat-ai-gdpr.md) |

## Conventions

- **Auth:** user access JWT in `access-token` HttpOnly cookie or `Authorization: Bearer`. Cookie-authenticated unsafe
  methods require `X-CSRFToken`.
- **Envelope:** `success`, `status_code`, `message`, `data`, `errors`, `meta` (`api_version`, `request_id`, `timestamp`,
  optional `pagination`).
- **Pagination:** a dict containing `count` + `results` is unwrapped to `data=results` and
  `meta.pagination={count,next,previous}`.
- **Errors:** `success=false`, `data=null`, `errors` contains the DRF error object. AI gateway `AIGatewayError` paths are
  the exception: they return bare `{"detail": ...}`.
- **Optional header:** `X-Message` is set by `success_response`/`error_response` helpers; it is not the envelope
  `message` (which is the HTTP phrase).
- **Docs:** `/api/v1/schema/`, `/api/v1/docs/`, `/api/v1/redoc/`; `/metrics` is internal.

## Route prefix index

| Prefix | Domain | Auth summary | Detail |
|---|---|---|---|
| `/api/v1/auth/` | Register/login/refresh/MFA/passkeys/OAuth | Public plus authenticated management; CSRF on cookie writes | [Auth/users/media](api-auth-users-media.md) |
| `/api/v1/users/` | Profiles/avatars; `me` includes first/last name and `has_password` | `me` auth; public profile public/private-conditioned | [Auth/users/media](api-auth-users-media.md) |
| `/api/v1/media/` | TMDB catalog/search/discover/trending/genres | Public | [Auth/users/media](api-auth-users-media.md) |
| `/api/v1/health/` | Liveness/readiness/detailed dependency checks | Public | [Auth/users/media](api-auth-users-media.md) |
| `/api/v1/social/` | Follow/block | Authenticated | [Social/content](api-social-posts-watchlists.md) |
| `/api/v1/posts/` | Posts/threads/feeds | Public reads; auth writes | [Social/content](api-social-posts-watchlists.md) |
| `/api/v1/reactions/` | Post votes/media reactions | Auth except public vote state | [Social/content](api-social-posts-watchlists.md) |
| `/api/v1/preferences/` | Ratings/stats/top | Auth writes; public stats/top | [Social/content](api-social-posts-watchlists.md) |
| `/api/v1/watchlist/` | Lists/items/visibility | Public discovery; authenticated/owner writes | [Social/content](api-social-posts-watchlists.md) |
| `/api/v1/notifications/` | Inbox/read; event types follow/upvote/downvote/reply/post_updated/post_deleted/export_link_emailed | Authenticated, self-scoped | [Social/content](api-social-posts-watchlists.md) |
| `/api/v1/chat/` | Conversations/messages/presence | Authenticated | [Chat/AI/GDPR](api-chat-ai-gdpr.md) |
| `/api/v1/ai/` | Django AI gateway | Public recommendation routes; auth elsewhere | [Chat/AI/GDPR](api-chat-ai-gdpr.md) |
| `/api/v1/gdpr/` | Data exports | Authenticated, owner-scoped | [Chat/AI/GDPR](api-chat-ai-gdpr.md) |

Health readiness/detailed checks cover the database, `redis_cache`, `redis_celery`, `redis_channels`, and AI `/ai/health`.
They are public and never cached; a degraded AI response stays 200/ready, while an unavailable required dependency returns
503. Notification payloads use the event vocabulary above; vote alerts are created per actor/target/direction, and post
edit/delete alerts are deduplicated per activity.

WebSocket routes are outside `/api/v1/`:

| Path | Auth |
|---|---|
| `/ws/chat/<conversation_id>/` | `access-token` cookie; participant |
| `/ws/presence/` | `access-token` cookie |

## Cross-domain rules worth repeating

### Public surfaces

- Media/search/discover/trending/genres.
- Health and schema/docs/redoc.
- Post detail/thread/feed and vote state; public watchlists/trending/by-media/search; rating stats/top.
- AI recommendation by-description/cast/covers.
- Auth register/login/reset/verification/social start/callback.

### Authenticated surfaces

- Social, notifications, chat, GDPR, profile `me`/avatar.
- Post/reply/edit/delete, reactions/votes, ratings writes, watchlist writes, user analytics.
- AI chat/interactions/for-you and the Django-gated analytics.

### Watchlist visibility

`public` = anyone; `followers_only` = authenticated follower with no block; `private` = owner only. The query layer
returns public + own lists, and followers-only when the follow exists and no block either way. Profile-scoped public-list
routes additionally enforce private-profile/block access.

### Chat and AI auth split

Chat REST/WS uses the user access token. AI direct calls use a 60-second HS256 `X-Internal-Auth` JWT minted by Django.
Public recommendation calls carry no internal token. Catalog/operations/overview analytics are public on the AI service
but require a user at the Django gateway.

### Gateway vs direct AI

| Capability | Django `/api/v1/ai/` | AI direct `/ai/` |
|---|---|---|
| by-description/cast/covers | Public | Public |
| for-you/chat/interactions | User auth | Internal JWT |
| catalog/operations/overview | User auth | Public |
| users/me | User auth | Internal JWT |
| data export/import | Not exposed | Internal JWT |

## Error statuses

| Status | Typical meaning |
|---|---|
| 400 | Validation/domain error |
| 401 | Missing/expired user or internal token |
| 403 | Permission/CSRF/block |
| 404 | Missing/unknown/owner mismatch |
| 409 | Conflict (duplicate block, failed export, no email) |
| 410 | Expired export/file |
| 422 | FastAPI validation / cover seed uniqueness |
| 429 | Throttle/chat/JIT rate limit, `Retry-After` |
| 502 | AI unreachable/non-SSE |
| 503 | DB/cache/TMDB/storage/AI provider unavailable |

## Related pages

- [API Reference: Auth, Users, and Media](api-auth-users-media.md)
- [API Reference: Social, Posts, Reactions, Preferences, and Watchlists](api-social-posts-watchlists.md)
- [API Reference: Chat, AI Gateway, and GDPR](api-chat-ai-gdpr.md)
- [Backend Request Lifecycle](../backend/request-lifecycle.md)
