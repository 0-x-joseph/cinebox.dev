---
type: architecture
title: Django Backend Architecture
description: Hub for the Django 6 + DRF API — runtime entrypoints, request path, app inventory, cross-cutting infrastructure, and links to backend domain/request leaves.
tags: [backend, django, drf, asgi, celery, architecture]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-6f48a0b4a499e3e0579cbf08
    resource: repo://backend/apps/ai_gateway/apps.py
  - id: openwiki-source-95b448254fe546d1ba9c9ca4
    resource: repo://backend/apps/chat/middleware.py
  - id: openwiki-source-c4162a1e4c532860dc2bb7b4
    resource: repo://backend/apps/chat/routing.py
  - id: openwiki-source-f4f6d039cc79ed50188dbb2f
    resource: repo://backend/apps/notifications/apps.py
  - id: openwiki-source-d35d049f2c9cc3ba7bcd6dc6
    resource: repo://backend/core/asgi.py
  - id: openwiki-source-c208df2f15ff8e54b2abe72f
    resource: repo://backend/core/beat.py
  - id: openwiki-source-d7e7e1ef413419b5427ff57d
    resource: repo://backend/core/cache.py
  - id: openwiki-source-b34bad3cbc1d18bebd9c7ffb
    resource: repo://backend/core/celery.py
  - id: openwiki-source-8a8e6affdd5ce819d594e1ca
    resource: repo://backend/core/logging.py
  - id: openwiki-source-608014c17b77ec6bbac0cd9e
    resource: repo://backend/core/middlewares.py
  - id: openwiki-source-11aa4ab3f8b71d8717a929a5
    resource: repo://backend/core/renderers.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-a1d6287d1de0de2f8acd517c
    resource: repo://backend/core/storage.py
  - id: openwiki-source-a0923d381ba47c6090448508
    resource: repo://backend/core/urls.py
  - id: openwiki-source-070c6307b3860e1806baf566
    resource: repo://backend/pyproject.toml
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Django Backend Architecture

`backend/` is the CineBox application API: Django 6.0.9 + Django REST Framework 3.17.2 on Python 3.14, served by Daphne
as an ASGI application. It owns identity, profiles and social graph, the TMDB media cache, posts/reactions/ratings,
watchlists, notifications, chat, GDPR exports, demo seeding, and the gateway to the AI service.

This page is the **hub**. Detailed behavior lives in:

| Area | Page |
|---|---|
| Request path, middleware, envelope, errors | [Backend Request Lifecycle](../backend/request-lifecycle.md) |
| Settings, ASGI/WSGI, Celery, cache, storage, logging | [Backend Core Runtime and Settings](../backend/core-runtime.md) |
| Users, auth, MFA, passkeys, OAuth | [Users and Authentication App Internals](../backend/users-and-auth.md) |
| TMDB/media cache/search | [Media Catalog Backend](../backend/media.md) |
| Follow/block graph | [Social Graph Backend](../backend/social.md) |
| Posts, threads, votes, reactions | [Posts and Reactions Backend](../backend/posts-and-reactions.md) |
| Ratings and watchlists | [Preferences and Watchlists Backend](../backend/preferences-and-watchlists.md) |
| Activity and notifications | [Notifications and Activity Backend](../backend/notifications-and-activity.md) |
| Chat REST/WebSocket/presence | [Chat Backend](../backend/chat.md) |
| AI proxy, internal JWT, outbox | [AI Gateway Backend](../backend/ai-gateway.md) |
| GDPR exports and demo seed ledger | [GDPR and Demo Data Backend](../backend/gdpr-and-demo-data.md) |

User-facing journeys remain in the [workflows](../workflows/index.md) section.

## Request path

