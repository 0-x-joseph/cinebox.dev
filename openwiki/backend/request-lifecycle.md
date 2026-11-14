---
type: reference
title: Backend Request Lifecycle
description: Trace a Django API request through middleware, URL resolution, DRF authentication/views, services, ORM/cache, exception handling, and the StandardJSONRenderer envelope.
tags: [backend, django, drf, middleware, renderer, request-id, pagination]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-5336b6f28771ec0a92534b87
    resource: repo://backend/apps/ai_gateway/views.py
  - id: openwiki-source-e71e0dfbf13125a8969c024b
    resource: repo://backend/apps/health/services.py
  - id: openwiki-source-e40a75bb94424c151919592f
    resource: repo://backend/apps/health/views.py
  - id: openwiki-source-49a5ca48f417c3b9a5c9f2af
    resource: repo://backend/core/exceptions.py
  - id: openwiki-source-8a8e6affdd5ce819d594e1ca
    resource: repo://backend/core/logging.py
  - id: openwiki-source-608014c17b77ec6bbac0cd9e
    resource: repo://backend/core/middlewares.py
  - id: openwiki-source-11aa4ab3f8b71d8717a929a5
    resource: repo://backend/core/renderers.py
  - id: openwiki-source-143f33466fd5986980ab2c82
    resource: repo://backend/core/responses.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-0d4eed42aed3da57d3a58cdd
    resource: repo://backend/core/tests.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Backend Request Lifecycle

A CineBox API request enters through nginx (`/api/`, `/admin/`, or `/ws/`), is handled by the single Daphne ASGI process,
and comes back through DRF’s renderer. This page traces that path and the exact envelope/error behavior; individual
domain behavior is in the backend app pages.

## End-to-end path

```mermaid
sequenceDiagram
    participant C as Client
    participant N as nginx
    participant M as Middleware
    participant U as core/urls.py
    participant V as DRF view
    participant S as Service
    participant DB as ORM/cache
    C->>N: GET /api/v1/watchlist/mine/?page=2
    N->>M: proxy /api/
    M->>M: request id, CSRF, session, auth, logging
    M->>U: resolve path
    U->>V: apps.watchlists.views.my_watchlists
    V->>S: WatchlistService.get_user_watchlists
    S->>DB: query + cache
    DB-->>S: rows
    S-->>V: queryset
    V-->>M: DRF Response(page data)
    M-->>C: StandardJSONRenderer envelope + X-Request-Id
```

## Middleware order

`core/settings.py` applies, in order:

1. `PrometheusBeforeMiddleware`
2. `SecurityMiddleware`
3. `SessionMiddleware`
4. `corsheaders.middleware.CorsMiddleware`
5. `CommonMiddleware`
6. `CsrfViewMiddleware`
7. `core.middlewares.CSRFTokenMiddleware`
8. `AuthenticationMiddleware`
9. `allauth.account.middleware.AccountMiddleware`
10. `MessageMiddleware`
11. `XFrameOptionsMiddleware`
12. `core.middlewares.RequestIdMiddleware`
13. `core.middlewares.RequestResponseLoggingMiddleware`
14. `core.middlewares.PerformanceLoggingMiddleware`
15. `PrometheusAfterMiddleware`

The three `core.middlewares` classes are sync/async capable: each implements `__call__` and `__acall__`, marks itself as a
coroutine function when the wrapped handler is async, and delegates to the appropriate path. They are no longer
`MiddlewareMixin` subclasses.

Response fields written by project middleware:

| Middleware | Writes |
|---|---|
| `CSRFTokenMiddleware` | Ensures a `csrftoken` cookie on `/api/` responses |
| `RequestIdMiddleware` | `request.request_id`; response `X-Request-Id` |
| `RequestResponseLoggingMiddleware` | One ECS access log event (not a response header) |
| `PerformanceLoggingMiddleware` | `Slow Request` warning when >1 s |
| `PrometheusAfterMiddleware` | Prometheus response metrics |

`RequestIdMiddleware` accepts an inbound `X-Request-ID`, or generates `str(uuid4())`, binds it to the logging context, and
echoes it as `X-Request-Id`. `RequestResponseLoggingMiddleware` logs `/api/` except health requests recognized by
`is_health_request` (`/api/<API_VERSION>/health` and its subtree); 5xx → ERROR, other ≥400 → WARNING, else INFO. It
records status, redacted URL/query, scheme, HTTP version, response bytes, outcome, and duration in ns. Credential-like
query keys are replaced with `REDACTED`.

Health views are function views decorated with `@api_view`, `@authentication_classes([])`, `@permission_classes([AllowAny])`,
and `@never_cache`. Readiness/detailed responses are built from `HealthService.check_all`; `ready` requires every
dependency to be available, `degraded` AI remains 200, and an unavailable required dependency returns 503 with the same
envelope.

## URL resolution

`core/urls.py` mounts each app under `/api/v1/<prefix>/`; app `urls.py` maps to function views or class views. Most domain
views use `@api_view` with explicit `@permission_classes`. DRF has **no default permission class**, so unannotated views
are effectively `AllowAny`; protected views declare `IsAuthenticated` or domain permissions.

