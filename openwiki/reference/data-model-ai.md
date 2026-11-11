---
type: reference
title: AI Data Model Reference
description: Full pgvector schema — catalog and child tables, vector columns, interactions, conversations, ingest queue, every index including HNSW, migration lifecycle, and embedding-version semantics.
tags: [ai, data-model, pgvector, schema, hnsw, indexes, migrations]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T23:48:54.228Z
sources:
  - id: openwiki-source-de9136eb628004258137fa99
    resource: repo://apps/ai/app/core/db.py
  - id: openwiki-source-1379ddc0e5112dd7bc9fe8db
    resource: repo://apps/ai/app/db/sql/000_core_baseline.sql
  - id: openwiki-source-9ece979f23eb12e18bb47fa0
    resource: repo://apps/ai/app/db/sql/001_ingest_queue_baseline.sql
  - id: openwiki-source-965ed19aebf46dccd28be71d
    resource: repo://apps/ai/app/repositories/catalog.py
  - id: openwiki-source-09eedfe7e3420ddca0d26e60
    resource: repo://apps/ai/app/repositories/ingest_queue.py
  - id: openwiki-source-8b11c3cb13ba9b493c2c6922
    resource: repo://apps/ai/app/services/embedder.py
  - id: openwiki-source-7ee6558dd005f397ee18e838
    resource: repo://apps/ai/migrations/001_hnsw_indexes.sql
  - id: openwiki-source-d7ad16566b290f10c76319e6
    resource: repo://apps/ai/migrations/002_ingest_queue.sql
  - id: openwiki-source-adfab0799ad3762cca96fb1e
    resource: repo://apps/ai/migrations/003_drop_hnsw_for_bulk_load.sql
  - id: openwiki-source-bb8118d6a2bad0e1cae68f0b
    resource: repo://apps/ai/migrations/004_rebuild_hnsw_after_bulk.sql
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# AI Data Model Reference

The AI database is PostgreSQL 16 with the `vector` extension. It has seven tables: four catalog tables, `interactions`,
`conversations`, and `ingest_queue`. There are no foreign keys to the Django database; identity is the Django UUID string
plus `(tmdb_id, content_type)`.

## ER diagram

```mermaid
erDiagram
    catalog_items ||--o{ catalog_item_genres : "tmdb_id+content_type"
    catalog_items ||--o{ catalog_item_people : "tmdb_id+content_type"
    catalog_items ||--o{ catalog_item_keywords : "tmdb_id+content_type"
    catalog_items {
        bigint tmdb_id PK
        varchar content_type PK
        text title
        text original_title
        text overview
        varchar original_language
        text release_date
        double vote_average
        int vote_count
        double popularity
        int adult
        text poster_path
        text backdrop_path
        text text_document
        vector text_embedding "384"
        vector poster_embedding "512"
        int embedding_version
        int poster_embedding_version
        text poster_embedding_error
        timestamp poster_embedding_attempted_at
    }
    catalog_item_genres {
        bigint catalog_tmdb_id PK,FK
        varchar content_type PK,FK
        int genre_id PK
    }
    catalog_item_people {
        bigint catalog_tmdb_id PK,FK
        varchar content_type PK,FK
        bigint person_tmdb_id PK
        text person_name
        varchar role_type PK
        text character_name PK
        int credit_order
    }
    catalog_item_keywords {
        bigint catalog_tmdb_id PK,FK
        varchar content_type PK,FK
        bigint keyword_tmdb_id PK
        text keyword_name
    }
    interactions {
        serial id PK
        text user_id
        bigint tmdb_id
        varchar content_type
        varchar action
        double rating_value
        timestamp created_at
    }
    conversations {
        serial id PK
        text conversation_id
        text user_id
        varchar role
        text content
        timestamp created_at
    }
    ingest_queue {
        bigint tmdb_id PK
        varchar content_type PK
        real popularity
        varchar status
        int attempts
        text last_error
        text skip_reason
        timestamptz enqueued_at
        timestamptz claimed_at
        timestamptz processed_at
    }
```