```mermaid
flowchart LR
    Nginx["nginx :443"] -->|"/api/, /admin/, /ws/"| Daphne["Daphne / core.asgi"]
    Daphne -->|HTTP| MW["Middleware stack / request id, CSRF, auth, logging"]
    MW --> URL["core/urls.py /api/v1/{app}/"]
    URL --> View["DRF view"]
    View --> Service["app services"]
    Service --> ORM["Django ORM"]
    ORM --> DB[("PostgreSQL")]
    View --> Renderer["StandardJSONRenderer"]
    Renderer --> Client["Envelope JSON"]
    Daphne -->|WebSocket| WS["AllowedHostsOriginValidator / JWTAuthMiddleware"]
    WS --> Consumers["ChatConsumer / PresenceConsumer"]
```

Every DRF response passes through `StandardJSONRenderer`, which emits `success`, `status_code`, `message`, `data`,
`errors`, and `meta` (`api_version`, `request_id`, `timestamp`, optional pagination). The full transformation, pagination
unwrapping, `X-Message`, and exception handling are on [Backend Request Lifecycle](../backend/request-lifecycle.md).

## URL surface

`core/urls.py` mounts each app under `/api/v1/<prefix>/`:

| Prefix | App | Prefix | App |
|---|---|---|---|
| `users/` | users | `auth/` | authentication |
| `media/` | media | `social/` | social |
| `ai/` | ai_gateway | `notifications/` | notifications |
| `health/` | health | `watchlist/` | watchlists |
| `reactions/` | reactions | `preferences/` | preferences |
| `posts/` | posts | `chat/` | chat |
| `gdpr/` | gdpr | | |

The root also exposes Django admin and six `dj-control-room` panels, drf-spectacular schema/docs/redoc, and
`django_prometheus.urls` at `/`. Detailed route tables are in
[API Reference: Auth, Users, and Media](../reference/api-auth-users-media.md),
[API Reference: Social, Posts, Watchlists](../reference/api-social-posts-watchlists.md), and
[API Reference: Chat, AI Gateway, GDPR](../reference/api-chat-ai-gdpr.md).

## App inventory

`PROJECT_APPS` contains 15 apps. `social`, `ai_gateway`, `notifications`, `chat`, `watchlists`, and `authentication`
register signals/providers in `AppConfig.ready()`; removing those imports silently disables behavior.

| App | Responsibility | Detail |
|---|---|---|
| `users` | UUID user, profile fields, avatar upload | [Users and Auth](../backend/users-and-auth.md) |
| `authentication` | dj-rest-auth/allauth flows, JWT cookies, MFA, passkeys, OAuth, email links | [Users and Auth](../backend/users-and-auth.md) |
| `media` | TMDB client, `Media` write-once cache, search/discover/trending/genres | [Media](../backend/media.md) |
| `activity` | Append-only event log and event vocabulary | [Notifications and Activity](../backend/notifications-and-activity.md) |
| `social` | Follow/Block graph, counters, lists | [Social](../backend/social.md) |
| `ai_gateway` | `/api/v1/ai/*` proxy/SSE relay, internal JWT, `Interaction` outbox | [AI Gateway](../backend/ai-gateway.md) |
| `notifications` | Notification inbox, signals, read state, retention | [Notifications and Activity](../backend/notifications-and-activity.md) |
| `health` | Liveness/readiness/detailed dependency probes, OpenAPI schemas | [Core Runtime](../backend/core-runtime.md) |
| `watchlists` | Lists/items, visibility, default list, cached stats | [Preferences and Watchlists](../backend/preferences-and-watchlists.md) |
| `reactions` | Media reactions, post votes | [Posts and Reactions](../backend/posts-and-reactions.md) |
| `preferences` | 1–5 media ratings, bulk/summary/stats | [Preferences and Watchlists](../backend/preferences-and-watchlists.md) |
| `posts` | Discussion posts, replies, thread metadata, ranking | [Posts and Reactions](../backend/posts-and-reactions.md) |
| `chat` | Conversations, messages, WebSocket consumers, presence | [Chat Backend](../backend/chat.md) |
| `gdpr` | ExportRequest lifecycle, private archives, email/purge | [GDPR and Demo Data](../backend/gdpr-and-demo-data.md) |
| `demo_data` | Seed ledger and `seed_demo`/`cleanup_seed` | [GDPR and Demo Data](../backend/gdpr-and-demo-data.md) |

