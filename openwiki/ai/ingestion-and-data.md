---
type: reference
title: AI Ingestion, Schema, and Seeds
description: The pgvector catalog schema, ingestion queue lifecycle, TMDB normalization/quality gates, offline build pipelines, HNSW migrations, and small/full seed dump and restore behavior.
tags: [ai, ingestion, schema, seeds, tmdb, hnsw, pgvector]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-1379ddc0e5112dd7bc9fe8db
    resource: repo://apps/ai/app/db/sql/000_core_baseline.sql
  - id: openwiki-source-9ece979f23eb12e18bb47fa0
    resource: repo://apps/ai/app/db/sql/001_ingest_queue_baseline.sql
  - id: openwiki-source-a3173d386dc9e8949e6464f5
    resource: repo://apps/ai/app/pipelines/ingest_catalog.py
  - id: openwiki-source-965ed19aebf46dccd28be71d
    resource: repo://apps/ai/app/repositories/catalog.py
  - id: openwiki-source-09eedfe7e3420ddca0d26e60
    resource: repo://apps/ai/app/repositories/ingest_queue.py
  - id: openwiki-source-60ea4ceeb86c298babae3cb0
    resource: repo://apps/ai/docker-compose.yml
  - id: openwiki-source-374c6a250af3012fde5a920c
    resource: repo://apps/ai/Makefile
  - id: openwiki-source-e619203bdca40453db409aaa
    resource: repo://apps/ai/scripts/build_id_queue.py
  - id: openwiki-source-95b35bfcc6cbb0608cb360ed
    resource: repo://apps/ai/scripts/run_embeddings.py
  - id: openwiki-source-fee09fd3e8e1707ab3dc5388
    resource: repo://apps/ai/scripts/run_ingest.py
  - id: openwiki-source-8ec61fc96c17b1d27b5cdbf0
    resource: repo://apps/ai/scripts/run_poster_embeddings.py
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# AI Ingestion, Schema, and Seeds

The AI database is a self-contained PostgreSQL 16 + pgvector store. It is built in two ways: restored from a gzipped
PostgreSQL seed into an empty data directory, or populated by the offline TMDB ingestion/embedding pipelines. Both end
with the same `catalog_items` shape and HNSW indexes.

## Schema inventory

Schema creation is split between `app/db/sql/000_core_baseline.sql` and `001_ingest_queue_baseline.sql` and executed by
`CatalogRepository.init_schema()` / `IngestQueueRepository.init_schema()` at startup or by `scripts/init_db.py`.

### Catalog tables

| Table | Key columns | Constraints / purpose |
|---|---|---|
| `catalog_items` | PK `(tmdb_id, content_type)`, `title`, `original_title`, `overview`, `original_language`, `release_date`, `vote_average`, `vote_count`, `popularity`, `adult`, `poster_path`, `backdrop_path`, `text_document` | One row per title; `text_embedding vector(384)`, `poster_embedding vector(512)`, `embedding_version`, `poster_embedding_version`, `poster_embedding_error`, `poster_embedding_attempted_at` |
| `catalog_item_genres` | PK `(catalog_tmdb_id, content_type, genre_id)` | Composite FK to `catalog_items` with `ON DELETE CASCADE` |
| `catalog_item_people` | PK `(catalog_tmdb_id, content_type, person_tmdb_id, role_type, character_name)` | Composite FK with cascade; `credit_order` preserves billing |
| `catalog_item_keywords` | PK `(catalog_tmdb_id, content_type, keyword_tmdb_id)` | Composite FK with cascade; `keyword_name` included for text documents |

### User/AI state tables

| Table | Columns | Indexes |
|---|---|---|
| `interactions` | `id` serial PK, `user_id` text, `tmdb_id` bigint, `content_type` default `movie`, `action`, `rating_value`, `created_at` | `idx_interactions_user`, `idx_interactions_item` |
| `conversations` | `id` serial PK, `conversation_id` text, `user_id` text, `role`, `content`, `created_at` | `idx_conversations_conversation_id`, `idx_conversations_owner (conversation_id, user_id)` |
| `ingest_queue` | PK `(tmdb_id, content_type)`, `popularity`, `status`, `attempts`, `last_error`, `skip_reason`, `enqueued_at`, `claimed_at`, `processed_at` | `idx_ingest_queue_status_pop (status, popularity DESC)` |

`ingest_queue.status` is constrained to `pending`, `in_progress`, `done`, `skipped`, `failed`.

### Vector indexes

`001_hnsw_indexes.sql` creates `idx_catalog_text_hnsw` and `idx_catalog_poster_hnsw` with `m=16`,
`ef_construction=64`, plus `idx_people_person`. The bulk rebuild `004` recreates them with
`ef_construction=128` and `maintenance_work_mem='1GB'`. `003` drops them before a large load. See
[AI Data Model](../reference/data-model-ai.md) for the full ER and index rationale.