`interactions`, `conversations`, and `ingest_queue` have no relationship to the catalog tables — they reference TMDB ids
and user ids as plain values. A catalog row can be removed without affecting user history, and vice versa.

## `catalog_items`

Created by `000_core_baseline.sql` (`CREATE TABLE IF NOT EXISTS`) through `CatalogRepository.init_schema()` or
`scripts/init_db.py`.

| Column | Type | Notes | 
|---|---|---|
| `tmdb_id` | `BIGINT NOT NULL` | Part of PK |
| `content_type` | `VARCHAR(10) NOT NULL` | `movie` or `tv`; part of PK; **no CHECK constraint** |
| `title` | `TEXT NOT NULL` | TMDB title/name |
| `original_title` | `TEXT NOT NULL` | TMDB original title/name |
| `overview` | `TEXT NOT NULL` | Empty string allowed at the DB; ingest quality gate requires ≥20 trimmed chars |
| `original_language` | `VARCHAR(10)` | Nullable |
| `release_date` | `TEXT` | Stored as text, not `date`; analytics uses `SUBSTRING(release_date,1,4)` |
| `vote_average` | `DOUBLE PRECISION` | Nullable |
| `vote_count` | `INTEGER` | Nullable |
| `popularity` | `DOUBLE PRECISION` | Nullable; fallback ordering |
| `adult` | `INTEGER NOT NULL` | 0/1 |
| `poster_path` | `TEXT` | Relative TMDB path or absolute URL |
| `backdrop_path` | `TEXT` | Same |
| `text_document` | `TEXT` | The exact document that was embedded |
| `text_embedding` | `vector(384)` | `all-MiniLM-L6-v2`, normalized |
| `poster_embedding` | `vector(512)` | CLIP ViT-B-32 |
| `embedding_version` | `INTEGER` | `2` = current title-last formulation; `1` = legacy title-first |
| `poster_embedding_version` | `INTEGER` | `1` = current CLIP formulation |
| `poster_embedding_error` | `TEXT` | Last batch-pipeline failure |
| `poster_embedding_attempted_at` | `TIMESTAMP` | Retry scheduling |

PK: `(tmdb_id, content_type)`. There is no separate surrogate id. The migration also normalizes existing data: poster
vectors whose `poster_embedding_version` is NULL are cleared for duplicate movie/TV ids, then any remaining non-null
poster vector is stamped version 1.

### Vector/version semantics

- **Text:** `run_embeddings.py` selects `embedding_version IS NULL OR embedding_version < 2`. A NULL text vector with a
  non-null version is theoretically possible but not produced by the pipeline. JIT insert sets version 2.
- **Poster:** `run_poster_embeddings.py` selects rows with `poster_path` and no current vector. `poster_embedding_version`
  is set to 1 on success. NULL `poster_embedding` means "not embedded", not "no poster": a row can have a poster path and
  no vector while a background job is pending.
- **HNSW does not index NULLs.** Rows without a vector are simply absent from the ANN graph; queries still filter
  `text_embedding IS NOT NULL`.
- **Re-embedding** is version-driven, not timestamp-driven. Changing the document template requires bumping the version
  constant in the embedder so the pipeline reselects rows.

## Child tables

### `catalog_item_genres`

| Column | Type | Constraint |
|---|---|---|
| `catalog_tmdb_id` | `BIGINT NOT NULL` | PK part, FK |
| `content_type` | `VARCHAR(10) NOT NULL` | PK part, FK |
| `genre_id` | `INTEGER NOT NULL` | PK part |

PK `(catalog_tmdb_id, content_type, genre_id)`; FK `(catalog_tmdb_id, content_type) → catalog_items(tmdb_id, content_type)
ON DELETE CASCADE`. Genre **names** are not stored; `app/services/embedder.py::GENRE_MAP` resolves ids to names at read
time and unknown ids become `Genre <id>`.

