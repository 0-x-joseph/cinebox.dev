---
type: reference
title: AI Embeddings and JIT Enrichment
description: Text and poster embedding models, document formulation, versions, HNSW tuning, just-in-time catalog ingestion, poster budgets, background jobs, and in-flight job ownership.
tags: [ai, embeddings, clip, minilm, jit, pgvector, hnsw]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T23:48:54.228Z
sources:
  - id: openwiki-source-e6b043a102cd95bc3c4bd1f6
    resource: repo://apps/ai/app/core/config.py
  - id: openwiki-source-de9136eb628004258137fa99
    resource: repo://apps/ai/app/core/db.py
  - id: openwiki-source-965ed19aebf46dccd28be71d
    resource: repo://apps/ai/app/repositories/catalog.py
  - id: openwiki-source-8b11c3cb13ba9b493c2c6922
    resource: repo://apps/ai/app/services/embedder.py
  - id: openwiki-source-f898dc6f46e19b1d2a40a7c0
    resource: repo://apps/ai/app/services/jit_catalog.py
  - id: openwiki-source-40bf78afe1a3d45800e08375
    resource: repo://apps/ai/app/services/poster.py
  - id: openwiki-source-7ee6558dd005f397ee18e838
    resource: repo://apps/ai/migrations/001_hnsw_indexes.sql
  - id: openwiki-source-bb8118d6a2bad0e1cae68f0b
    resource: repo://apps/ai/migrations/004_rebuild_hnsw_after_bulk.sql
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# AI Embeddings and JIT Enrichment

The AI service keeps two vector spaces and can add titles to the catalog on demand. Text vectors power semantic
recommendations and RAG retrieval; poster vectors power visual similarity. A cold CLIP model is never loaded in the
request path, so the first cover request for an unembedded title may return a popularity fallback while the embedding is
built in the background.

## Embedding models

| Space | Model | Dimensions | Version | Source |
|---|---|---|---|---|
| Text | `sentence-transformers/all-MiniLM-L6-v2` | 384 | `embedding_version = 2` | `app/services/embedder.py` |
| Poster | `sentence-transformers/clip-ViT-B-32` | 512 | `poster_embedding_version = 1` | `app/services/embedder.py` |

Both model weight sets are baked into the AI image and `HF_HUB_OFFLINE=1` is set in Compose, so a missing weight fails
fast rather than reaching Hugging Face. The text model loads at process start; the vision model loads lazily.

### Text document formulation

`CatalogEmbedder.build_text_document()` emits newline-separated sections in this order:

```text
Genres: Action, Science Fiction
Overview: A team enters dreams to plant an idea...
Keywords: dream, subconscious, heist, ...
Director: Christopher Nolan
Cast: Leonardo DiCaprio, Joseph Gordon-Levitt, Elliot Page, Tom Hardy, Ken Watanabe
Title: Inception (Movie)
Release Date: 2010-07-16
```

Only the first 10 keywords and first 5 cast members (by `credit_order`) are included. Director entries are crew with
`character_name == "Director"`. Title and release date are deliberately last to reduce lexical title dominance in
similarity scores. `embedding_version = 2` marks this title-last formulation; v1 catalogs were title-first.

`generate_text_embeddings` encodes with `normalize_embeddings=True` and returns lists of floats for psycopg.

### Poster vectors

`generate_poster_embeddings` accepts PIL images, calls `load_vision_model()` once (thread-safe, double-checked lock), and
encodes with CLIP. `is_vision_model_loaded()` is the gate used by the JIT service; it never triggers a load itself.

## Vector storage and HNSW

Vectors live in `catalog_items`:

- `text_embedding vector(384)` and `poster_embedding vector(512)`.
- `embedding_version` and `poster_embedding_version` support re-embedding only stale rows.
- `poster_embedding_error` and `poster_embedding_attempted_at` record retryable failures for the batch pipeline.

HNSW indexes use cosine distance (`vector_cosine_ops`):

