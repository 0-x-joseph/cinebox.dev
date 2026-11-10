---
type: reference
title: API Endpoint Reference
description: Complete catalog of Django /api/v1 endpoints, WebSocket routes, operational endpoints, and the internal FastAPI AI routes, with methods, authentication, and owning modules.
tags: [api, endpoints, rest, websocket, reference]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T22:11:38.356Z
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
  - id: openwiki-source-7eefeafc7a12aa7aa947da4a
    resource: repo://backend/apps/health/urls.py
  - id: openwiki-source-e40a75bb94424c151919592f
    resource: repo://backend/apps/health/views.py
  - id: openwiki-source-032d15f3e4c6c2d2a4a42a09
    resource: repo://backend/apps/media/views.py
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
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---

# API Endpoint Reference

All public application routes are versioned under `/api/v1/`. Paths below are shown without that prefix for the Django
API. Unless noted, a path ending in `/` is mounted with a trailing slash as shown.

## Conventions

- **Authentication:** `JWTCookieAuthentication` reads the `access-token` HttpOnly cookie and also honors an
  `Authorization: Bearer <access>` header. State-changing cookie requests require `X-CSRFToken`.
- **Response envelope:** every DRF response is wrapped by `StandardJSONRenderer`:

```json
{
  "success": true,
  "status_code": 200,
  "message": "OK",
  "data": {"id": "…"},
  "errors": null,
  "meta": {
    "api_version": "v1",
    "request_id": "…",
    "timestamp": "2026-11-10T12:00:00+00:00"
  }
}
```

  On errors, `data` is `null` and the payload is under `errors`. Paginated responses move the DRF page object into
  `data` (the `results` array) and add `meta.pagination` with `count`, `next`, and `previous`.
- **Optional header:** `success_response()` and `error_response()` can set an `X-Message` header, but it is not present on
  every endpoint.
- **Pagination:** most list endpoints accept `limit`/`offset` or `page`; defaults vary by domain (usually 20).
- **Schemas:** `/api/v1/schema/` (OpenAPI JSON/YAML), `/api/v1/docs/` (Swagger UI), `/api/v1/redoc/`.
- **Admin/ops:** `/admin/` (Django admin and dj-control-room), `/metrics` (Prometheus, internal scrape only).

## Authentication and accounts