## Queue lifecycle

`IngestQueueRepository` is the queue contract:

| Operation | SQL behavior |
|---|---|
| `enqueue_candidates` | Batch `INSERT ... ON CONFLICT (tmdb_id, content_type) DO NOTHING`; status `pending`, popularity preserved |
| `claim_next_batch(limit)` | CTE selects `status='pending' ORDER BY popularity DESC LIMIT n FOR UPDATE SKIP LOCKED`, updates to `in_progress`, sets `claimed_at`, increments `attempts` |
| `mark_done` | `status='done'`, `processed_at=now`, clears `last_error` |
| `mark_skipped` | `status='skipped'`, stores `skip_reason`, `processed_at=now` |
| `mark_failed` | `status='failed'` when `attempts >= max_attempts` (5), else back to `pending`; stores `last_error` |
| `reset_stale_in_progress` | `in_progress` rows older than 30 minutes back to `pending` with `claimed_at=NULL` |
| `get_status_counts` | Counts for all five statuses |

The queue is popularity-ordered, not FIFO. A worker claim uses `SKIP LOCKED`, so multiple drain processes can run
without claiming the same row.

## Queue builder

`scripts/build_id_queue.py` downloads TMDB daily export files (gzipped JSON lines) for movie IDs and TV series IDs:

- Finds the latest published export by `HEAD`-checking up to 7 previous days.
- Streams records line by line.
- Drops adult titles, IDs already in `catalog_items`, IDs already in `ingest_queue`, and popularity below
  `--min-popularity`.
- Sorts remaining candidates by popularity and selects `--movies` (default 16000) and `--tv` (default 12000).
- `--dry-run` reports counts without writing.

Default source metadata for the older non-queue crawl is `CATALOG_SOURCES`: TMDB popular/top-rated/now-playing/upcoming/
trending lists plus genre discover endpoints (action, comedy, drama, horror, sci-fi, romance, thriller, animation,
documentary, crime, fantasy for movies; action, comedy, drama, reality, sci-fi, animation, documentary, crime, mystery,
kids for TV).

## Queue ingestion

`scripts/run_ingest.py --queue` drains the queue:

1. Resets stale `in_progress` rows (`--stale-minutes`, default 30).
2. Claims up to `--batch-size` (default 500) rows with `SKIP LOCKED`.
3. Processes with an `asyncio.Semaphore(--concurrency)` (default 12). Each item is one TMDB
   `/{type}/{id}?append_to_response=credits,keywords` call, normalized with `cast_limit=15`.
4. Applies `apply_quality_gate=True`:
   - not adult,
   - title/name nonempty,
   - overview at least 20 non-whitespace characters.
5. Bulk-upserts successful items, marks skips (`skipped`), and marks failures (retry until 5 attempts).
6. On SIGINT/SIGTERM, stops after in-flight work; `finally` returns remaining `in_progress` rows to `pending` and
   decrements their attempt count. A second signal force-exits.

Quality-gate errors and TMDB 404s are terminal skips, not retries. TMDB 429 and other errors are retryable failures. The
run logs per-batch done/skipped/failed counts, rate, remaining queue, and ETA.

## Embedding pipelines

### Text

`scripts/run_embeddings.py`:

- Selects `catalog_items` where `embedding_version IS NULL OR embedding_version < 2`.
- Processes `--batch-size` (default 256) at a time, building documents and normalizing vectors.
- Batch-updates `text_document`, `text_embedding`, and `embedding_version`.
- Logs throughput and ETA; `--limit` caps total items.

### Poster

`scripts/run_poster_embeddings.py`:

- Selects rows with `poster_path` whose `poster_embedding` is NULL/stale, respecting `--retry-failed`; otherwise rows
  attempted within the last 24 hours are skipped.
- Downloads images concurrently with `--concurrency` (default 10), `--image-size w342`, caching to
  `--posters-dir` if set.
- Batch size defaults to 50; CLIP embeds successes and batch-updates vectors.
- Batch-marks failures with `poster_embedding_error` and `poster_embedding_attempted_at`.
- Gives clean SIGINT/SIGTERM handling and a final embedded/failed summary.

## HNSW lifecycle

`make offline-build` orders the operations as:

```text
db-up -> db-init -> hnsw-drop -> queue-build -> ingest -> embed-all -> hnsw-rebuild -> catalog-stats
```

`hnsw-drop` runs `migrations/003_drop_hnsw_for_bulk_load.sql`; `hnsw-rebuild` runs
`migrations/004_rebuild_hnsw_after_bulk.sql`. Both must run outside a transaction because they use
`CREATE/DROP INDEX CONCURRENTLY`; the Makefile invokes `psql` directly, which runs each statement outside an explicit
transaction.

