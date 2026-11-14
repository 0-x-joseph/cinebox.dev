---
type: reference
title: Data Model Reference
description: Index of the two database schemas and the cross-service identity keys that connect Django and the AI service.
tags: [data-model, database, django, postgresql, pgvector, schema]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-e072e8e4e8129b1d76a0c215
    resource: repo://apps/ai/app/api/routes/interactions.py
  - id: openwiki-source-1379ddc0e5112dd7bc9fe8db
    resource: repo://apps/ai/app/db/sql/000_core_baseline.sql
  - id: openwiki-source-9ece979f23eb12e18bb47fa0
    resource: repo://apps/ai/app/db/sql/001_ingest_queue_baseline.sql
  - id: openwiki-source-7ee6558dd005f397ee18e838
    resource: repo://apps/ai/migrations/001_hnsw_indexes.sql
  - id: openwiki-source-bb8118d6a2bad0e1cae68f0b
    resource: repo://apps/ai/migrations/004_rebuild_hnsw_after_bulk.sql
  - id: openwiki-source-555ae95071efa260695b7326
    resource: repo://backend/apps/ai_gateway/models.py
  - id: openwiki-source-8af7756e9d703930b86367f1
    resource: repo://backend/apps/demo_data/models.py
  - id: openwiki-source-ffe42710b8078c1627e04572
    resource: repo://backend/apps/media/models.py
  - id: openwiki-source-3262c44c2bc76bbbe07b44f9
    resource: repo://backend/apps/preferences/models.py
  - id: openwiki-source-568dcb2f10e25ca5a5cac8bb
    resource: repo://backend/apps/preferences/services.py
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# Data Model Reference

CineBox uses two independent PostgreSQL databases:

| Store | Contents | Full reference |
|---|---|---|
| `backend-db` | Users/auth, media cache, social graph, posts/votes/reactions, ratings, watchlists, notifications/activity, chat, AI outbox, GDPR exports, demo-seed ledger, framework tables | [Backend Data Model Reference](data-model-backend.md) |
| `ai-db` | pgvector catalog + child tables, interactions, conversations, ingest queue, HNSW indexes | [AI Data Model Reference](data-model-ai.md) |

There are **no database-level foreign keys between them**. The AI service never reads Django tables, and Django never
queries `ai-db`; all coupling is HTTP plus copied key values.

## Cross-service identity keys

| Concept | Django | AI | Join rule |
|---|---|---|---|
| User | `User.id` UUID | `interactions.user_id`, `conversations.user_id` text | String equality only; no FK |
| Title | `Media.id` = `<tmdb_id>_<media_type>`; `Media.tmdb_id` + `Media.media_type` | `catalog_items.(tmdb_id, content_type)` | Composite logical key; no FK |
| Rating | `MediaPreference.rate` 1.0–5.0 | `interactions.rating_value` 0–10 | Not normalized in the schema; the backend doubles the media rating when it writes the outbox row |
| Content type | `Media.media_type` `movie`/`tv` | `catalog_items.content_type` `movie`/`tv` | Same vocabulary, no shared enum or DB constraint on the AI side |
| Interaction | `ai_gateway.Interaction` outbox row | `interactions` table | Celery imports outbox rows through `POST /ai/data/import?format=json` |

Consequences:

- Deleting a Django user does **not** cascade into AI interactions or conversations. The AI data must be handled
  separately; GDPR export/delete behavior is described on
  [Privacy and GDPR Data Exports](../workflows/privacy-and-data-exports.md).
- Restoring an AI catalog seed does not restore user history; the seed dumps exclude `interactions` and `conversations`.
- A `Media` row and its AI catalog counterpart can drift (title, poster, vote average) because AI ingestion is a separate
  pipeline and `Media` is write-once.

## Bridge: the AI outbox

The only durable backend→AI write path is the Django `Interaction` outbox:

- `user_id` is a Char(36) copy of the Django UUID, not an FK.
- `tmdb_id`, `content_type`, and `action` identify the event; `rating_value` is 0–10.
- `delivered`, `attempts`, `available_at`, `claim_token`, `claimed_until`, and `processing` implement lease-based delivery
  with a 120-second claim, 5-attempt cap, and exponential retry.
- Delivery is at-least-once; the AI `interactions` table has no uniqueness, so duplicates are possible.

See [AI Gateway Backend](../backend/ai-gateway.md) for the state machine.

## Schema shape summaries

### Django

`User` (UUID pk) anchors the graph: Follow/Block, Posts/PostVotes, Reactions, MediaPreferences, Watchlists/Items,
Conversations/Participants/Messages, Notifications, Activity, ExportRequests, and (indirectly) the AI outbox. `Media` is a
write-once cache keyed by `<tmdb_id>_<media_type>`. Demo data adds `SeedBatch`/`SeedRecord`, whose unique
`(content_type, object_id)` ledger ensures a real object is never claimed twice. Only the user follow counters are
denormalized columns; post votes, replies, watchlist counts, unread counts, and rating stats are derived or cached.

### AI

`catalog_items` uses the composite primary key `(tmdb_id, content_type)` and stores 384-d text and 512-d poster vectors.
`catalog_item_genres`, `catalog_item_people`, and `catalog_item_keywords` are composite-FK children with `ON DELETE
CASCADE`. `interactions` and `conversations` are user-keyed tables with no catalog FK; `ingest_queue` is the resumable
popularity-ordered ingestion queue with `pending/in_progress/done/skipped/failed` states.

HNSW indexes use cosine operator classes with `m=16`; `ef_construction` is 64 in the initial migration and 128 after the
bulk rebuild. `interactions` is indexed by user and by item, and `conversations` by conversation and
`(conversation, user)` for ownership scoping.

## Related pages

- [Backend Data Model Reference](data-model-backend.md) — every Django model, constraint, index, soft delete, and field
  table.
- [AI Data Model Reference](data-model-ai.md) — full pgvector schema, HNSW parameters, migrations, and query patterns.
- [Django Backend Architecture](../architecture/backend.md) — app boundaries.
- [FastAPI AI Service Architecture](../architecture/ai-service.md) — schema initialization and embedding versions.
- [API Endpoint Reference](api-endpoints.md) — routes that read and write these tables.