| Index | Dimensions | Build parameters | Notes |
|---|---|---|---|
| `idx_catalog_text_hnsw` | 384 | `m=16`, `ef_construction=128` after `004` | Initial `001` uses `64`; bulk rebuild uses `128` |
| `idx_catalog_poster_hnsw` | 512 | `m=16`, `ef_construction=128` after `004` | NULL poster vectors are not indexed |
| `idx_people_person` | — | B-tree on `person_tmdb_id` | Supports by-cast joins |

`004_rebuild_hnsw_after_bulk.sql` drops and recreates the vector indexes with `maintenance_work_mem='1GB'` and
`max_parallel_maintenance_workers=4`, then analyzes both tables. `003_drop_hnsw_for_bulk_load.sql` removes them before a
large ingest.

At runtime `app/core/db.py` applies per-connection tuning:

```sql
SET hnsw.ef_search = 100;                 -- HNSW_EF_SEARCH
SET hnsw.iterative_scan = 'relaxed_order'; -- HNSW_ITERATIVE_SCAN, pgvector >=0.8
```

The iterative scan setting is skipped with an info log if the extension does not support it. A failed `ef_search` set is a
warning, not a connection failure. The pool is `min_size=2`, `max_size=10`, with a direct-connection fallback.

## JIT item ingestion

`JitCatalogService.ensure_item(tmdb_id, content_type, require_people=False)`:

```mermaid
sequenceDiagram
    participant R as Recommendation route
    participant J as JitCatalogService
    participant DB as catalog_items
    participant T as TMDB
    participant E as CatalogEmbedder
    R->>J: ensure_item(tmdb_id, content_type)
    J->>DB: item_exists?
    alt exists and no people requirement
        J-->>R: None (already usable)
    else exists but people missing
        J->>T: fetch metadata + credits + keywords
    else missing
        J->>T: fetch metadata + credits + keywords
    end
    J->>E: build_text_document + embed
    J->>DB: insert_jit_full_item (COALESCE upsert)
    J-->>R: NormalizedCatalogItem or None
```

Behavior:

1. If the item exists and `require_people=False`, returns `None` without a TMDB call.
2. If it exists, `require_people=True`, and `has_people` is true, returns `None`.
3. Otherwise fetches one TMDB item with credits and keywords via
   `fetch_single_item_sync(..., apply_quality_gate=False)`.
4. Builds the text document, embeds it, and calls `insert_jit_full_item`.
5. The insert uses `ON CONFLICT (tmdb_id, content_type) DO UPDATE` with `COALESCE(EXCLUDED.x, existing.x)` for metadata
   and vectors, and inserts genres, people, and keywords with `ON CONFLICT DO NOTHING`. A concurrent JIT insert cannot
   erase existing non-null values.
6. Failures are logged with `jit.item`, `jit.tmdb_fetch_ms`, and exceptions and return `None`; the route then falls back
   to popularity/backfill rather than failing the request.

`by-description` calls `ensure_item` when the seed is missing. `by-cast` calls it with `require_people=True` so an existing
row without credits is backfilled. `by-covers` may call it when a seed has no `poster_path`; see the recommender page.

## Poster embedding lifecycle

`ensure_poster_embedding(tmdb_id, content_type, poster_path, background_tasks, time_budget_s)`:

- No poster path or an existing embedding → returns `None`.
- **Cold CLIP** (`is_vision_model_loaded()` false): if `BackgroundTasks` is available, schedules
  `_background_poster_worker`; logs `jit.clip_loaded=false`, `jit.deferred_to_background=true`, and
  `jit.background_scheduled`; returns `None` immediately. The request path never loads CLIP.
- **Warm CLIP**: downloads and embeds synchronously under `time_budget_s` or
  `JIT_POSTER_DOWNLOAD_TIMEOUT_S` (default 0.8 s). `fetch_poster_image_sync` enforces a **total deadline**, not just a
  per-read timeout; it returns `None` on overrun. On success stores the 512-d vector and logs download/embed milliseconds.

### Background worker