## Runtime pieces

| Concern | Implementation | Detail |
|---|---|---|
| ASGI HTTP + WebSocket | `core/asgi.py` `ProtocolTypeRouter` | [Core Runtime](../backend/core-runtime.md) |
| WSGI | `core/wsgi.py` (not the production path) | [Core Runtime](../backend/core-runtime.md) |
| Celery | `core/celery.py`, Redis broker, `django-db` results | [Core Runtime](../backend/core-runtime.md) |
| Beat | `core/beat.py::HeartbeatScheduler` + 3 scheduled tasks | [Core Runtime](../backend/core-runtime.md) |
| Django cache | `redis-cache`, LRU, namespaced helpers | [Core Runtime](../backend/core-runtime.md) |
| Channels | `redis-channels`, chat/presence groups | [Chat Backend](../backend/chat.md) |
| Object storage | avatars/static public, `gdpr-private-data` private | [Core Runtime](../backend/core-runtime.md) |
| Logging | `core/middlewares.py` request/access/slow middleware, ECS formatter, context, redaction | [Core Runtime](../backend/core-runtime.md) |
| Health | `/api/v1/health/*` | [Core Runtime](../backend/core-runtime.md) |

Celery beat runs:

- `apps.ai_gateway.tasks.drain_outbox` every 10 seconds.
- `apps.gdpr.tasks.purge_expired_exports` every 300 seconds.
- `apps.notifications.tasks.purge_read_notifications` daily at 03:00.

The three Redis concerns are deliberately separate: LRU cache, noeviction Channels layer, noeviction Celery broker.
`PRESENCE_REDIS_URL` defaults to the channels URL.

## ASGI and WebSockets

```python
application = ProtocolTypeRouter({
    "http": django_asgi_application,
    "websocket": AllowedHostsOriginValidator(
        JWTAuthMiddleware(URLRouter(apps.chat.routing.websocket_urlpatterns))
    ),
})
```

Routes: `ws/chat/<int:conversation_id>/` and `ws/presence/`. The middleware reads the `access-token` cookie, rejects query
credentials, and closes with 4401 on failure. The consumer revalidates membership/auth per frame. Full protocol:
[Chat Backend](../backend/chat.md).

## Security posture

- `REST_FRAMEWORK` uses cookie-aware JWT auth + header JWT auth, no default permission class, `LimitOffsetPagination` at
  20, and `custom_exception_handler`.
- `SIMPLE_JWT` access is 5 minutes in production / 30 in `DEBUG`; refresh 1 day; password changes revoke tokens.
- JWTs travel in HttpOnly cookies; CSRF is required for cookie-authenticated writes; tokens are stripped from login
  bodies.
- Three storage aliases share one SeaweedFS bucket; only `avatars/*` and `static/*` are publicly readable.
- The AI gateway mints a 60-second HS256 internal token for upstream calls and restricts paths through an allowlist.

The full identity-plane table, public surface, and authorization matrix are in
[Security and Authentication Model](security.md).

## Tests

Backend tests run with `manage.py test`; test-mode settings use SQLite, LocMemCache, InMemoryChannelLayer, and disabled
logging. CI runs `TEST_CHECKS=1 TEST_COVERAGE=1 bash scripts/test-backend.sh --parallel 8`: the script starts disposable
PostgreSQL 16 and Redis 7 containers on random loopback ports, runs system/migration checks and the suite with parallel
coverage, and the workflow combines the coverage files. Commands and gaps are in
[Testing and Quality Gates](../reference/testing.md).

## Related pages

- [Backend Request Lifecycle](../backend/request-lifecycle.md)
- [Backend Core Runtime and Settings](../backend/core-runtime.md)
- [Users and Authentication App Internals](../backend/users-and-auth.md)
- [Media Catalog Backend](../backend/media.md)
- [Posts and Reactions Backend](../backend/posts-and-reactions.md)
- [AI Gateway Backend](../backend/ai-gateway.md)
- [Data Model Reference: Backend](../reference/data-model-backend.md)
