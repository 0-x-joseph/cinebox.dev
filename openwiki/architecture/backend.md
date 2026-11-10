---
type: "Reference"
title: "Django Backend Architecture"
openwiki_generated: true
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T22:11:38.356Z
sources:
  - id: openwiki-source-6f48a0b4a499e3e0579cbf08
    resource: repo://backend/apps/ai_gateway/apps.py
  - id: openwiki-source-95b448254fe546d1ba9c9ca4
    resource: repo://backend/apps/chat/middleware.py
  - id: openwiki-source-c4162a1e4c532860dc2bb7b4
    resource: repo://backend/apps/chat/routing.py
  - id: openwiki-source-e28bacbfafbe50547f6d71ad
    resource: repo://backend/apps/health/middlewares.py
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
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---


# Django Backend Architecture

`backend/` is the CineBox application API: a Django 6.0.9 + Django REST Framework 3.17.2 project running on
Python 3.14. It owns user identity, profiles and the social graph, the TMDB-backed media cache, posts and reactions,
ratings, watchlists, notifications, chat, GDPR exports, demo seeding, and the gateway to the AI service. The project is
served by Daphne as an ASGI application so one process handles both REST traffic and Channels WebSockets.

## Request lifecycle

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart LR
    Nginx["nginx :443"] -->|"/api/, /admin/, /ws/"| Daphne["Daphne / core.asgi<br/>ProtocolTypeRouter"]
    Daphne -->|HTTP| MW["Django middleware stack<br/>request id, CSRF, auth, logging"]
    MW --> URL["core/urls.py<br/>/api/v1/<app>/"]
    URL --> View["DRF view<br/>@api_view / APIView"]
    View --> Service["app services<br/>transactions, access checks"]
    Service --> ORM["Django ORM"]
    ORM --> DB[("PostgreSQL 16")]
    View --> Renderer["StandardJSONRenderer"]
    Renderer --> Client["Envelope JSON"]
    Daphne -->|WebSocket| WS["AllowedHostsOriginValidator<br/>JWTAuthMiddleware → URLRouter"]
    WS --> Chat["ChatConsumer / PresenceConsumer"]