## View/service/ORM

A representative write:

1. `@api_view(["GET"])` + `@permission_classes([IsAuthenticated])`.
2. A `serializers.Serializer` validates the body/query (`is_valid(raise_exception=True)`).
3. The view calls a domain service (`WatchlistService`, `PostService`, `ExportService`, …).
4. The service opens `transaction.atomic` when needed, locks rows (`select_for_update`), writes models, updates caches,
   and logs `Activity`.
5. The view returns a DRF `Response` (often a serializer or `success_response` helper).
6. `StandardJSONRenderer` wraps the payload at render time.

Smaller apps sometimes query models directly; complex domains use the service layer. Caches are fail-open
(`cache_get`/`cache_set`), so Redis outages do not fail requests.

## Success envelope

`core/renderers.py::StandardJSONRenderer`:

```json
{
  "success": true,
  "status_code": 200,
  "message": "OK",
  "data": {"...": "..."},
  "errors": null,
  "meta": {
    "api_version": "v1",
    "request_id": "…",
    "timestamp": "2026-11-11T…"
  }
}
```

Rules:

- `success` is `200 <= status_code < 300`.
- On success, `data` is the original payload and `errors` is null.
- On failure, `data` is null and `errors` is the original payload.
- `message` is always `HTTPStatus(status_code).phrase` (`OK`, `Created`, `Not Found`, …). The optional `X-Message` header
  is separate and does not replace this field.
- `request_id` priority: `request.request_id` (middleware) → `HTTP_X_REQUEST_ID` → `HTTP_X_Request_Id` → generated UUID.
  Non-string values are ignored.
- `meta.api_version` comes from `settings.API_VERSION` (`v1`).
- `meta.timestamp` is UTC now in ISO format.

### Pagination unwrapping

If `data` is a dict containing both `count` and `results`, the renderer treats it as pagination:

```json
{
  "count": 3,
  "next": "http://x/?page=2",
  "previous": null,
  "results": [1, 2, 3]
}
```

becomes `data = [1,2,3]` and:

```json
"meta": {"pagination": {"count": 3, "next": "http://x/?page=2", "previous": null}}
```

A dict with only `count` or only `results` is **not** treated as paginated. This unwrapping is shape-based, so chat’s
`{count, results}` list and watchlist pages both become `data=results`.

### Custom meta

If `data` is a dict with a `meta` key, that dict is merged into the envelope `meta` and removed from `data`:

```json
{"key":"value","meta":{"plan":"pro"}}
→ data={"key":"value"}, meta={...,"plan":"pro"}
```

`success_response(data, message, meta, status_code)` is a helper: it attaches `meta` only for dict data and sets
`X-Message` only when a message is supplied. `error_response` is the equivalent for error payloads.

## Failure paths

### DRF validation / permission errors

`custom_exception_handler` calls DRF’s default handler. If `response.data` is not a dict, it wraps it as
`{"detail": data}`. The renderer then wraps that in `errors` with `success=false`, `data=null`.

### Unhandled exceptions

If DRF cannot handle the exception:

1. `logger.exception("Unhandled API exception", exc_info=...)` logs with ECS fields
   (`http.response.status_code=500`, `event.outcome=failure`).
2. Returns `Response({"detail":"An unexpected error occurred. Please try again later."}, 500)`.
3. The renderer produces `success=false`, `errors={"detail": "..."}`, `data=null`, status 500.

The raw exception/traceback is never returned to the client.

### AI gateway exception

The AI proxy has a separate path: `AIGatewayError` is caught by `_gateway_error` and returned as a bare
`JsonResponse({"detail": ...})`, bypassing `StandardJSONRenderer`. See [AI Gateway Backend](ai-gateway.md).

## Example: `GET /api/v1/watchlist/mine/`

1. `RequestIdMiddleware` sets `request.request_id` and later `X-Request-Id`.
2. `JWTCookieAuthentication` resolves the `access-token` cookie (or header); the view requires `IsAuthenticated`.
3. `my_watchlists` calls `WatchlistService.get_user_watchlists(request.user, viewer=request.user)`.
4. The service returns an owned list queryset ordered default-first; pagination wraps it:
   `{count, next, previous, results}`.
5. `StandardJSONRenderer` moves `results` to `data` and page metadata to `meta.pagination`.
6. The response is `200` with `X-Request-Id`; the access logger records method/path/status/duration.

## Pagination classes

`REST_FRAMEWORK` configures `LimitOffsetPagination` with `PAGE_SIZE=20`, but many domain views instantiate
`PageNumberPagination` directly (watchlists 20, social follows 20, notifications 20, posts custom limit/offset). The
renderer does not care which class produced `{count,next,previous,results}`; it unwraps the same shape.

## Related pages

- [Backend Core Runtime and Settings](core-runtime.md) — middleware/ASGI/logging configuration.
- [Django Backend Architecture](../architecture/backend.md) — app map.
- [API Endpoint Reference](../reference/api-endpoints.md) — route index.
- [AI Gateway Backend](ai-gateway.md) — exception to the envelope.
