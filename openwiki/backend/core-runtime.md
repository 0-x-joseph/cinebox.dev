---
type: reference
title: Backend Core Runtime and Settings
description: Django core package — settings and env loading, installed apps, middleware, ASGI/WSGI/Daphne, Channels, Celery worker/beat, cache/storage aliases, logging, health checks, and test-mode overrides.
tags: [backend, django, settings, asgi, celery, redis, storage, logging]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-1fa5a9ab7f8d683754a57751
    resource: repo://backend/apps/authentication/apps.py
  - id: openwiki-source-5b38ba004fc0429a2fe74841
    resource: repo://backend/apps/chat/apps.py
  - id: openwiki-source-c4162a1e4c532860dc2bb7b4
    resource: repo://backend/apps/chat/routing.py
  - id: openwiki-source-e71e0dfbf13125a8969c024b
    resource: repo://backend/apps/health/services.py
  - id: openwiki-source-e40a75bb94424c151919592f
    resource: repo://backend/apps/health/views.py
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
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-a1d6287d1de0de2f8acd517c
    resource: repo://backend/core/storage.py
  - id: openwiki-source-120b28769215e1f2b82b7d26
    resource: repo://backend/core/wsgi.py
  - id: openwiki-source-3641e44aef067384d4965781
    resource: repo://backend/docker-compose.yml
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Backend Core Runtime and Settings

`backend/core/` is the Django composition root: settings, URL root, ASGI/WSGI entrypoints, Celery app, beat scheduler,
middleware, renderer/responses/exceptions, cache helpers, storage aliases, and ECS logging. Domain behavior lives in
`apps/`; request-ID, CSRF-cookie, access-log, and slow-request middleware moved here from the health app.

## Process entrypoints

| Process | Entrypoint | What it runs |
|---|---|---|
| `api` | `daphne -v 0 -b 0.0.0.0 -p 8000 core.asgi:application` | HTTP + WebSockets, one Daphne process |
| `worker` | `celery -A core worker -l info --concurrency=4` | Celery tasks (outbox, GDPR, notifications) |
| `beat` | `celery -A core beat -l info` | Periodic task scheduler |
| `migrate` | `python manage.py migrate && bootstrap_bucket_policy` | One-shot schema + bucket policy |
| WSGI | `core.wsgi:application` | Exists but is not the Compose production path |

`core/__init__.py` exports the Celery app (`from .celery import app as celery_app`) so `shared_task` decorators bind at
Django startup. `core/asgi.py` sets `DJANGO_SETTINGS_MODULE`, builds the Django ASGI app, imports chat routing **after**
Django setup, then composes `ProtocolTypeRouter`.

## Settings and environment

`core/settings.py` uses `django-environ`. `DJANGO_READ_DOT_ENV_FILE` defaults true and reads `backend/.env`; existing
process env wins. Key settings:

| Setting | Source/default | Notes |
|---|---|---|
| `SECRET_KEY` | required env | No default |
| `DEBUG` | false | Compose forces false |
| `ENVIRONMENT` | `dev` | `prod`/`stag` → INFO logging, otherwise DEBUG |
| `ALLOWED_HOSTS` | required (Compose supplies) | Host/origin validation |
| `DB_HOST`/`DB_*` | empty → SQLite; Compose → PostgreSQL | SQLite fallback at `backend/db.sqlite3` |
| `API_VERSION` | `v1` | URL prefix |
| `AUTH_USER_MODEL` | `users.User` | UUID user model |
| `SITE_ID` | 1 | allauth |
| `TIME_ZONE`/`USE_TZ` | UTC/True | |

`SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO","https")` and `USE_X_FORWARDED_HOST = True` because nginx overwrites
those headers. `STATIC_URL` is relative (`static/`), `STATIC_ROOT` is a local staging directory; nginx serves `/static/`
from SeaweedFS.

### Test mode