Mounted at `/api/v1/auth/`. Most endpoints are public; authenticated management calls require a valid JWT cookie.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/register/` | Public | Create an account |
| POST | `/register/verify-email/` | Public | Confirm an email key |
| POST | `/register/resend-email/` | Public | Resend the verification email |
| GET | `/account-confirm-email/<key>/` | Public | Email-link redirect handler |
| GET | `/account-confirm-email/` | Public | Verification-sent landing |
| POST | `/token/` | Public + CSRF | Password login; returns profile or MFA challenge and sets JWT cookies |
| POST | `/session/` | Django session + CSRF | Exchange an OAuth session for JWT cookies |
| POST | `/token/refresh/` | Refresh cookie + CSRF | Rotate the access token |
| POST | `/logout/` | Authenticated | Blacklist/clear the refresh token and cookies |
| POST | `/password/change/` | Authenticated | Change password (requires old password) |
| POST | `/password/reset/` | Public | Send a reset email |
| POST | `/password/reset/confirm/` | Public | Confirm reset with `uid`/`token` |
| GET | `/password/reset/confirm/<uidb64>/<token>/` | Public | Frontend redirect for reset links |
| GET | `/account/password/reset/` | Public | allauth reset landing |
| GET | `/account/password/reset/key/<uidb36>-<key>/` | Public | allauth reset key handler |
| GET, POST | `/mfa/totp/activate/` | Authenticated | Get TOTP secret/QR or confirm activation |
| POST | `/mfa/totp/deactivate/` | Authenticated | Disable TOTP |
| GET | `/mfa/status/` | Authenticated | MFA enrollment status |
| POST | `/mfa/verify/` | Ephemeral token | Complete MFA login |
| POST | `/mfa/recovery-codes/` | Authenticated | View unused recovery codes |
| POST | `/mfa/recovery-codes/regenerate/` | Authenticated | Regenerate recovery codes |
| POST | `/passkeys/register/begin/` | Authenticated | Start WebAuthn registration |
| POST | `/passkeys/register/complete/` | Authenticated | Finish registration |
| POST | `/passkeys/login/begin/` | Public | Start passkey login |
| POST | `/passkeys/login/complete/` | Public | Complete passkey login |
| GET | `/passkeys/` | Authenticated | List enrolled passkeys |
| GET, PATCH, DELETE | `/passkeys/<pk>/` | Authenticated | Read, rename, or delete a passkey |
| GET | `/social/42/login/` | Public | Start 42 OAuth |
| GET | `/social/42/login/callback/` | Public | 42 OAuth callback |
| GET | `/social/google/login/` | Public | Start Google OAuth |
| GET | `/social/google/login/callback/` | Public | Google OAuth callback |
| GET | `/social/signup/` | Public | Social signup notice |
| GET | `/social/account/email-verification-sent/` | Public | Social email-verification notice |

## Users and profiles

Mounted at `/api/v1/users/`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET, PATCH | `/me/` | Authenticated | Read/update own profile |
| POST, DELETE | `/me/avatar/` | Authenticated | Upload or remove an avatar |
| GET | `/<username>/` | Public (private profile requires auth) | Public profile; guests get 401 for private profiles |

## Media catalog

Mounted at `/api/v1/media/`; every route is public.

| Method | Path | Purpose |
|---|---|---|
| GET | `/movies/<tmdb_id>/` | Movie details with credits, videos, providers, recommendations |
| GET | `/tv/<tmdb_id>/` | TV details |
| GET | `/search/<query>/` | Combined movie/TV search |
| GET | `/search/movies/<query>/` | Movie-only search |
| GET | `/search/tv/<query>/` | TV-only search |
| GET | `/discover/movies/` | Movie discovery (filters via query string) |
| GET | `/discover/tv/` | TV discovery |
| GET | `/trending/` | Trending titles with time window |
| GET | `/genres/` | Movie/TV genre lists |

## Social graph

Mounted at `/api/v1/social/`; all routes require authentication.

| Method | Path | Purpose |
|---|---|---|
| POST | `/toggle-follow/<user_id>/` | Follow or unfollow a user |
| GET | `/followers/<username>/` | Paginated followers |
| GET | `/followings/<username>/` | Paginated following |
| GET | `/followers/<username>/count/` | Follower count |
| GET | `/following/<username>/count/` | Following count |
| POST | `/blocks/` | Block a user |
| DELETE | `/blocks/<uuid:user_id>/` | Unblock a user |
| GET | `/blocks/<uuid:user_id>/status/` | Block relationship status |
| GET | `/blocks/list/` | Users I blocked |
| GET | `/blocks/blockers/` | Users who blocked me |

## Posts and discussions

Mounted at `/api/v1/posts/`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/` | Authenticated | Create a top-level post |
| POST | `/<post_id>/reply/` | Authenticated | Reply to a post |
| GET | `/<post_id>/` | Public | Post detail |
| PATCH | `/<post_id>/edit/` | Authenticated (author) | Edit post |
| DELETE | `/<post_id>/delete/` | Authenticated (author) | Soft-delete post |
| GET | `/<post_id>/thread/` | Public | Thread with replies |
| GET | `/media/<media_id>/feed/` | Public | Media discussion feed (`sort=hot|top|new`) |
| GET | `/me/` | Authenticated | Own posts |
| GET | `/user/<username>/movies/` | Public (honors private profile/blocks) | A user's movie posts |

## Reactions and votes

Mounted at `/api/v1/reactions/`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/bulk/` | Authenticated | Bulk media reaction state |
| POST, DELETE | `/media/<media_id>/` | Authenticated | Toggle a like/dislike reaction |
| GET | `/media/<media_id>/state/` | Authenticated | Current reaction state |
| POST | `/posts/<post_id>/upvote/` | Authenticated | Upvote a post |
| POST | `/posts/<post_id>/downvote/` | Authenticated | Downvote a post |
| POST | `/posts/<post_id>/vote/` | Authenticated | Set an explicit vote |
| DELETE | `/posts/<post_id>/vote/remove/` | Authenticated | Remove a vote |
| GET | `/posts/<post_id>/vote/state/` | Public | Current vote state |

## Ratings and preferences

Mounted at `/api/v1/preferences/`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/media/<media_id>/rate/` | Authenticated | Set/update a rating on the 1.0–5.0 scale |
| DELETE | `/media/<media_id>/rate/delete/` | Authenticated | Delete a rating |
| GET | `/media/<media_id>/my-rate/` | Authenticated | Own rating for a title |
| GET | `/ratings/me/` | Authenticated | All own ratings |
| POST | `/ratings/bulk/` | Authenticated | Bulk ratings import |
| GET | `/ratings/summary/` | Authenticated | Own rating summary |
| GET | `/media/<media_id>/stats/` | Public | Aggregate rating statistics |
| GET | `/media/top-rated/` | Public | Top-rated media |

