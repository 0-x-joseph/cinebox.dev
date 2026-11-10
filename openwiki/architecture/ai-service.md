---
type: architecture
title: FastAPI AI Service Architecture
description: Layering, data schema, embedding pipeline, recommendation strategies, RAG chat, and operational behavior of the standalone Python AI service under apps/ai.
tags: [ai, fastapi, pgvector, embeddings, rag, recommendations]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T22:11:38.356Z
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
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---

# FastAPI AI Service Architecture

`apps/ai/` is an independent FastAPI microservice that owns the CineBox catalog vector store, recommendation
strategies, conversational RAG, taste analytics, interaction ingestion, and user-data transfer. It runs in its own
container (`ai-api`) with its own PostgreSQL 16 + pgvector database (`ai-db`) and Redis instance (`ai-redis`). It does
not import or share code with the Django backend; the only production contract is HTTP through the Django
[AI gateway](../workflows/ai-recommendations-and-chat.md).

## Runtime topology

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart LR
    Client["Django API gateway<br/>/api/v1/ai/*"] -->|"HTTP + X-Internal-Auth (HS256)"| API["ai-api<br/>Uvicorn + FastAPI :8000"]
    Dev["Developer / tests"] -->|"direct HTTP"| API
    API --> DB[("ai-db<br/>PostgreSQL 16 + pgvector")]
    API --> Redis[("ai-redis<br/>rate limits, telemetry")]
    API --> Gemini["Google Gemini"]
    API --> Groq["Groq fallback"]
    API --> TMDB["TMDB API<br/>JIT metadata and posters"]
    Ingest["Offline scripts<br/>queue build, ingest, embeddings"] --> DB
    API --> Logs["stdout ECS JSON +<br/>data/logs/ai.log"]
    API --> Metrics["/metrics<br/>Prometheus"]
```

`app/main.py` constructs the `FastAPI` app, installs `PrometheusMetricsMiddleware`, `TelemetryMiddleware`, and
`JitRateLimitMiddleware`, includes six routers, and exposes `/`, `/metrics`, and an unhandled-exception handler that
returns a generic 500. The `lifespan` context manager retries schema initialization five times with exponential
backoff, optionally warms the CLIP vision model, and closes the PostgreSQL pool on shutdown.

## Layering

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart TD
    Routes["app/api/routes/*<br/>HTTP validation, dependencies, SSE"] --> Services["app/services/*<br/>business logic"]
    Services --> Repos["app/repositories/*<br/>SQL and row mapping"]
    Repos --> DB[("psycopg3 pool<br/>pgvector")]
    Routes --> Core["app/core/*<br/>config, auth, db, logging, telemetry"]
    Services --> Core
    Repos --> Core
    Services --> Pipelines["app/pipelines/ingest_catalog.py<br/>TMDB normalization"]
    Pipelines --> TMDB["TMDB client"]
```

There is no ORM. Repositories execute SQL directly through `psycopg` (v3) with `dict_row`; `app/core/db.py` provides a
process-wide `psycopg_pool.ConnectionPool` (`min_size=2`, `max_size=10`), applies `hnsw.ef_search` and
`hnsw.iterative_scan` per connection, and falls back to unpooled connections if the pool cannot initialize.

| Layer | Modules | Responsibility |
|---|---|---|
| HTTP routes | `api/routes/{recommendations,chat,analytics,interactions,data_transfer}.py`, `api/health.py` | Request models, query validation, authentication dependency, response models, SSE |
| Services | `recommender`, `llm`, `embedder`, `jit_catalog`, `poster`, `analytics`, `rate_limiter`, `data_transfer` | Recommendation blending, LLM calls, embedding, JIT enrichment, analytics, rate limits, import/export |
| Repositories | `catalog`, `interaction`, `conversation`, `ingest_queue` | SQL for catalog, user interactions, chat history, ingestion queue |
| Pipelines | `pipelines/ingest_catalog.py` | TMDB fetch/normalization, quality gates, people/keywords |
| Cross-cutting | `core/{config,auth,db,logging,telemetry,prometheus,redaction,tmdb}.py` | Settings, internal JWT, pooling, ECS logging, metrics, redaction, TMDB client |