### `catalog_item_people`

| Column | Type | Constraint |
|---|---|---|
| `catalog_tmdb_id` | `BIGINT NOT NULL` | PK part, FK |
| `content_type` | `VARCHAR(10) NOT NULL` | PK part, FK |
| `person_tmdb_id` | `BIGINT NOT NULL` | PK part |
| `person_name` | `TEXT NOT NULL` | |
| `role_type` | `VARCHAR(50) NOT NULL` | PK part; `cast` or `crew` |
| `character_name` | `TEXT NOT NULL DEFAULT ''` | PK part; director rows use `Director` |
| `credit_order` | `INTEGER` | Billing order; text documents use the first 5 cast by this value |

PK `(catalog_tmdb_id, content_type, person_tmdb_id, role_type, character_name)`. The same person can appear as both cast
and crew (different `role_type`), and a person with multiple characters gets multiple rows. FK cascades with the parent.

### `catalog_item_keywords`

| Column | Type | Constraint |
|---|---|---|
| `catalog_tmdb_id` | `BIGINT NOT NULL` | PK part, FK |
| `content_type` | `VARCHAR(10) NOT NULL` | PK part, FK |
| `keyword_tmdb_id` | `BIGINT NOT NULL` | PK part |
| `keyword_name` | `TEXT NOT NULL` | Used in text documents |

PK `(catalog_tmdb_id, content_type, keyword_tmdb_id)`; cascading FK.

## `interactions`

| Column | Type | Notes |
|---|---|---|
| `id` | `SERIAL` | PK |
| `user_id` | `TEXT NOT NULL` | Django UUID string, no FK |
| `tmdb_id` | `BIGINT NOT NULL` | |
| `content_type` | `VARCHAR(10) NOT NULL DEFAULT 'movie'` | Added/backfilled by the baseline; no CHECK |
| `action` | `VARCHAR(50) NOT NULL` | 12 values accepted by the API |
| `rating_value` | `DOUBLE PRECISION` | Required only for `rate`, 0–10 |
| `created_at` | `TIMESTAMP DEFAULT CURRENT_TIMESTAMP` | |

Indexes:

- `idx_interactions_user (user_id)` — user history, profile centroid seeds, interaction export.
- `idx_interactions_item (tmdb_id, content_type)` — co-occurrence joins and per-title lookups.

The baseline drops the legacy `media_type` column and re-adds `content_type`, so older dumps are upgraded in place. There
is no unique constraint; repeated identical events are allowed and can be imported repeatedly.

## `conversations`

| Column | Type | Notes |
|---|---|---|
| `id` | `SERIAL` | PK |
| `conversation_id` | `TEXT NOT NULL` | Client-visible UUID string |
| `user_id` | `TEXT NOT NULL` | Owner |
| `role` | `VARCHAR(20) NOT NULL` | `user`, `assistant`, `system` |
| `content` | `TEXT NOT NULL` | |
| `created_at` | `TIMESTAMP DEFAULT CURRENT_TIMESTAMP` | |

Indexes:

- `idx_conversations_conversation_id (conversation_id)` — message fetch.
- `idx_conversations_owner (conversation_id, user_id)` — ownership-scoped history; prevents a colliding UUID from reading
  another user's turns.

## `ingest_queue`

| Column | Type | Notes |
|---|---|---|
| `tmdb_id` | `BIGINT NOT NULL` | PK part |
| `content_type` | `VARCHAR(10) NOT NULL` | PK part; `CHECK IN ('movie','tv')` |
| `popularity` | `REAL NOT NULL DEFAULT 0` | Claim ordering |
| `status` | `VARCHAR(20) NOT NULL DEFAULT 'pending'` | `CHECK IN ('pending','in_progress','done','skipped','failed')` |
| `attempts` | `INTEGER NOT NULL DEFAULT 0` | Max 5 before terminal failure |
| `last_error` | `TEXT` | |
| `skip_reason` | `TEXT` | Quality-gate/404 reason |
| `enqueued_at` | `TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP` | |
| `claimed_at` | `TIMESTAMPTZ` | Set on claim, cleared by stale reset |
| `processed_at` | `TIMESTAMPTZ` | Done/skipped timestamp |

