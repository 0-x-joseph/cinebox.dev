---
type: reference
title: AI Service Route Contracts
description: Complete FastAPI route inventory with request models, query constraints, authentication, response shapes, SSE/status behavior, and validation errors.
tags: [ai, fastapi, api, routes, contracts, sse]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-0928d1bb442512aeb429778e
    resource: repo://apps/ai/app/api/health.py
  - id: openwiki-source-4e14da615245b5582bd80380
    resource: repo://apps/ai/app/api/routes/chat.py
  - id: openwiki-source-fa83d3cd5ddfecf4cca77f3e
    resource: repo://apps/ai/app/api/routes/data_transfer.py
  - id: openwiki-source-e072e8e4e8129b1d76a0c215
    resource: repo://apps/ai/app/api/routes/interactions.py
  - id: openwiki-source-4340059ae3aeedb03a4cb82f
    resource: repo://apps/ai/app/api/routes/recommendations.py
  - id: openwiki-source-0c6475ac3178a8e65415807d
    resource: repo://apps/ai/app/core/auth.py
  - id: openwiki-source-55e52543178b89391e046016
    resource: repo://apps/ai/app/main.py
  - id: openwiki-source-208cf73a2e35f85c942730ed
    resource: repo://apps/ai/app/services/data_transfer.py
  - id: openwiki-source-3303c847a0d517a89b9b12d4
    resource: repo://apps/ai/app/services/rate_limiter.py
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# AI Service Route Contracts

The FastAPI app is created in `app/main.py` with title `CineBox AI Service`, version `0.1.0`, lifespan schema
initialization, Prometheus/telemetry/JIT-rate-limit middleware, six routers, `/metrics`, `/`, and a generic exception
handler. Routes are served on the internal `ai-api:8000`; Django normally calls them through `/api/v1/ai/*`.

## Authentication

Protected routes use `get_current_user_id`:

- Header `X-Internal-Auth` is required.
- The token must be HS256, signed with `AI_SERVICE_SECRET`, with a `user_id` claim.
- Missing header → 401 `"Missing internal authentication token"`.
- Expired → 401 `"Internal authentication token has expired"`.
- Invalid signature/format → 401 `"Invalid internal authentication token"`.
- Missing/blank `user_id` → 401 `"Internal token missing user_id"`.

The verified user id is stored on `request.state.user_id`. Query/body `user_id` is never trusted for identity. Public
routes ignore the header.

## Status-code conventions

| Status | Meaning |
|---|---|
| 200 | Normal success |
| 201 | Interaction created |
| 400 | Route-specific validation (empty message, bad import payload, unsupported export format) |
| 401 | Missing/expired/invalid internal JWT on a protected route |
| 422 | FastAPI/Pydantic validation or cover-seed uniqueness |
| 429 | Chat or JIT rate limit; includes `Retry-After` |
| 500 | Unhandled exception; generic `{"detail":"Internal server error occurred. Please check service logs."}` |
| 503 | Health readiness failure (DB/vector/catalog) |

FastAPI’s default validation error shape is:

```json
{"detail": [{"type": "greater_than", "loc": ["query", "limit"], "msg": "Input should be greater than 0", "input": "0"}]}
```

The global exception handler logs the traceback with request method/path and returns the generic 500 shape.

## Service endpoints

### Root and metrics

| Method | Path | Auth | Response |
|---|---|---|---|
| GET | `/` | Public | `{"service":"ai","status":"ok","environment":"…"}` |
| GET | `/metrics` | Public/internal | Prometheus text exposition; excluded from OpenAPI |
| GET | `/openapi.json`, `/docs`, `/redoc` | Public/internal | FastAPI’s default schema/UI; not used by the Django gateway |

### Health

| Method | Path | Auth | Response |
|---|---|---|---|
| GET | `/health/live` | Public | `{"status":"ok"}` |
| GET | `/health/ready` | Public | Readiness diagnostics |
| GET | `/ai/health` | Public | Same handler as `/health/ready` |

Readiness checks:

1. PostgreSQL connection works.
2. `pg_extension` contains `vector`.
3. `catalog_items` has at least one row.
4. Redis ping (non-critical).

Healthy → 200 `{"status":"healthy","dependencies":{...},"mode":"normal","environment":"…"}`.
Redis-only failure → 200 `{"status":"degraded", "mode":"rate_limiting_bypassed"}`.
DB/vector/empty-catalog failure → 503 with `detail` containing `status`, `dependencies`, `environment`.

### Recommendations

All four routes live in `api/routes/recommendations.py`.

#### `GET /ai/recommend/for-you`

| Item | Contract |
|---|---|
| Auth | Internal JWT |
| Query | `limit` 1–50 default 10, `offset` ≥0 |
| Body | None |
| Response | `RecommendationResponse {results, source}` |
| Source | `popular-fallback`, `content-based`, `hybrid` |

#### `POST /ai/recommend/by-description`

| Item | Contract |
|---|---|
| Auth | Public |
| Query | `limit` 1–50 default 10, `offset` ≥0 |
| Body | `RecommendationRequest` |
| Response | `RecommendationResponse`, `source="content-based"` |

#### `POST /ai/recommend/by-cast`

Same request/query/response as by-description; public.

#### `POST /ai/recommend/by-covers`

| Item | Contract |
|---|---|
| Auth | Public |
| Query | `limit` 1–50 default 10, `offset` ≥0 |
| Body | `{items: [ItemIdentifier, ...]}` with 1–3 entries |
| Response | `RecommendationResponse`, `source="content-based"` |
| Errors | 422 if entry count is invalid or composite seed keys repeat |