## Watchlists

Mounted at `/api/v1/watchlist/`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/public/` | Public | Public watchlist discovery |
| GET | `/trending/` | Public | Trending public lists |
| GET | `/by-media/<media_id>/` | Public | Lists containing a title |
| GET | `/mine/` | Authenticated | Own lists |
| GET, POST | `/user/<username>/` | Read public/authenticated per visibility; write authenticated | A user's visible lists; create a list for self |
| GET | `/user/<username>/public/` | Public (honors private profile/blocks) | A user's public lists |
| GET | `/user/<username>/search/` | Public | Search a user's visible lists |
| GET, PATCH, DELETE | `/<watchlist_id>/` | Read-only for visible lists; owner for write | Detail / rename / delete |
| POST | `/<watchlist_id>/set-default/` | Authenticated (owner) | Set the default list |
| GET | `/<watchlist_id>/items/` | Authenticated | List items |
| POST | `/<watchlist_id>/items/add/` | Authenticated (owner) | Add an item |
| DELETE | `/<watchlist_id>/items/<media_id>/` | Authenticated (owner) | Remove an item |
| PATCH | `/<watchlist_id>/items/<media_id>/status/` | Authenticated (owner) | Set watch status |
| POST | `/move/<media_id>/` | Authenticated | Move a title between lists |
| GET | `/<watchlist_id>/stats/` | Authenticated | List statistics |
| GET | `/<watchlist_id>/search/` | Authenticated | Search inside a list |
| GET, POST | `/toggle/<media_id>/` | Authenticated | Toggle a title in the default list |

Visibility is `public`, `followers_only`, or `private`. `WatchlistQuerySet.visible_to` returns public lists plus the
viewer's own lists, and followers-only lists when the viewer follows the owner and no block exists.

## Notifications

Mounted at `/api/v1/notifications/`; all routes require authentication.

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Paginated inbox, optionally filtered by `username` (must be self) |
| GET | `/unread-count/` | Unread count |
| POST | `/read-all/` | Mark all read |
| POST | `/<pk>/read/` | Mark one notification read |
| POST | `/toggle-read/` | Toggle read state by payload |
| GET | `/<username>/` | Legacy per-user inbox (must be self) |

## Chat

Mounted at `/api/v1/chat/`; all routes require authentication.

| Method | Path | Purpose |
|---|---|---|
| GET | `/conversations/` | List conversations |
| POST | `/conversations/direct/` | Create or reuse a direct conversation (block-checked) |
| POST | `/conversations/group/` | Create a group conversation |
| GET | `/conversations/<conversation_id>/messages/` | Message history (participant only) |
| GET | `/presence/online/` | Online users visible to the caller |

WebSocket routes (ASGI, not REST):

| Path | Consumer | Auth |
|---|---|---|
| `/ws/chat/<conversation_id>/` | `ChatConsumer` | `access-token` cookie via `JWTAuthMiddleware`; participant check on connect/send |
| `/ws/presence/` | `PresenceConsumer` | Same JWT middleware |

The handshake carries the JWT in the `access-token` cookie, never in the query string; query credentials are rejected
with close code `4401`.

## GDPR data exports

Mounted at `/api/v1/gdpr/`; all routes require authentication and are scoped to the owner.

| Method | Path | Purpose |
|---|---|---|
| GET, POST | `/` | List exports / request a new export |
| GET | `/<uuid:pk>/` | Export detail |
| GET | `/<uuid:pk>/download/` | Authenticated archive download |
| POST | `/<uuid:pk>/link/` | Email a presigned download link |
| DELETE | `/<uuid:pk>/revoke/` | Revoke and delete the export |

## AI gateway

Mounted at `/api/v1/ai/` on Django. The gateway allowlist (`AIProxyService.ENDPOINTS`) and the serializer map are the
effective contract; see [AI Gateway, Recommendations, and Chat](../workflows/ai-recommendations-and-chat.md).

| Method | Path | Django auth | Upstream AI path | Public AI route? |
|---|---|---|---|---|
| POST | `/chat/` | Authenticated | `/ai/chat` | No |
| POST | `/interactions/` | Authenticated | `/ai/interactions` | No |
| GET | `/recommend/for-you/` | Authenticated | `/ai/recommend/for-you` | No |
| POST | `/recommend/by-description/` | Public | `/ai/recommend/by-description` | Yes |
| POST | `/recommend/by-cast/` | Public | `/ai/recommend/by-cast` | Yes |
| POST | `/recommend/by-covers/` | Public | `/ai/recommend/by-covers` | Yes |
| GET | `/analytics/catalog/` | Authenticated | `/ai/analytics/catalog` | Yes upstream, but gated at Django |
| GET | `/analytics/catalog/export/` | Authenticated | `/ai/analytics/catalog/export` | Yes upstream |
| GET | `/analytics/operations/` | Authenticated | `/ai/analytics/operations` | Yes upstream |
| GET | `/analytics/overview/` | Authenticated | `/ai/analytics/overview` | Yes upstream |
| GET | `/analytics/users/me/` | Authenticated | `/ai/analytics/users/me` | No |
| GET/POST/PUT/DELETE | `/<path>/` (fallback) | `AllowAny` at DRF, but restricted by allowlist | matching allowlisted path | depends on path |

The fallback route is not an arbitrary reverse proxy: `AIProxyService.resolve` rejects unlisted paths with `404`,
traversal/encoded separators/backslashes with `404`, and wrong methods with `405`. For authenticated requests Django mints
an internal JWT; public recommendation calls are forwarded without one.

## Health, docs, and operations

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/v1/health/` | Public | Simple liveness message |
| GET | `/api/v1/health/live/` | Public | Process liveness |
| GET | `/api/v1/health/ready/` | Public | DB, cache, migrations readiness |
| GET | `/api/v1/health/detailed/` | Public | Readiness with per-check detail |
| GET | `/api/v1/schema/` | Public | OpenAPI schema |
| GET | `/api/v1/docs/` | Public | Swagger UI |
| GET | `/api/v1/redoc/` | Public | Redoc |
| GET | `/metrics` | Internal | Prometheus exposition |
| Various | `/admin/...` | Staff session | Django admin and dj-control-room panels |

