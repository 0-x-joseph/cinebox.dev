---
type: architecture
title: FastAPI AI Service Architecture
description: Hub for the standalone FastAPI AI service — runtime topology, layering, data stores, route families, embedding/ingestion architecture, and links to the detailed AI pages.
tags: [ai, fastapi, architecture, pgvector, services]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-0928d1bb442512aeb429778e
    resource: repo://apps/ai/app/api/health.py
  - id: openwiki-source-4e14da615245b5582bd80380
    resource: repo://apps/ai/app/api/routes/chat.py
  - id: openwiki-source-4340059ae3aeedb03a4cb82f
    resource: repo://apps/ai/app/api/routes/recommendations.py
  - id: openwiki-source-0c6475ac3178a8e65415807d
    resource: repo://apps/ai/app/core/auth.py
  - id: openwiki-source-de9136eb628004258137fa99
    resource: repo://apps/ai/app/core/db.py
  - id: openwiki-source-1379ddc0e5112dd7bc9fe8db
    resource: repo://apps/ai/app/db/sql/000_core_baseline.sql
  - id: openwiki-source-9ece979f23eb12e18bb47fa0
    resource: repo://apps/ai/app/db/sql/001_ingest_queue_baseline.sql
  - id: openwiki-source-55e52543178b89391e046016
    resource: repo://apps/ai/app/main.py
  - id: openwiki-source-8b11c3cb13ba9b493c2c6922
    resource: repo://apps/ai/app/services/embedder.py
  - id: openwiki-source-371bdd310650204a73bba336
    resource: repo://apps/ai/app/services/llm.py
  - id: openwiki-source-3303c847a0d517a89b9b12d4
    resource: repo://apps/ai/app/services/rate_limiter.py
  - id: openwiki-source-349ca77a4db78b695540a59e
    resource: repo://apps/ai/app/services/recommender.py
  - id: openwiki-source-60ea4ceeb86c298babae3cb0
    resource: repo://apps/ai/docker-compose.yml
  - id: openwiki-source-374c6a250af3012fde5a920c
    resource: repo://apps/ai/Makefile
  - id: openwiki-source-bb8118d6a2bad0e1cae68f0b
    resource: repo://apps/ai/migrations/004_rebuild_hnsw_after_bulk.sql
  - id: openwiki-source-0c4c333da8d34b1da3c497dc
    resource: repo://apps/ai/README.md
  - id: openwiki-source-4d68dfeb76a6d61f75f8ccc6
    resource: repo://apps/ai/tests/test_db.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# FastAPI AI Service Architecture

`apps/ai/` is an independent FastAPI microservice that owns the CineBox vector catalog, recommendation strategies,
conversational RAG, taste analytics, interaction ingestion, and user-data transfer. It runs as `ai-api` with its own
PostgreSQL 16 + pgvector database (`ai-db`) and Redis (`ai-redis`). It has no shared code with Django; the production
contract is HTTP through the [Django AI gateway](../workflows/ai-recommendations-and-chat.md).

This page is the **hub**. Detailed behavior lives in:

| Area | Page |
|---|---|
| Route paths, auth, request/response, SSE, errors | [AI Service Route Contracts](../ai/routes-and-contracts.md) |
| Recommendation formulas and fallbacks | [AI Recommendation Strategies](../ai/recommender.md) |
| RAG chat, expansion, citations, providers | [AI RAG Chat Pipeline](../ai/rag-chat.md) |
| Models, vectors, JIT, poster jobs | [AI Embeddings and JIT Enrichment](../ai/embeddings-and-jit.md) |
| Schema, queue, ingestion, seeds | [AI Ingestion, Schema, and Seeds](../ai/ingestion-and-data.md) |
| Analytics and data transfer | [AI Analytics and Data Transfer](../ai/analytics-and-data-transfer.md) |
| Full table/index reference | [AI Data Model](../reference/data-model-ai.md) |

## Runtime topology