PK `(tmdb_id, content_type)`; index `idx_ingest_queue_status_pop (status, popularity DESC)`.

The queue is created either by `001_ingest_queue_baseline.sql` or the parameterized template in
`initialize_ingest_queue_schema`; the table name must be a valid identifier because it is interpolated.

## Indexes and the queries they serve

| Index | Definition | Used by |
|---|---|---|
| `catalog_items_pkey` | `(tmdb_id, content_type)` | Detail lookup, upsert conflict target, child FK checks |
| `idx_catalog_text_hnsw` | HNSW `text_embedding vector_cosine_ops`, `m=16`, `ef_construction=64` → `128` after rebuild | `ORDER BY text_embedding <=> query LIMIT k` in by-description, for-you profile, RAG chat |
| `idx_catalog_poster_hnsw` | HNSW `poster_embedding vector_cosine_ops`, `m=16`, `ef_construction=64` → `128` | `ORDER BY poster_embedding <=> average LIMIT k` in by-covers |
| `idx_people_person` | B-tree `(person_tmdb_id)` | By-cast join; the child PK cannot serve a lookup by person alone |
| `catalog_item_genres_pkey` | `(catalog_tmdb_id, content_type, genre_id)` | Genre joins by parent; genre analytics groups by `genre_id` (seq scan at small scale) |
| `catalog_item_people_pkey` | `(catalog_tmdb_id, content_type, person_tmdb_id, role_type, character_name)` | Seed people lookup (`catalog_tmdb_id` prefix) |
| `catalog_item_keywords_pkey` | `(catalog_tmdb_id, content_type, keyword_tmdb_id)` | Document construction |
| `idx_interactions_user` | `(user_id)` | Recent history, export, centroid seeds |
| `idx_interactions_item` | `(tmdb_id, content_type)` | Co-occurrence scoring |
| `idx_conversations_conversation_id` | `(conversation_id)` | Message list |
| `idx_conversations_owner` | `(conversation_id, user_id)` | Owner-scoped history |
| `idx_ingest_queue_status_pop` | `(status, popularity DESC)` | `claim_next_batch`, status counts |

Popularity fallbacks (`ORDER BY popularity DESC`) and analytics aggregations have **no dedicated index**; they are
sequential scans, which is acceptable at 6K–33K rows.

## HNSW parameters

`001_hnsw_indexes.sql` (initial):

```sql
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_catalog_text_hnsw
    ON catalog_items USING hnsw (text_embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_catalog_poster_hnsw
    ON catalog_items USING hnsw (poster_embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_people_person
    ON catalog_item_people (person_tmdb_id);
```

`004_rebuild_hnsw_after_bulk.sql` (full catalog):

```sql
SET maintenance_work_mem = '1GB';
SET max_parallel_maintenance_workers = 4;

DROP INDEX CONCURRENTLY IF EXISTS idx_catalog_text_hnsw;
DROP INDEX CONCURRENTLY IF EXISTS idx_catalog_poster_hnsw;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_catalog_text_hnsw
    ON catalog_items USING hnsw (text_embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 128);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_catalog_poster_hnsw
    ON catalog_items USING hnsw (poster_embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 128);
```

Query-time recall is set per connection in `app/core/db.py`:

```sql
SET hnsw.ef_search = 100;
SET hnsw.iterative_scan = 'relaxed_order';
```

`iterative_scan` requires pgvector ≥0.8 and is skipped with an info log otherwise. `ef_search` failures are warnings, not
connection failures. `m=16` and `ef_construction` are build-time only; changing them requires an index rebuild.

## Migration lifecycle