## Database schema

Schema creation lives in `app/db/sql/000_core_baseline.sql` and `001_ingest_queue_baseline.sql`, executed by
`app/repositories/catalog.py::init_schema()` and `IngestQueueRepository.init_schema()`. The service also ships numbered
migrations under `apps/ai/migrations/` for HNSW index lifecycle and the queue table.

| Table | Key columns | Purpose |
|---|---|---|
| `catalog_items` | PK `(tmdb_id, content_type)`, `title`, `overview`, `text_document`, `text_embedding vector(384)`, `poster_embedding vector(512)`, `embedding_version`, `poster_embedding_version` | One row per movie/TV title with text and visual vectors |
| `catalog_item_genres` | FK to `catalog_items` | Genre IDs per title |
| `catalog_item_people` | FK to `catalog_items`, `person_tmdb_id`, `role_type`, `character_name`, `credit_order` | Cast and crew credits used by by-cast recommendations |
| `catalog_item_keywords` | FK to `catalog_items`, `keyword_tmdb_id`, `keyword_name` | TMDB keywords included in the text document |
| `interactions` | `user_id`, `tmdb_id`, `content_type`, `action`, `rating_value`, `created_at` | Per-user behavior signal store |
| `conversations` | `conversation_id`, `user_id`, `role`, `content`, `created_at` | Persisted chat turns; indexed by conversation and owner |
| `ingest_queue` | PK `(tmdb_id, content_type)`, `popularity`, `status`, `attempts`, `last_error` | Resumable offline catalog ingestion queue |

The two vector columns are indexed with pgvector HNSW and cosine operator classes:

- `idx_catalog_text_hnsw` on `text_embedding vector_cosine_ops`, `m = 16`, `ef_construction = 128` after bulk rebuilds.
- `idx_catalog_poster_hnsw` on `poster_embedding vector_cosine_ops`, same parameters.
- `idx_people_person` supports cast lookups that the composite primary key cannot serve.

`migrations/003_drop_hnsw_for_bulk_load.sql` drops both vector indexes before a large ingest and
`004_rebuild_hnsw_after_bulk.sql` recreates them with `maintenance_work_mem = 1GB` and parallel maintenance workers.
Runtime recall is controlled by `HNSW_EF_SEARCH` (default `100`) and `HNSW_ITERATIVE_SCAN` (default `relaxed_order`).

## Embeddings

`app/services/embedder.py::CatalogEmbedder` holds two SentenceTransformer models. The image bakes both sets of weights
and sets `HF_HUB_OFFLINE=1`, so a missing model fails fast instead of downloading at runtime.

| Vector | Model | Dimensions | Document / input |
|---|---|---|---|
| Text | `all-MiniLM-L6-v2` | 384 | `build_text_document()`: genres, overview, top 10 keywords, director, top 5 cast, then title and release date **last** to reduce lexical title dominance |
| Poster | `clip-ViT-B-32` | 512 | Poster image downloaded from TMDB and encoded with CLIP |

`embedding_version = 2` marks the title-last document formulation; `poster_embedding_version = 1` marks the CLIP
vectors. Version columns let embedding jobs select only rows that need (re)generation.

## Recommendation strategies

`app/api/routes/recommendations.py` exposes four strategies and delegates to `CatalogRepository` and
`HybridRecommenderService`.

| Endpoint | Auth | Strategy | Ranking signal |
|---|---|---|---|
| `GET /ai/recommend/for-you` | Internal JWT | Cold-start popular, profile-embedding content-based, or hybrid | Blends content similarity and item co-occurrence with a behavior weight that scales from 0 at 3 interactions to 0.7 at 10+ |
| `POST /ai/recommend/by-description` | Public | Text-vector similarity to a seed title | Cosine similarity with a 0.45 cutoff, then genre/popularity backfill |
| `POST /ai/recommend/by-cast` | Public | Shared directors and cast | Crew weight 3, cast weight 1, normalized by the seed's maximum score |
| `POST /ai/recommend/by-covers` | Public | Visual poster similarity across 1–3 seeds | CLIP cosine similarity |