```mermaid
flowchart LR
    GW["Django API gateway (/api/v1/ai/*)"] -->|"HTTP + X-Internal-Auth"| API["ai-api / Uvicorn + FastAPI :8000"]
    Dev["Developer / tests"] -->|"direct HTTP"| API
    API --> DB[("ai-db / PostgreSQL 16 + pgvector")]
    API --> Redis[("ai-redis / rate limits, telemetry")]
    API --> Gemini["Google Gemini"]
    API --> Groq["Groq fallback"]
    API --> TMDB["TMDB API / JIT metadata and posters"]
    Ingest["Offline scripts"] --> DB
    API --> Logs["stdout ECS JSON + data/logs/ai.log"]
    API --> Metrics["/metrics"]
```

`app/main.py` builds the app, installs Prometheus/telemetry/JIT-rate-limit middleware, mounts the health,
recommendations, chat, interactions, data-transfer, and analytics routers, and exposes `/`, `/metrics`, and a generic
500 handler. Lifespan initialization retries schema setup five times, optionally warms CLIP, and closes the psycopg pool.

## Layering

```mermaid
flowchart TD
    Routes["api/routes/* / validation, dependencies, SSE"] --> Services["services/* / recommendation, LLM, embeddings, JIT, analytics"]
    Services --> Repos["repositories/* / SQL + row mapping"]
    Repos --> DB[("psycopg pool / pgvector")]
    Routes --> Core["core/* / config, auth, db, logging, telemetry"]
    Services --> Core
    Services --> Pipelines["pipelines/ingest_catalog.py / TMDB normalization"]
```

| Layer | Modules | Responsibility |
|---|---|---|
| Routes | `api/routes/{recommendations,chat,analytics,interactions,data_transfer}.py`, `api/health.py` | Request models, auth dependency, rate limits, response/SSE |
| Services | `recommender`, `llm`, `embedder`, `jit_catalog`, `poster`, `analytics`, `rate_limiter`, `data_transfer`, `interaction_weights` | Blending, RAG, vectors, JIT, analytics, limits, import/export, action buckets and affinity weights |
| Repositories | `catalog`, `interaction`, `conversation`, `ingest_queue` | SQL for catalog, behavior, chats, queue |
| Pipelines | `pipelines/ingest_catalog.py` | TMDB fetch/normalization, quality gates, credits |
| Cross-cutting | `core/{config,auth,db,logging,telemetry,prometheus,redaction,tmdb}.py` | Settings, JWT, pooling, ECS logs, metrics, redaction |

There is no ORM. `psycopg` v3 executes SQL directly with `dict_row`; `app/core/db.py` provides a
`psycopg_pool.ConnectionPool` (`min_size=2`, `max_size=10`), applies `hnsw.ef_search` and `hnsw.iterative_scan`, and falls
back to direct connections.

### Offline tooling

`apps/ai/tools/weight_calibration/` is a development package outside the FastAPI runtime layer. It generates synthetic
interaction datasets from catalog embeddings, fits and validates the seven-bucket policy, and writes datasets/artifacts
under the Git-ignored `data/weight_calibration/` directory. It is not imported by `app/`, is not copied into the
production image, and does not change recommendation scoring. `make weights-calibrate` is the convenience entry point;
the committed fixture and the `11_weight_recovery.ipynb` notebook exercise the same package without a database.

## Data stores

- **Catalog:** `catalog_items` with 384-d text and 512-d poster vectors, plus `catalog_item_genres`,
  `catalog_item_people`, and `catalog_item_keywords`.
- **Behavior:** `interactions` (user id string, TMDB id, content type, action, rating).
- **Chat:** `conversations` (conversation id, user id, role, content).
- **Ingestion:** `ingest_queue` (popularity-ordered pending/in-progress/done/skipped/failed states).

HNSW indexes use cosine operator classes with `m=16`; `ef_construction` is 64 in the initial migration and 128 after the
bulk rebuild. Readiness fails with 503 if the `vector` extension or a non-empty catalog is missing; Redis failure only
degrades to 200 with rate limiting bypassed.