| File | Effect | Transaction constraint |
|---|---|---|
| `000_core_baseline.sql` | Extension, four catalog tables, interactions, conversations, indexes, poster-version normalization | Runs in repository `init_schema()` |
| `001_ingest_queue_baseline.sql` | Parameterized `ingest_queue` + status/popularity index | Runs in `IngestQueueRepository.init_schema()` |
| `001_hnsw_indexes.sql` | Initial HNSW + people index | `CREATE INDEX CONCURRENTLY` must run outside a transaction |
| `002_ingest_queue.sql` | Concrete `ingest_queue` for existing DBs | Plain DDL |
| `003_drop_hnsw_for_bulk_load.sql` | Drops both HNSW indexes before bulk load | `DROP INDEX CONCURRENTLY`, outside a transaction |
| `004_rebuild_hnsw_after_bulk.sql` | Rebuilds with `ef_construction=128`, analyzes | `DROP/CREATE INDEX CONCURRENTLY`, outside a transaction |

`make offline-build` runs `db-init → hnsw-drop → queue-build → ingest → embed-all → hnsw-rebuild`, so the expensive graph
maintenance happens once on the complete dataset. `make hnsw-drop`/`hnsw-rebuild` invoke `psql` directly, which runs each
statement outside an explicit transaction.

## Data-access patterns

| Repository method | Query shape | Index dependence |
|---|---|---|
| `get_item(tmdb_id, content_type)` | PK equality | `catalog_items_pkey` |
| `search_by_text(vector, limit, floor, type)` | `ORDER BY text_embedding <=> vector LIMIT` + optional type/floor | `idx_catalog_text_hnsw`; type filter can starve results, mitigated by floors/ladder |
| `recommend_by_profile_embedding` | Same ANN query with `NOT (tmdb_id,content_type) IN seen` | HNSW + post-filter |
| `recommend_by_covers` | Average of 1–3 poster vectors, ANN query, excludes seeds and numeric ids | `idx_catalog_poster_hnsw` |
| `recommend_by_cast` | Seed people CTE, join `catalog_item_people` on `person_tmdb_id`, group by item | `idx_people_person`, people PK |
| `recent_interactions` / export | `WHERE user_id = %s ORDER BY created_at DESC LIMIT` | `idx_interactions_user` (sort is not indexed) |
| `get_user_interacted_keys` | Distinct `(tmdb_id, content_type)` by user | `idx_interactions_user` |
| `item_cooccurrences` | Join positive interactions by seed titles, group by candidate | `idx_interactions_item` |
| `get_history` | `WHERE conversation_id=%s AND user_id=%s ORDER BY created_at` | `idx_conversations_owner` |
| `claim_next_batch` | CTE `WHERE status='pending' ORDER BY popularity DESC FOR UPDATE SKIP LOCKED` | `idx_ingest_queue_status_pop` |
| `get_catalog_analytics` | Aggregations over catalog/genres/year | Sequential scans by design |

## Constraints and integrity notes

- No CHECK on `catalog_items.content_type` or `interactions.content_type`; application validation is the only guard.
- No CHECK on `interactions.action` or `rating_value`; import validation and API serializers enforce the vocabulary.
- `rating_value` is nullable even for `rate` at the DB level.
- There is no unique constraint on interactions or conversations; duplicates are possible.
- Child tables cascade on catalog delete, but deleting a catalog row leaves interaction history orphaned intentionally.
- Seed dumps exclude `interactions` and `conversations` data; restoring a catalog seed does not restore user history.
- `ingest_queue` is not part of catalog seeding and is rebuilt by `build_id_queue.py`.

## Related pages

- [AI Ingestion, Schema, and Seeds](../ai/ingestion-and-data.md) — pipeline and seed lifecycle.
- [AI Embeddings and JIT Enrichment](../ai/embeddings-and-jit.md) — model versions and document construction.
- [AI Recommendation Strategies](../ai/recommender.md) — queries that consume these indexes.
- [Data Model Reference](data-model.md) — cross-service key overview and Django model index.
