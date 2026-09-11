---
type: app-service
title: health - Readiness Probes, Request Logging and Monitoring
description: The four health endpoints (simple, detailed, liveness, readiness), the two logging middlewares, and the LOGGING wiring behind the trans logger — including the slow-request crash and the missing metrics endpoint.
tags: [health, readiness, liveness, middleware, logging, monitoring]
---

# `health` — Readiness Probes, Request Logging and Monitoring

`health` owns the service's liveness/readiness signalling and all of its request logging. It has **no models** (`migrations/` holds only
`__init__.py`, so it creates no tables), **no admin**, and **no tests**. Files:
`backend/health/apps.py`,
`backend/health/urls.py`,
`backend/health/views.py`,
`backend/health/middlewares.py`.
It is wired in two places in `backend/core/settings.py`: `"health"` in `INSTALLED_APPS` (line 61, which auto-detects the
single `HealthConfig` in `apps.py`) and the two middlewares appended last in `MIDDLEWARE` (lines 72–73). Routes are
mounted in `backend/core/urls.py` under `/api/v1/health/` (line 47).

## Endpoints

All four views are `AllowAny` (probes come from orchestrators, not browsers) and all return DRF `Response`, so every
payload below is wrapped by `StandardJSONRenderer` — verified live, e.g. `data: {"status": "live"}` inside the standard
`{success, status_code, message, data, errors, meta}` envelope. Orchestrator checks must key off the **HTTP status**,
where `200` and `503` line up with the inner `status` string.

| Method | Path | View (URL name) | Behaviour |
|---|---|---|---|
| GET | `/api/v1/health/` | `health_check` (`simple-health`) | `200 {"status": "healthy", "message": "API is running"}`. No checks at all. |
| GET | `/api/v1/health/detailed/` | `health_check_detailed` (`simple-health-detailed`) | Opens a DB cursor. `200 {"status": "healthy", "checks": {"database": "healthy"}}`, or `503 {"status": "unhealthy", …}` on `OperationalError`. |
| GET | `/api/v1/health/live/` | `liveness_check` (`liveness-check`) | `200 {"status": "live"}`. Proves only that the process answers. |
| GET | `/api/v1/health/ready/` | `readiness_check` (`readiness-check`) | DB cursor **plus** migration plan (see below). `200 {"status": "ready", …}` or `503 {"status": "not_ready", …}`. |

On the `503` paths the renderer moves the payload to `errors` and sets `data` to `null` (per the
[envelope rules](../architecture/api-conventions.md)), so a failing probe body looks like
`errors: {"status": "not_ready", "checks": {...}}`, not `data`.

## Liveness vs readiness vs detailed

- **`live/`** answers "is the process up". It touches nothing — no database, no broker, no upstream.
- **`ready/`** answers "can this instance serve traffic": the database must accept a connection **and** the migration
  plan must be empty. This is the correct `HEALTHCHECK` / `depends_on: condition: service_healthy` target.
- **`detailed/`** is the older, narrower check: database only. It overlaps `ready/` without the migration plan and
  exists alongside it rather than delegating to it.

```mermaid
flowchart TD
    A["GET /api/v1/health/ready/"] --> B["DB cursor ok?"]
    B -- no --> C["503 not_ready, database: not_ready"]
    B -- yes --> D["migration plan empty?"]
    D -- no --> E["503 not_ready, migrations: pending"]
    D -- yes --> F["200 ready, database: ready, migrations: applied"]
```

The readiness decision, including the two distinct `503` reasons.

Check mechanics worth preserving:

- The database check is `connections["default"].cursor()` — opening the cursor forces the connection, so it genuinely
  proves reachability, but it never executes `SELECT 1`.
- The migration check builds `MigrationExecutor(connections["default"])` and inspects
  `migration_plan(loader.graph.leaf_nodes())`. A non-empty plan means `migrations: pending` and flips `ready` to
  `False`.
- **The `except` around the migration check does not flip `ready`.** If the executor itself raises, `checks["migrations"]`
  becomes `"unknown"` but `ready` stays `True`, so a broken migration *check* still reports ready. That asymmetry with
  the database branch (which does set `ready = False`) is almost certainly unintentional.

## Middlewares

Both run on every request but only log paths starting with `/api/` — which includes the health probes themselves, so
each orchestrator poll writes log lines (probe noise; consider excluding `/api/v1/health/`).

`RequestResponseLoggingMiddleware` logs `method`, `path`, `user`, and client IP (preferring `X-Forwarded-For`) on the
request, plus query params when present; on the response it logs the status code, at `warning` level for `>= 400`.
Two things to know:

- `request.user` here is the **Django session user**, not the JWT identity — the middleware runs before DRF
  authentication, and session auth is never established for token traffic, so API calls log as `"Anonymous"`.