## Route families

| Family | Routes | Auth |
|---|---|---|
| Recommendations | `for-you`, `by-description`, `by-cast`, `by-covers` | for-you internal JWT; three public |
| Chat | `POST /ai/chat` | Internal JWT; SSE |
| Analytics | `catalog`, `catalog/export`, `operations`, `overview`, `users/me` | first four public; users/me internal |
| Interactions | `POST /ai/interactions` | Internal JWT |
| Data transfer | `GET /ai/data/export`, `POST /ai/data/import` | Internal JWT |
| Health/metrics | `/health/live`, `/health/ready`, `/ai/health`, `/metrics`, `/` | Public/internal |

The gateway allowlist and Django-side auth gates are different from the AI-side public/protected split; see
[AI Service Route Contracts](../ai/routes-and-contracts.md) and
[API Reference: Chat, AI Gateway, and GDPR](../reference/api-chat-ai-gdpr.md).

## Recommendation architecture

Four strategies: personalized `for-you` (popular fallback → profile content → hybrid), text similarity
`by-description`, cast/crew overlap `by-cast`, and poster similarity `by-covers`. The detailed math, cutoffs, backfill
order, JIT calls, and worked examples are in [AI Recommendation Strategies](../ai/recommender.md).

Public JIT recommendation POSTs are rate-limited per IP at 30/min by default; chat is 10/min per user. Both fail open if
Redis is unavailable.

## RAG architecture

`POST /ai/chat` expands the query with an LLM, embeds it, retrieves with a strictest-first similarity-floor ladder, and
streams `conversation_id`, `sources`, and `message` SSE events. The user turn is written before streaming and the
assistant turn after the stream completes. Gemini (`gemini-3.6-flash` → `gemini-3.5-flash-lite`) and
Groq (`openai/gpt-oss-120b`) are tried in configured order. If no keys exist, the service returns a deterministic
`[MOCK]` reply with sources; if all providers fail, it returns top sources plus a grounded fallback message. Full details:
[AI RAG Chat Pipeline](../ai/rag-chat.md).

## Embeddings and JIT

Text uses `all-MiniLM-L6-v2` (384-d, document version 2, title last); posters use CLIP ViT-B-32 (512-d, version 1). A
cold CLIP model is never loaded in the request path: poster embedding is deferred to `BackgroundTasks`, in-flight jobs are
deduped per title with a 300-second stale reclaim, and the background worker bounds model loading. Full details:
[AI Embeddings and JIT Enrichment](../ai/embeddings-and-jit.md).

## Ingestion and seeds

Two catalog modes: a standard ~6,284-title seed and a full ~32,671-title seed. PostgreSQL restores a seed only into an
empty data directory. Offline pipelines build the queue from TMDB daily exports, ingest with quality gates, embed text and
posters, and rebuild HNSW. `make offline-build CONFIRM=1` runs the ordered rebuild. Full details:
[AI Ingestion, Schema, and Seeds](../ai/ingestion-and-data.md).

## Tests and operations

The AI suite contains 38 test modules (~290 test methods); destructive DB tests require a `_test` database suffix.
`make test` bootstraps `cinebox_ai_test` and runs `unittest discover`; `make test-local` runs on the host. The tests cover
routes, repositories/schema, recommender, RAG quality, JIT, embeddings/posters, rate limits, auth, telemetry/logging,
Prometheus, seeds, and ops hardening.

## Related pages

- [AI Service Route Contracts](../ai/routes-and-contracts.md)
- [AI Recommendation Strategies](../ai/recommender.md)
- [AI RAG Chat Pipeline](../ai/rag-chat.md)
- [AI Embeddings and JIT Enrichment](../ai/embeddings-and-jit.md)
- [AI Ingestion, Schema, and Seeds](../ai/ingestion-and-data.md)
- [AI Analytics and Data Transfer](../ai/analytics-and-data-transfer.md)