```

A request passes through `PrometheusBeforeMiddleware`, security/session/CORS/common/CSRF middleware, a project
`CSRFTokenMiddleware` that issues the CSRF cookie for `/api/`, Django authentication, allauth's account middleware,
message/clickjacking middleware, and three project observability middlewares (`RequestIdMiddleware`,
`RequestResponseLoggingMiddleware`, `PerformanceLoggingMiddleware`) before `PrometheusAfterMiddleware`.

`RequestIdMiddleware` accepts an inbound `X-Request-ID` or generates a UUID, binds it to a context variable, and echoes
it as `X-Request-Id`. The logging middleware emits one ECS access event per `/api/` response (excluding health probes) and
the performance middleware warns on requests slower than one second. All views return a DRF `Response`; no view writes
the envelope itself.

## Response envelope

`core/renderers.py::StandardJSONRenderer` is the only configured renderer. It converts every DRF response into:

```json
{
  "success": true,
  "status_code": 200,
  "message": "OK",
  "data": {},
  "errors": null,
  "meta": {
    "api_version": "v1",
    "request_id": "…",
    "timestamp": "2026-11-10T…",
    "pagination": {"count": 0, "next": null, "previous": null}
  }
}
```

Behavior worth knowing when writing endpoints:

- `success` is derived from the HTTP status (`2xx`), not from the payload.
- An error payload is moved into `errors`; `data` becomes `null`.
- A DRF `PageNumberPagination` payload (`count`, `next`, `previous`, `results`) is unwrapped: `data` becomes `results`
  and `meta.pagination` receives the page metadata.
- A dict returned with a `meta` key has that key merged into the top-level `meta`; `HTTP_X_Request_ID` is honored as the
  request id fallback.
- `core.responses.success_response()` and `error_response()` are thin helpers that optionally set an `X-Message` header.
- `core.exceptions.custom_exception_handler` normalizes non-dict validation errors into `{"detail": ...}`, logs unhandled
  exceptions with ECS fields, and returns a generic 500 instead of leaking a traceback.

## URL surface and versioning

`core/urls.py` mounts each app under `/api/v1/<prefix>/` with `API_VERSION = "v1"`:

| Prefix | App URLconf | Prefix | App URLconf |
|---|---|---|---|
| `users/` | `apps.users.urls` | `auth/` | `apps.authentication.urls` |
| `media/` | `apps.media.urls` | `social/` | `apps.social.urls` |
| `ai/` | `apps.ai_gateway.urls` | `notifications/` | `apps.notifications.urls` |
| `health/` | `apps.health.urls` | `watchlist/` | `apps.watchlists.urls` |
| `reactions/` | `apps.reactions.urls` | `preferences/` | `apps.preferences.urls` |
| `posts/` | `apps.posts.urls` | `chat/` | `apps.chat.urls` |
| `gdpr/` | `apps.gdpr.urls` | | |

The root also mounts Django admin, six `dj-control-room` panels, drf-spectacular's schema (`/api/v1/schema/`), Swagger
(`/api/v1/docs/`), Redoc (`/api/v1/redoc/`), and `django_prometheus.urls` at `/`. The schema generator is
`drf_spectacular_websocket.schemas.WsSchemaGenerator`, so WebSocket frames are documented alongside HTTP operations.
Aggregate endpoint details live in the [API Endpoint Reference](../reference/api-endpoints.md).

## Installed apps and responsibilities

`PROJECT_APPS` contains 15 apps. Their `AppConfig.ready()` hooks are load-bearing: removing an import does not fail a
direct unit test, but the signal-driven behavior silently stops.

| App | Responsibility | Startup hook / representative files |
|---|---|---|
| `users` | `User(AbstractUser)` with UUID primary key, profile fields, avatar upload | `models.py`, `views.py`, `services.py`, `avatar.py` |
| `authentication` | dj-rest-auth/allauth flows, JWT cookie views, MFA, passkeys, Google/42 OAuth, email links | `urls.py`, `views/`, `adapters/`, `providers.py`; registers the 42 provider in `ready()` |
| `media` | TMDB client, `Media` cache-on-first-read, search/discover/trending/genres | `clients.py`, `services.py`, `models.py` |
| `activity` | Append-only `Activity` log and event vocabulary | `models.py`, `choices.py`, `services.py`, `managers.py` |
| `social` | `Follow` and `Block` graph, counters, follower/following lists | `models.py`, `signals.py`; `ready()` imports signals |
| `ai_gateway` | `/api/v1/ai/*` proxy/SSE relay, internal JWT minting, `Interaction` outbox and delivery | `views.py`, `client.py`, `token.py`, `tasks.py`; `ready()` imports signals |
| `notifications` | `Notification` inbox, read state, signal-driven creation, retention purge | `models.py`, `signals.py`, `tasks.py`; `ready()` imports signals |
| `health` | Liveness/readiness/detailed health, request-id and logging middleware | `views.py`, `middlewares.py` |
| `watchlists` | `Watchlist`/`WatchlistItem`, visibility, default list, sharing, cached stats | `services.py`, `managers.py`, `signals.py`; `ready()` imports signals |
| `reactions` | Media like/dislike reactions and post up/down votes | `models.py`, `services.py`, `views.py` |
| `preferences` | Per-user media ratings, bulk writes, summaries and stats | `models.py`, `services.py` |
| `posts` | Discussion posts, replies, thread metadata, ranking feeds | `models.py`, `managers.py`, `services.py` |
| `chat` | Conversations, participants, messages, WebSocket consumers, presence | `consumers.py`, `routing.py`, `middleware.py`; `ready()` imports signals |
| `gdpr` | `ExportRequest` lifecycle, private S3 archives, email links, purge task | `models.py`, `services.py`, `tasks.py` |
| `demo_data` | `SeedBatch`/`SeedRecord` ledger and `seed_demo` management command | `models.py`, `services.py`, `management/commands/` |

Three more packages are infrastructure rather than domain apps: `apps.authentication` adapters/services, `core` (settings,
ASGI/WSGI, Celery, renderers, responses, exceptions, cache, storage, logging), and `apps.health` middleware.

## ASGI and WebSockets

`core/asgi.py` builds a `ProtocolTypeRouter`:

```python
application = ProtocolTypeRouter({
    "http": django_asgi_application,
    "websocket": AllowedHostsOriginValidator(
        JWTAuthMiddleware(URLRouter(apps.chat.routing.websocket_urlpatterns))
    ),
})
```

`apps/chat/routing.py` exposes exactly two routes:

- `ws/chat/<int:conversation_id>/` → `ChatConsumer`
- `ws/presence/` → `PresenceConsumer`

`apps/chat/middleware.py::JWTAuthMiddleware` extracts the access token from the `access-token` HttpOnly cookie, validates it
with SimpleJWT, loads the user, and closes the socket with code `4401` when authentication fails. Credentials in the query
string are explicitly rejected and logged, so tokens never appear in access logs. `AllowedHostsOriginValidator` applies
`ALLOWED_HOSTS` origin checks before the consumer runs. Consumer behavior, message frames, and presence semantics are on
the [Chat and Presence](../workflows/chat-and-presence.md) page.

## Redis roles and caching

Three separate Redis services back three different concerns, configured independently in `settings.py`:

| Setting | Default | Purpose |
|---|---|---|
| `REDIS_CACHE_URL` | `redis://localhost:6379/0` | Django cache (`django-redis`, 300 s default, key prefix `api`, LRU policy) |
| `REDIS_CHANNEL_URL` | `redis://localhost:6379/1` | `channels_redis` layer for chat/presence groups |
| `PRESENCE_REDIS_URL` | same as channel URL | Presence TTL/counters |
| `CELERY_BROKER_URL` | `redis://localhost:6379/1` | Celery broker (`noeviction`) |

`core/cache.py` provides fail-open helpers (`cache_get`, `cache_set`, `cache_delete`), namespace-generation invalidation
(`cached_namespace`, `invalidate_namespaces`) that runs on `transaction.on_commit`, and a version counter. Watchlist and
discovery statistics use these helpers; a cache outage degrades performance rather than correctness. Under `manage.py test`
the settings swap in `LocMemCache` and `InMemoryChannelLayer` and disable logging.

## Celery and scheduled work

`core/celery.py` creates the `Celery("ft_transcendence")` app, loads config from `django.conf:settings` under the `CELERY`
namespace, hooks Celery's logging setup to Django's ECS `LOGGING`, and calls `autodiscover_tasks()`. The result backend is
`django-db` (`django_celery_results`), and `CELERY_TASK_TIME_LIMIT` is 60 seconds.

`CELERY_BEAT_SCHEDULE` registers three periodic tasks:

| Task | Schedule | Purpose |
|---|---|---|
| `apps.ai_gateway.tasks.drain_outbox` | every 10 s | Claim pending `Interaction` rows and enqueue per-user delivery batches |
| `apps.gdpr.tasks.purge_expired_exports` | every 300 s | Delete expired GDPR archives and records |
| `apps.notifications.tasks.purge_read_notifications` | daily at 03:00 | Remove read notifications older than `NOTIFICATION_READ_RETENTION_DAYS` (90) |

`core/beat.py` replaces the default scheduler with `HeartbeatScheduler`, which touches a heartbeat file after every
successful tick. `check_beat_health()` verifies the PID, rejects a heartbeat older than 90 seconds, and pings the broker;
Compose uses it as the beat container healthcheck. This distinguishes a live process from a stalled scheduler.

## Storage and static assets

`STORAGES` defines three aliases against the same SeaweedFS bucket:

| Alias | Prefix | Visibility / auth |
|---|---|---|
| `default` | `avatars` | Publicly readable; selected by `get_avatars_storage()` |
| `staticfiles` | `static` | Public, `querystring_auth=False`, `file_overwrite=True`; collected on container start |
| `gdpr_exports` | `gdpr-private-data` | Private, presigned query strings (1 h); selected by `get_gdpr_exports_storage()` |

`STATIC_URL` is deliberately relative (`static/`) so nginx proxies `/static/` to the S3 gateway, and `STATIC_ROOT` is only a
local staging directory for `collectstatic`. `AWS_S3_ENDPOINT_URL` points at the SeaweedFS gateway; the bucket, region, and
credentials fall back between `AWS_*` and `SEAWEEDFS_*` variable names.

## Logging and observability

All application loggers inherit an ECS formatter (`core/logging.py::ECSFormatter`) that nests fields under `log`, emits one
compact sorted JSON line, and attaches request context through `RequestContextFilter`. Access logs include request id,
method, path, redacted query, client IP, user agent, status, duration in nanoseconds, and response size; credential-like
query parameters (`token`, `api_key`, `password`, `secret`, `code`, `state`, …) are masked. The `trans` logger is the main
application logger; Django and third-party loggers share the same console and rotating-file handlers.

`django-prometheus` exposes `/metrics`. Health endpoints under `/api/v1/health/` are excluded from access logs but still
covered by metrics. See [Observability and Logging](observability.md) for scrape targets and alert rules.

## Settings that shape behavior

- `AUTH_USER_MODEL = "users.User"`; `SIMPLE_JWT` access lifetime is 5 minutes in production and 30 in debug, refresh 1 day,
  with `CHECK_REVOKE_TOKEN=True` so password changes revoke tokens.
- `REST_FRAMEWORK` uses cookie-aware `JWTCookieAuthentication` plus header `JWTAuthentication`, no default permission class
  (DRF defaults to `AllowAny`; protected views opt in), `LimitOffsetPagination` at 20, and the custom exception handler.
- `REST_AUTH` issues JWTs as HttpOnly cookies (`access-token`, `refresh-token`), requires CSRF for cookie auth, enables
  TOTP MFA and passkeys, and keeps tokens out of JSON bodies.
- Database selection: PostgreSQL when `DB_HOST` is set, otherwise SQLite at `backend/db.sqlite3` for local development.
- `TMDB_API_KEY`, `TMDB_BASE_URL`, `AI_SERVICE_URL`, `AI_SERVICE_SECRET`, SMTP, OAuth, and SeaweedFS values are all
  environment-driven; see [Configuration Reference](../reference/configuration.md).

## Related pages

- [Security and Authentication Model](security.md) — identity planes and permission rules.
- [API Endpoint Reference](../reference/api-endpoints.md) — every mounted route.
- [Data Model Reference](../reference/data-model.md) — model fields, constraints, indexes.
- [Testing and Quality Gates](../reference/testing.md) — Django test suite and CI checks.