## Seeds

### Small seed

`apps/ai/data/seed/cinebox_seed.sql.gz` is restored by PostgreSQL only when `/var/lib/postgresql/data` is empty
(`docker-entrypoint-initdb.d`). The same directory contains `00_init_test_db.sql`, which creates `cinebox_ai_test` and
enables pgvector there. Standard root Compose mounts `./apps/ai/data/seed` and `./data/pgdata`.

### Full seed

`apps/ai/data/seed-full/cinebox_seed_full.sql.gz` is the full catalog (README: ~32,671 titles). Root full mode mounts
`./data/pgdata-full` and `./apps/ai/data/seed-full` via `docker-compose.ai-full.yml`; the standalone `apps/ai` full
override mounts `./data/pgdata` and `./data/seed-full`.

`scripts/download_seed.py`:

- Defaults: repo `bneayoub/ft_transcendence`, tag `ai-seed-v2`, asset `cinebox_seed_full.sql.gz`,
  destination `data/seed-full/cinebox_seed_full.sql.gz`, SHA-256 pinned in the script.
- Cache hit when the destination hash matches.
- Public anonymous download; token (`GITHUB_TOKEN`/`GH_TOKEN`) API fallback; `gh release download` fallback.
- Strips Authorization on cross-host/signed redirects, downloads to `.tmp`, verifies SHA-256, atomically renames.

Seed restore replaces the catalog and does **not** carry users' interactions or conversations. The `dump-seed` and
`dump-seed-full` targets explicitly exclude `conversations` and `interactions` table data.

## Make targets

| Target | Command / effect |
|---|---|
| `db-up` / `db-down` | Start/stop `ai-db` and Redis only |
| `db-init` | `scripts/init_db.py` creates catalog + queue schema |
| `db-shell` | `psql` into `ai-db` |
| `queue-build` | `scripts/build_id_queue.py --movies 16000 --tv 12000` |
| `queue-status` | Queue counts by status |
| `ingest` | `scripts/run_ingest.py --queue --concurrency 12 --batch-size 500 --stale-minutes 30` |
| `embed-text` | `scripts/run_embeddings.py --batch-size 256` |
| `embed-posters` | `scripts/run_poster_embeddings.py --batch-size 50 --concurrency 10 --image-size w342` |
| `embed-all` | text then posters |
| `hnsw-drop` / `hnsw-rebuild` | Run migrations 003 / 004 |
| `catalog-stats` | Catalog count, text/poster vector counts, HNSW index names |
| `pipeline-status` | Queue + catalog stats |
| `offline-build CONFIRM=1` | Full ordered rebuild; refuses without `CONFIRM=1` |
| `offline-smoke-test` | 10-title end-to-end run in `cinebox_ai_test_pipeline` |
| `crawl` | Legacy `run_ingest.py --persist --pages 1` |
| `dump-seed` / `dump-seed-full` | Export catalog seed, excluding interactions/conversations |
| `seed-download` | Download/verify full seed |
| `bench` | `scripts/bench_hnsw.py --column text_embedding --queries 200 --k 10` |
| `weights-calibrate` | Offline synthetic interaction-weight experiment; writes under `data/weight_calibration` |
| `freeze-seed` / `freeze-full` | Stats + dump |

`offline-smoke-test` drops and recreates only `cinebox_ai_test_pipeline`, then runs queue build, ingest, text/poster
embeddings, HNSW rebuild, and status. It leaves the smoke DB for inspection and resets it on the next run.

### Offline interaction-weight calibration

`make weights-calibrate` runs `python -m tools.weight_calibration.cli` on the host virtualenv with a 3,000-title catalog
sample, 300 synthetic users, 40 unseen future candidates per user, seed 42, and output under `data/weight_calibration/`.
The experiment is offline: it reads catalog embeddings only, writes canonical JSONL datasets and a versioned artifact, and
is not imported by the FastAPI runtime or copied into the production image. The generated directory is Git-ignored.

The `make test` target now also mounts `./tools` into the container so the calibration test modules can import the package.
Those tests need the dev extras (including `scikit-learn`) and skip when the tools package or dev dependencies are absent,
as in the production Docker test image. Use `make setup-dev` and `make test-local` for the full calibration suite.

## Related pages

- [AI Embeddings and JIT Enrichment](embeddings-and-jit.md) — model details and JIT path.
- [AI Data Model](../reference/data-model-ai.md) — full table/index reference.
- [Object Storage and Seed Data](../devops/storage-and-seeds.md) — SeaweedFS and seed download.
- [AI Service Architecture](../architecture/ai-service.md) — runtime layering.