The `for-you` path applies explicit statistical guardrails: fewer than 3 positive user interactions or a platform with
fewer than 50 positive interactions / 5 active users falls back to content-based recommendations; zero interactions
returns popular titles with `source: "popular-fallback"`. Responses always carry a `reason` explaining the seed signal
(for example `Because you liked The Matrix` or `Similarity: 48%`).

`JitRateLimitMiddleware` limits the three public recommendation POST routes to `JIT_RATE_LIMIT_PER_MINUTE` (default 30)
requests per client IP per 60 seconds, returning `429` with `Retry-After`. It fails open if Redis is unavailable.

## JIT catalog enrichment

`app/services/jit_catalog.py::JitCatalogService` resolves titles missing from the catalog before a recommendation query.
`ensure_item()` checks `catalog_items`, fetches one TMDB record with credits and keywords, builds the text document,
embeds it, and idempotently inserts the item plus child rows. `require_people=True` backfills credits for an existing
row that has none.

Poster enrichment never blocks the request path on a cold CLIP model:

- If the vision model is already loaded, the poster is downloaded and embedded within `jit_poster_download_timeout_s`
  (default 0.8 s).
- If the model is cold, the job is scheduled through `BackgroundTasks` and the current cover request falls back to
  popularity. `JIT_WARMUP_VISION_MODEL_ON_STARTUP=true` removes that first-request window at the cost of slower boot and
  roughly 600 MB resident memory.
- In-flight poster jobs are tracked by `(tmdb_id, content_type)` with `JIT_INFLIGHT_TTL_S` (default 300 s) so a stalled
  job can be reclaimed.

## Conversational RAG pipeline

`POST /ai/chat` requires an internal JWT and streams Server-Sent Events through `sse_starlette.EventSourceResponse`.
The request is rate-limited to 10 messages per user per 60 seconds.

```mermaid
sequenceDiagram
    participant GW as Django gateway
    participant Chat as /ai/chat
    participant LLM as LLMService
    participant DB as pgvector
    GW->>Chat: POST message + conversation_id
    Chat->>DB: load last 4 history turns
    Chat->>LLM: prepare_search_expansion(message, history)
    LLM-->>Chat: HyDE-style descriptive query
    Chat->>DB: embed query, search_by_text(top_k, floor, content_type)
    DB-->>Chat: candidate pool
    Chat->>LLM: stream_rag_response(candidates)
    LLM-->>Chat: sources event + message token events
    Chat-->>GW: SSE events
    Chat->>DB: persist user turn and assistant turn
```

Key mechanics in `app/api/routes/chat.py`:

- **Search expansion** is one LLM step that resolves multi-turn references and turns short requests into a descriptive
  synopsis (`EXPANSION_PROMPT_TEMPLATE` in `services/llm.py`). It tries the configured primary provider first, then the
  other vendor, then falls back to the raw query.
- **Retrieval floor ladder** starts at `CHAT_MIN_SIMILARITY` (default 0.40) plus fixed steps 0.45/0.40/0.35 and finally
  no floor, stopping once the pool reaches `max(CHAT_MIN_POOL, citation_cap * 2)`.
- **Media intent** is detected from the message (`movie`/`film` vs `tv`/`show`/`series`). If the typed pool is too small,
  a mixed search runs and the requested type is floated to the front.
- **Citation cap** defaults to `CHAT_MAX_CITATIONS` (5), can widen when the user asks for an explicit count, and is
  clamped to `CHAT_TOP_K` (30).
- SSE event types are `conversation_id`, `sources`, and `message` (`{"token": ...}`). The assistant turn is persisted only
  after the stream completes.

## Analytics, interactions, and data transfer