Request models:

```json
{
  "tmdb_id": 27205,
  "content_type": "movie",
  "title": "optional",
  "overview": "optional",
  "genre_ids": [878, 53],
  "poster_path": "/optional.jpg",
  "release_date": "2010-07-16"
}
```

```json
{
  "items": [
    {"tmdb_id": 27205, "content_type": "movie", "poster_path": "/optional.jpg"}
  ]
}
```

`content_type` defaults to `movie`; `tmdb_id` must be >0. `RecommendationItem` fields: `tmdb_id`, `content_type`,
`title`, `poster_path` (nullable), `score` (float), `reason` (nullable), `match_type`
(`similarity|popularity|cast|cover`, default `similarity`).

### Analytics

`api/routes/analytics.py`, prefix `/ai/analytics`.

| Method | Path | Auth | Query | Response |
|---|---|---|---|---|
| GET | `/catalog` | Public | `content_type` movie/tv, `start_year`/`end_year` 1900–2100, `min_votes` ≥0 | Catalog analytics object |
| GET | `/catalog/export` | Public | Same + `format` json/csv default json | Attachment `catalog_analytics.json|csv` |
| GET | `/operations` | Public | None | Telemetry/rate-limit/interaction summary |
| GET | `/overview` | Public | None | Catalog + operations summary |
| GET | `/users/me` | Internal JWT | None | Taste profile for the verified user |

The catalog analytics body is documented on [AI Analytics and Data Transfer](analytics-and-data-transfer.md).

### Chat

`POST /ai/chat`, prefix `/ai/chat`.

| Item | Contract |
|---|---|
| Auth | Internal JWT |
| Body | `{message: string(min 1), conversation_id?: UUID}` |
| Success | `text/event-stream` |
| 400 | Message whitespace-only |
| 401 | Missing/invalid JWT |
| 422 | Blank/absent message or malformed conversation UUID |
| 429 | 10/min per user; `Retry-After` |
| 500 | Embedding/LLM processing failure |

SSE events:

```text
event: conversation_id
data: {"conversation_id":"uuid"}

event: sources
data: [{"tmdb_id":27205,"content_type":"movie","title":"Inception"}]

event: message
data: {"token":"…"}
```

The route does not emit a `done` event. See [AI RAG Chat Pipeline](rag-chat.md) for retrieval and failover.

### Interactions

`POST /ai/interactions`, prefix `/ai/interactions`.

| Item | Contract |
|---|---|
| Auth | Internal JWT |
| Body | `{tmdb_id>0, content_type?: movie|tv, action, rating_value?}` |
| Success | 201 `{"status":"success","interaction_id":<int>}` |
| 422 | `rating_value` missing for `rate`, present for another action, or out of 0–10 |
| 500 | Insert failure |

`action` is one of:

```text
view, like, dislike, watchlist, rate, search_query, removed_watchlist,
liked_review, downvote_comment, edit_review, delete_review, comment
```

`rating_value` is required **only** for `rate` and forbidden otherwise. The handler inserts one row and commits. The
verified token subject is the `user_id`.

### Data transfer

`api/routes/data_transfer.py`, prefix `/ai/data`.

#### `GET /ai/data/export`

| Query | Values | Default |
|---|---|---|
| `data_type` | `all`, `interactions`, `conversations` | `all` |
| `format` | `json`, `csv`, `xml` | `json` |

Auth internal JWT. Response is an attachment named `user_<user_id>_<data_type>.<format>` with `application/json`,
`text/csv`, or `application/xml`. Each dataset is capped at 1000 rows.

#### `POST /ai/data/import`

| Query | Values | Default |
|---|---|---|
| `format` | `json`, `csv`, `xml` | `json` |

Auth internal JWT. Body is the raw file content. Success:

```json
{
  "status": "success",
  "imported_interactions": 0,
  "imported_conversations": 0
}
```

400 for empty/malformed/validation-failed payloads; 500 for insert failure. The verified user id overrides every row
owner. See [AI Analytics and Data Transfer](analytics-and-data-transfer.md) for validation rules.

## Middleware and rate limits

| Middleware | Effect |
|---|---|
| `PrometheusMetricsMiddleware` | `ai_http_requests_total{method,route,status_code}` and duration histogram; skips `/metrics` self-scrape |
| `TelemetryMiddleware` | Binds request id/path/client/verified user to ECS log context; records bounded in-memory events; suppresses health probe noise |
| `JitRateLimitMiddleware` | Only exact POST paths `/ai/recommend/by-cast`, `/by-covers`, `/by-description`; per-IP fixed window, default 30/min; 429 + `Retry-After`; fail-open |

Chat has its own per-user limiter inside the route (10/min). The two limiters share Redis but use different key prefixes
(`rate_limit:chat:<user>` and `rate_limit:jit:<ip>`).

## Lifespan

On startup the app:

1. Retries schema initialization five times with 1/2/4/8-second backoff; logs a warning and continues if all fail.
2. Optionally warms CLIP when `JIT_WARMUP_VISION_MODEL_ON_STARTUP=true`.
3. On shutdown closes the process-wide psycopg pool.

The AI container healthcheck calls `/health/ready`, so a missing vector extension or empty catalog keeps the container
unhealthy.

## Related pages

- [AI Service Architecture](../architecture/ai-service.md) — layering and schema.
- [AI Recommendation Strategies](recommender.md) — recommendation behavior.
- [AI RAG Chat Pipeline](rag-chat.md) — chat internals.
- [API Reference: Chat, AI Gateway, and GDPR](../reference/api-chat-ai-gdpr.md) — Django-facing routes and status mapping.