`_background_poster_worker` runs in the FastAPI threadpool and owns its own database connections:

1. Checks the embedding still does not exist.
2. Downloads the poster with a 15-second budget.
3. If CLIP is not loaded, loads it in a daemon thread bounded by `JIT_MODEL_LOAD_TIMEOUT_S` (default 120 s). A timeout
   releases the in-flight key so a later request retries.
4. Embeds, reconnects to the database, and calls `update_poster_embedding`.
5. Always releases the in-flight marker in `finally` and logs `jit.stored` and `jit.background_completed_ms`.

The JIT path does not call `mark_poster_embedding_failed`; failed JIT downloads simply leave `poster_embedding` NULL for
the batch pipeline or a later JIT attempt. The batch poster pipeline does record errors and attempt timestamps.

## In-flight job ownership

`JitCatalogService._inflight_posters` is a process-wide dict:

```text
(tmdb_id, content_type) -> (job_token, monotonic_start_time)
```

- A second request within `JIT_INFLIGHT_TTL_S` (default 300 s) returns `False` and does not schedule another task.
- A marker older than the TTL is reclaimed with a warning and a new token is stored.
- A finishing job removes the marker only if its token still matches, so a stale job cannot delete a newer job's marker.
- The lock is a `threading.Lock`; the job itself runs outside the lock.

This is per process, not per cluster. Multiple `ai-api` replicas can each run their own poster job for the same title.

## Configuration

| Key | Default | Effect |
|---|---|---|
| `JIT_POSTER_DOWNLOAD_TIMEOUT_S` | `0.8` | Warm synchronous poster budget |
| `JIT_COVERS_BUDGET_S` | `1.5` | Overall cover-request seed-resolution budget |
| `JIT_WARMUP_VISION_MODEL_ON_STARTUP` | `false` | Load CLIP during lifespan startup |
| `JIT_RATE_LIMIT_PER_MINUTE` | `30` | Per-IP limit on the three public JIT recommendation POSTs |
| `JIT_MODEL_LOAD_TIMEOUT_S` | `120` | Background CLIP load bound |
| `JIT_INFLIGHT_TTL_S` | `300` | Stale job reclaim threshold |
| `HNSW_EF_SEARCH` | `100` | Per-connection search breadth |
| `HNSW_ITERATIVE_SCAN` | `relaxed_order` | Filtered-query recall mode |

Root Compose passes the first four and the HNSW keys; `JIT_MODEL_LOAD_TIMEOUT_S` and `JIT_INFLIGHT_TTL_S` are read from
the AI `.env` when running the standalone AI Compose stack and otherwise use code defaults.

## Diagnostics

| Log message | Useful fields |
|---|---|
| `JIT item ingested` | `jit.item`, `jit.item_exists`, `jit.backfilled_people`, `jit.tmdb_fetch_ms`, `jit.embed_ms` |
| `JIT item fetch returned nothing` | `jit.item`, `jit.item_exists`, `jit.tmdb_fetch_ms` |
| `JIT poster embedding deferred to background` | `jit.item`, `jit.clip_loaded`, `jit.deferred_to_background`, `jit.background_scheduled` |
| `JIT poster job already in flight` | `jit.inflight_dedup_hit`, `jit.inflight_age_s` |
| `Reclaimed a stale JIT poster job` | `jit.inflight_age_s`, `jit.inflight_ttl_s` |
| `JIT poster embedding stored` | `jit.poster_download_ms`, `jit.embed_ms` |
| `JIT background poster embedding finished` | `jit.stored`, `jit.background_completed_ms` |
| `Vision model load timed out` | `jit.model_load_timeout_s` |

## Related pages

- [AI Recommendation Strategies](recommender.md) — how JIT is invoked by each recommender.
- [AI Ingestion, Schema, and Seeds](ingestion-and-data.md) — batch embedding and HNSW rebuild.
- [AI Data Model](../reference/data-model-ai.md) — vector columns and indexes.
- [AI Service Architecture](../architecture/ai-service.md) — service layering.