| Router | Endpoints | Notes |
|---|---|---|
| `/ai/analytics` | `GET /catalog`, `/catalog/export`, `/operations`, `/overview`, `/users/me` | Catalog trends, CSV/JSON export, operational telemetry, dashboard overview; `/users/me` requires the internal JWT |
| `/ai/interactions` | `POST ""` | Records `view`, `like`, `dislike`, `watchlist`, `rate`, `search_query`, `removed_watchlist`, review-related actions, and `comment`; `rating_value` is required only for `rate` |
| `/ai/data` | `GET /export`, `POST /import` | User-owned interactions and conversations in `json`, `csv`, or `xml`; import validates ownership and format |
| health | `GET /health/live`, `/health/ready`, `/ai/health` | Liveness is process-only; readiness fails on missing pgvector extension or an empty catalog, and degrades (200) when Redis is down |

User taste analytics (`AnalyticsService.get_user_profile_analytics`) combines genre affinity, rating distribution,
decade breakdown, critic divergence against the catalog average, content-type split, temporal patterns, and an
engagement funnel into the persona fields consumed by the frontend analytics page.

## Ingestion and seed modes

Two operating scales are supported by the repository:

| Mode | Catalog | Startup |
|---|---|---|
| Standard (`make up`) | ~6,284 curated titles | PostgreSQL restores the gzipped seed into an empty `data/seed` volume |
| Full (`make up-full`) | ~32,671 titles with complete text and poster embeddings | Downloads the full seed, then restores `data/seed-full` |

Offline pipelines in `apps/ai/scripts/` build or refresh the catalog: `build_id_queue.py` streams TMDB daily exports into
`ingest_queue`, `run_ingest.py --queue` drains it with bounded concurrency and quality gates, `run_embeddings.py` generates
text vectors, `run_poster_embeddings.py` downloads posters and generates CLIP vectors, and `bench_hnsw.py` measures HNSW
recall and latency. The root `makefile` and `apps/ai/Makefile` wrap these as `queue-build`, `ingest`, `embed-all`,
`hnsw-drop`/`hnsw-rebuild`, and `offline-build`.

## Configuration and observability

Settings come from `app/core/config.py` (pydantic-settings, `.env` plus environment). The most operationally relevant
keys are `DATABASE_URL`, `REDIS_URL`, `AI_SERVICE_SECRET`, `PRIMARY_LLM_PROVIDER`, `GEMINI_API_KEY`, `GROQ_API_KEY`,
`TMDB_API_KEY`, `HNSW_EF_SEARCH`, `HNSW_ITERATIVE_SCAN`, the `CHAT_*` retrieval knobs, and the `JIT_*` budgets. See
[Configuration Reference](../reference/configuration.md) for the complete table.

The service emits ECS JSON to stdout and a rotating `data/logs/ai.log` (`LOG_LEVEL`, `AI_LOG_FILE`). The
`TelemetryMiddleware` attaches request id, route, client, verified user id, status, duration, and a redacted query string
to every record; health probes are suppressed from logs but still counted in metrics. `/metrics` exposes Prometheus
counters/histograms via `app/core/prometheus.py`, including rate-limit bypasses recorded when Redis fails open.

## Tests

`apps/ai/tests/` contains 38 test modules and roughly 290 test methods, run with `python -m unittest discover -s tests`
inside the container or `make test-local` on the host. Coverage groups include API routes (`test_api_chat`,
`test_api_recommendations`, `test_api_interactions`, `test_api_data_transfer`), repositories and schema, hybrid
recommendation, RAG retrieval quality, JIT enrichment, embeddings/posters, rate limiting, auth, telemetry/logging parity,
prometheus, seed download, and destructive DB integration tests guarded by `validate_test_database()` (database name must
end in `_test`). See [Testing and Quality Gates](../reference/testing.md) for commands and CI context.

## Related pages

- [AI Gateway, Recommendations, and Chat](../workflows/ai-recommendations-and-chat.md) — the Django-facing contract and
  outbox delivery pipeline.
- [Data Model Reference](../reference/data-model.md) — complete table and relationship inventory.
- [Configuration Reference](../reference/configuration.md) — every environment variable.
- [Observability and Logging](../architecture/observability.md) — metrics, alerts, and ELK ingestion.