## Internal FastAPI AI endpoints

These routes are called by Django (or by developers/tests) on `ai-api:8000`. Paths are not under `/api/v1`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/` | Public | Service identity/status |
| GET | `/metrics` | Public (internal) | Prometheus metrics |
| GET | `/health/live`, `/health/ready`, `/ai/health` | Public | Liveness/readiness/diagnostics |
| GET | `/ai/recommend/for-you?limit=&offset=` | `X-Internal-Auth` | Personalized hybrid recommendations |
| POST | `/ai/recommend/by-description?limit=&offset=` | Public | Similar by plot/theme |
| POST | `/ai/recommend/by-cast?limit=&offset=` | Public | Similar by cast/crew |
| POST | `/ai/recommend/by-covers?limit=&offset=` | Public | Similar by poster vectors (1–3 seeds) |
| POST | `/ai/chat` | `X-Internal-Auth` | SSE RAG chat |
| POST | `/ai/interactions` | `X-Internal-Auth` | Record one interaction |
| GET | `/ai/analytics/catalog?content_type=&start_year=&end_year=&min_votes=` | Public | Catalog analytics |
| GET | `/ai/analytics/catalog/export?format=json|csv&...` | Public | Catalog analytics export |
| GET | `/ai/analytics/operations` | Public | Operational telemetry |
| GET | `/ai/analytics/overview` | Public | Dashboard overview |
| GET | `/ai/analytics/users/me` | `X-Internal-Auth` | Personal taste profile |
| GET | `/ai/data/export?data_type=all|interactions|conversations&format=json|csv|xml` | `X-Internal-Auth` | Export the verified user's AI data |
| POST | `/ai/data/import?format=json|csv|xml` | `X-Internal-Auth` | Import user-owned AI data |

FastAPI protected routes read only the verified `user_id` claim from `X-Internal-Auth`; a `user_id` in the body or query
is ignored for identity. Errors from the AI service are returned by Django through the standard envelope for gateway-level
failures, while some upstream streaming/proxy responses retain their native shape (notably SSE and upstream JSON errors).

## Related pages

- [Django Backend Architecture](../architecture/backend.md) — URL mounting, middleware, and envelope implementation.
- [FastAPI AI Service Architecture](../architecture/ai-service.md) — AI route internals and response models.
- [Security and Authentication Model](../architecture/security.md) — permission matrix and token planes.
- [Data Model Reference](data-model.md) — models behind these endpoints.