If `test` appears in `sys.argv` (Django test runner), settings switch to:

- `LocMemCache` (`test-cache`);
- `InMemoryChannelLayer`;
- `LOGGING_CONFIG = None` and `logging.disable(logging.CRITICAL)`.

The database remains whatever `DATABASES` selected; Django creates a test database from it. The local suite can
therefore run without Redis/PostgreSQL. The CI test job instead runs `scripts/test-backend.sh`, which starts disposable
PostgreSQL 16 and Redis 7 containers and passes their connection settings to the same test-mode Django process.

## Installed apps

`INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + PROJECT_APPS`.

| Group | Members |
|---|---|
| Django | `daphne`, sites, admin, auth, contenttypes, sessions, messages, staticfiles |
| Third-party | `storages`, `corsheaders`, `django_prometheus`, drf-spectacular + sidecar + websocket, DRF, SimpleJWT + blacklist, allauth account/headless/socialaccount/Google, dj-rest-auth (registration/MFA/passkeys), Channels, seven dj-control-room panels, django-celery-results |
| Project (15) | users, media, activity, social, ai_gateway, notifications, health, watchlists, reactions, preferences, posts, chat, authentication, gdpr, demo_data |

`allauth.headless` is installed only for `HEADLESS_FRONTEND_URLS`; its API routes are not mounted. `dj_rest_auth` URLs are
mounted individually in `apps/authentication/urls.py` so `/auth/user/` stays unmounted.

`AppConfig.ready()` hooks:

- `authentication` registers the 42 provider in allauth's registry and loads it.
- `social`, `notifications`, `chat`, `watchlists`, `ai_gateway` import their signal modules.
- Removing one of those imports silently disables the corresponding signal behavior.

## Middleware

Order:

1. `django_prometheus.middleware.PrometheusBeforeMiddleware`
2. `SecurityMiddleware`
3. `SessionMiddleware`
4. `corsheaders.middleware.CorsMiddleware`
5. `CommonMiddleware`
6. `CsrfViewMiddleware`
7. `core.middlewares.CSRFTokenMiddleware` — issues `csrftoken` for `/api/` responses
8. `AuthenticationMiddleware`
9. `allauth.account.middleware.AccountMiddleware`
10. `MessageMiddleware`
11. `XFrameOptionsMiddleware`
12. `core.middlewares.RequestIdMiddleware` — accepts inbound `X-Request-ID` or UUID; binds request context; echoes `X-Request-Id`
13. `core.middlewares.RequestResponseLoggingMiddleware` — one ECS access event per `/api/` response, excluding health
14. `core.middlewares.PerformanceLoggingMiddleware` — warns on requests >1 second, excludes health
15. `PrometheusAfterMiddleware`

The three project middlewares implement both `__call__` and `__acall__`, declare `sync_capable`/`async_capable`, and use
`markcoroutinefunction` when the wrapped handler is asynchronous. `is_health_request` recognizes
`/api/<API_VERSION>/health` and its subtree, so access and slow-request logging skip probes without disabling
Prometheus counting. Request logging redacts query parameters in `SENSITIVE_QUERY_PARAMS` (`access_token`, `api_key`,
`code`, `password`, `refresh_token`, `secret`, `state`, `token`, …). `RequestContextFilter` attaches request fields to
every log record.

## ASGI, WebSockets, Channels

`core/asgi.py`:

```python
application = ProtocolTypeRouter({
    "http": django_asgi_application,
    "websocket": AllowedHostsOriginValidator(
        JWTAuthMiddleware(URLRouter(apps.chat.routing.websocket_urlpatterns))
    ),
})
```

Routes: `ws/chat/<int:conversation_id>/` and `ws/presence/`. `JWTAuthMiddleware` reads the `access-token` cookie,
rejects query credentials, and closes 4401 when invalid. `CHANNEL_LAYERS` uses `channels_redis` with
`REDIS_CHANNEL_URL` (default `redis://localhost:6379/1`). `PRESENCE_REDIS_URL` defaults to the same URL. Full consumer
behavior: [Chat Backend](chat.md).