- **Reordering `MIDDLEWARE` cannot fix that.** DRF's `JWTAuthentication` runs inside `APIView.dispatch`, after every
  middleware's `process_request` has finished — and it sets `user` on DRF's request wrapper, never on the Django
  request object the middleware holds. No middleware position can observe the JWT identity. The two honest options are
  to accept transport-level middleware logs and take identity from view-layer logging
  (`activity.services.log_with_req` runs inside views, where `request.user` *is* the JWT user), or to manually
  authenticate the token in middleware (duplicated signature verification on every request, and it must fail open on
  expired/invalid tokens).
- `process_request` returns `None` implicitly, so the request always continues; the middleware cannot short-circuit.

`PerformanceLoggingMiddleware` stamps `request.start_time`, and on responses slower than `SLOW_REQUEST_THRESHOLD = 1.0`
logs method, path, duration, and status at `warning` level.

**It crashes on exactly the requests it is meant to observe.** `process_response` reads `request.status_code`
(`backend/health/middlewares.py:64`), but `status_code` exists on `HttpResponse`, not on `HttpRequest` — verified
against the installed Django source, where `HttpRequest` defines no such attribute. Any request slower than one second
therefore raises `AttributeError` inside the middleware instead of logging. The fix is `response.status_code`, which is
already in scope as the second parameter.

## Logging configuration

`backend/core/settings.py` (`LOGGING`, lines 207–252):

- `ENVIRONMENT` (`dev` default) selects the level: `DEBUG` on dev, `INFO` on prod and stag. Levels are inclusive,
  so `INFO` keeps the middleware's `info` request lines and `warning` slow-request lines. (An earlier revision mapped
  `stag → ERROR`, which would have silenced exactly those lines on staging.)
- The `trans` logger (used by all four views and both middlewares) writes to **file and console** with
  `propagate: False`. The `django` logger writes to **file only**.
- The file handler is a `RotatingFileHandler` at `backend/logs/app.log` (10 MB × 5 backups) with a JSON formatter
  (`python-json-logger`, pinned in `requirements.txt`). The `logs/` directory also contains `django_errors.log`, which
  **no configured handler writes to** — it is legacy or manual, not part of the logging setup.

## In-code TODOs (unowned work)

`backend/health/views.py` carries two TODOs and `urls.py` carries the matching stub:

1. *"Refactor and use services for each check"* — the DB-cursor block is currently duplicated between `health_check_detailed`
   and `readiness_check`.
2. *"Create metrics endpoint"* — `path("metrics/", None, name="metrics")` is commented out in `urls.py`. There is no
   Prometheus/statsd client, no counters, and (per [Operations](../reference/operations.md)) no metric, alert, or
   dashboard anywhere in the tree. The Celery delivery logs (`Delivered … interactions`, `AI delivery failed …`) are
   the closest thing to operational telemetry and they go only to the `trans` logger.

## Focused tests

There are none: `backend/health/` contains no `tests.py`, and no other suite touches these views or middlewares. The
shapes above were verified with live requests against the development database rather than by the suite.

## Validation

```bash
cd backend
curl -i http://127.0.0.1:8000/api/v1/health/live/
curl -i http://127.0.0.1:8000/api/v1/health/ready/
curl -i http://127.0.0.1:8000/api/v1/health/detailed/
```

Expect `200` with the enveloped payloads shown above. To observe the `503` branch, stop the database (or point
`DATABASES` at an unreachable host) and re-request `ready/` — the body moves to `errors` with `data: null`.
To observe the middleware crash, make any `/api/` request take longer than one second and watch for the
`AttributeError` from `health/middlewares.py:64`.

## Scope boundaries

- **No models, no tables, no admin.** The app is stateless; `migrations/` is an empty package.
- **No metrics endpoint.** Only the commented route and TODO exist.
- **No dependency checks beyond the database.** Redis (Celery broker), the AI service, Celery workers/beat, and TMDB
  are all unchecked — `ready` is green while any of them is down.
- **Probes are unauthenticated by design** (`AllowAny` on all four views).

## Related pages

- [API Conventions](../architecture/api-conventions.md) — why health payloads are enveloped and what the `503` body looks like.
- [Configuration and Runtime](../architecture/configuration-and-runtime.md) — `INSTALLED_APPS`/`MIDDLEWARE` wiring, `ENVIRONMENT`-keyed log levels.
- [Operations](../reference/operations.md) — logging/monitoring gaps (no metrics, no alerts, probe noise).
- [Endpoints](../reference/endpoints.md) — the route table entry for these four paths.
- [Testing](../reference/testing.md) — suite layout; health has no module there yet.