## Celery and beat

`core/celery.py`:

```python
app = Celery("ft_transcendence")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
```

Celery’s `setup_logging` signal reconfigures logging from Django’s `LOGGING` dict. Settings:

| Key | Value |
|---|---|
| `CELERY_BROKER_URL` | `redis://localhost:6379/1` default; Compose `redis-celery` |
| `CELERY_RESULT_BACKEND` | `django-db` |
| `CELERY_TASK_TIME_LIMIT` | 60 seconds |

`CELERY_BEAT_SCHEDULE`:

| Task | Schedule |
|---|---|
| `apps.ai_gateway.tasks.drain_outbox` | every 10 s |
| `apps.gdpr.tasks.purge_expired_exports` | every 300 s |
| `apps.notifications.tasks.purge_read_notifications` | daily 03:00 |

`core/beat.py` provides `HeartbeatScheduler`, which touches a heartbeat file after every successful `tick()`, and
`check_beat_health()`, which validates the PID, a <90-second heartbeat, and broker ping. The backend-local Compose file
runs `python -m core.beat`; the root Compose beat service uses plain `celery beat` and disables its healthcheck.

## Redis and cache

Three independent Redis concerns:

| Setting | Default | Policy/purpose |
|---|---|---|
| `REDIS_CACHE_URL` | `redis://localhost:6379/0` | `allkeys-lru`, 512 MB, Django cache |
| `REDIS_CHANNEL_URL` | `redis://localhost:6379/1` | Channels groups/presence |
| `PRESENCE_REDIS_URL` | channels URL | Presence sets |
| `CELERY_BROKER_URL` | `redis://localhost:6379/1` | Celery broker, `noeviction` + AOF |

`REDIS_CACHE_URL` is a named setting as well as the cache `LOCATION`, so readiness can reuse it. `HealthService` sends a
`PING` directly to `REDIS_CACHE_URL`, `CELERY_BROKER_URL`, and `REDIS_CHANNEL_URL` with a 2-second connect timeout,
1-second socket timeout, and retries disabled; it does not write cache keys.

`core/cache.py`:

- `cache_get/set/delete` catch all exceptions and fail open.
- `cached(key, timeout, loader)` returns cached or loads and sets.
- `namespaced_cache_key(prefix, scope, params)` includes a generation token and param hash.
- `cached_namespace` bypasses the cache inside an atomic block (to avoid reading a stale value before commit).
- `invalidate_namespaces` bumps generation tokens on `transaction.on_commit`.
- `cache_bump_version` increments a version key with a TTL.

The cache is an optimization: a Redis outage degrades performance, not correctness. Watchlist stats, discovery,
ratings, posts, and chat lists use these helpers.

## Storage aliases

`STORAGES` points all three aliases at the same SeaweedFS bucket:

| Alias | Prefix | Visibility |
|---|---|---|
| `default` | `avatars` | Public, no query auth; avatars |
| `staticfiles` | `static` | Public, `file_overwrite=True`; collected static |
| `gdpr_exports` | `gdpr-private-data` | Private, query auth + 1 h expiry |

`core/storage.py` exposes `get_avatars_storage`, `get_static_storage`, `get_gdpr_exports_storage`. `AWS_S3_URL_PROTOCOL`
is fixed to `https:`; `AWS_S3_CUSTOM_DOMAIN` comes from `SEAWEEDFS_ASSET_HOST`; `AWS_QUERYSTRING_AUTH` is false globally
and overridden by the GDPR alias. `STATIC_ROOT` exists only for `collectstatic`; nginx serves the S3 objects.

## Logging

`LOGGING` defines one ECS formatter and two handlers:

- Console stdout (`StreamHandler`).
- Rotating file `logs/app.log` (10 MB, 5 backups).

`core/logging.py::ECSFormatter` nests `log.level` under `log`, emits compact sorted JSON, and orders `@timestamp` first.
`RequestContextFilter` attaches request id, method, path, client IP, user agent, and authenticated user id. `trans` is the
main application logger; Django and root loggers share the handlers; noisy `django.db.backends`/template/asyncio loggers
are at WARNING.

`RequestResponseLoggingMiddleware` adds status, redacted original URL/query, scheme, HTTP version, response bytes, outcome,
and duration in nanoseconds. 5xx → ERROR, other ≥400 → WARNING, else INFO. `PerformanceLoggingMiddleware` emits a
`Slow Request` warning above one second. Both middlewares skip health probes via `is_health_request`.

## Health checks

`apps/health/views.py` exposes public, `never_cache`, `authentication_classes([])` endpoints:

| Path | Checks | Status behavior |
|---|---|---|
| `/api/v1/health/` | none | 200 `healthy` |
| `/api/v1/health/live/` | none | 200 `live` |
| `/api/v1/health/ready/` | database, `redis_cache`, `redis_celery`, `redis_channels`, AI `/ai/health` | 200 `ready`/`not_ready` map; 503 when not ready |
| `/api/v1/health/detailed/` | same with per-check status/detail | 200 when ready; 503 for unhealthy |

`HealthService.check_all` returns a `HealthReport` with `CheckStatus` values `healthy`, `unhealthy`, or `degraded`.
Readiness is true only when every check is available; a degraded AI response keeps readiness true. Database checks use a
dedicated connection with PostgreSQL connect/statement timeouts and `SELECT 1`; Redis checks use direct `PING`s; the AI
check calls `/ai/health` with no internal credentials, 2-second connect / 1-second read timeouts, and redirects disabled.
Failure details are generic, so internal hosts or credentials are not exposed. The `api` Compose healthcheck calls
`/health/ready/` every 30 seconds with a 20-second request timeout inside a 25-second healthcheck timeout.

## CORS, CSRF, cookies

- `CORS_ALLOWED_ORIGINS` hardcodes localhost, 127.0.0.1, and `https://cinebox.dev`; `CORS_ALLOW_CREDENTIALS=True`.
- `CSRF_TRUSTED_ORIGINS` defaults to `http://localhost:3000` and `https://cinebox.dev`; Compose defaults it to
  `http://localhost:3000,https://cinebox.dev`, and `.env.example` lists an `https://localhost` variant.
- `SESSION_COOKIE_PATH="/"` because Django admin shares the session; secure/HttpOnly/SameSite=Lax by default.
  `JWT_AUTH_SECURE` defaults true, and `ACCOUNT_DEFAULT_HTTP_PROTOCOL` defaults `https`.
- `SOCIAL_LOGIN_REDIRECT_URL` defaults to `http://localhost:3000/login/?social=1`.
- `REST_AUTH` sets HttpOnly JWT cookies, CSRF for cookie auth, MFA/passkeys, and `OLD_PASSWORD_FIELD_ENABLED`.

Full auth matrix: [Security and Authentication Model](../architecture/security.md).

## Tests

`manage.py test` uses the test-mode cache/channel/logging overrides. CI runs `TEST_CHECKS=1 TEST_COVERAGE=1
bash scripts/test-backend.sh --parallel 8`, which starts disposable PostgreSQL 16 and Redis 7 containers, performs
system/migration checks, runs the suite with parallel coverage, and then combines the coverage files. Commands and gaps:
[Testing and Quality Gates](../reference/testing.md).

## Related pages

- [Backend Request Lifecycle](request-lifecycle.md)
- [Django Backend Architecture](../architecture/backend.md)
- [Chat Backend](chat.md)
- [Configuration Reference](../reference/configuration.md)
- [Observability and Logging](../architecture/observability.md)
