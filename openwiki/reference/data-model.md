---
type: reference
title: Data Model Reference
description: Complete persisted model and table inventory for the Django application database and the separate pgvector AI database, with constraints, indexes, relationships, and cross-service key conventions.
tags: [data-model, database, django, postgresql, pgvector, schema]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T22:11:38.356Z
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
  - id: openwiki-source-d403a1c6c11aaa5b313c50b1
    resource: repo://backend/apps/chat/models.py
  - id: openwiki-source-8af7756e9d703930b86367f1
    resource: repo://backend/apps/demo_data/models.py
  - id: openwiki-source-ffe42710b8078c1627e04572
    resource: repo://backend/apps/media/models.py
  - id: openwiki-source-af4dd44f4b2b662184b16d2b
    resource: repo://backend/apps/posts/models.py
  - id: openwiki-source-3262c44c2bc76bbbe07b44f9
    resource: repo://backend/apps/preferences/models.py
  - id: openwiki-source-568dcb2f10e25ca5a5cac8bb
    resource: repo://backend/apps/preferences/services.py
  - id: openwiki-source-a4a679973007069a1833dab6
    resource: repo://backend/apps/social/models.py
  - id: openwiki-source-3d3471dbd35b94b2bcc4316d
    resource: repo://backend/apps/users/models.py
  - id: openwiki-source-399891f63011e52f4cdb331f
    resource: repo://backend/apps/watchlists/models.py
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---

# Data Model Reference

CineBox uses two independent PostgreSQL databases. `backend-db` holds the Django application schema; `ai-db` holds the
vector catalog and AI interaction/chat state. There are **no database-level foreign keys between them**. Identity crosses
the boundary as strings: a Django user UUID and a TMDB identity `(tmdb_id, content_type)` (the Django `Media.id` is the
composed string `<tmdb_id>_<media_type>`).

## Django application database

The Django schema also contains framework tables not listed here: `auth_*`, `django_admin_log`, `django_content_type`,
`django_session`, `django_celery_results_*`, allauth email/social tables, SimpleJWT blacklist, and dj-rest-auth passkey
tables. The tables below are the project-owned models.

### ER overview

```mermaid
erDiagram
    USER ||--o{ FOLLOW : "follower / following"
    USER ||--o{ BLOCK : "blocker / blocked"
    USER ||--o{ POST : author
    MEDIA ||--o{ POST : media
    POST ||--o{ POST : "parent / root"
    USER ||--o{ POSTVOTE : votes
    POST ||--o{ POSTVOTE : receives
    USER ||--o{ REACTION : reacts
    MEDIA ||--o{ REACTION : receives
    USER ||--o{ MEDIAPREFERENCE : rates
    MEDIA ||--o{ MEDIAPREFERENCE : rated
    USER ||--o{ WATCHLIST : owns
    WATCHLIST ||--o{ WATCHLISTITEM : contains
    MEDIA ||--o{ WATCHLISTITEM : "in list"
    USER ||--o{ CONVERSATIONPARTICIPANT : joins
    CONVERSATION ||--o{ CONVERSATIONPARTICIPANT : has
    CONVERSATION ||--o{ MESSAGE : contains
    USER ||--o{ MESSAGE : sends
    USER ||--o{ NOTIFICATION : "recipient / actor"
    USER ||--o{ ACTIVITY : generates
    USER ||--o{ EXPORTREQUEST : requests
    SEEDBATCH ||--o{ SEEDRECORD : owns
```

### Accounts and profiles

**`User`** (`apps/users/models.py`) extends `AbstractUser` with a UUID primary key.

| Field | Type / constraint |
|---|---|
| `id` | UUID primary key, generated |
| `avatar` | URL, max 500, nullable |
| `avatar_key` | Char(255), default empty; storage key for the public avatar object |
| `bio` | Text |
| `date_of_birth` | Date, nullable |
| `display_name` | Char(50), default empty |
| `is_private` | Boolean, default false |
| `language` | Char(10), default `en` |
| `timezone` | Char(50), default `UTC` |
| `followers_count`, `following_count` | Integer counters maintained by `social.signals` |
| `last_active` | DateTime, auto-updated |
| `created_at`, `updated_at` | DateTime |

Inherited fields include `username` (unique), `email`, `password`, `is_active`, `is_staff`, `is_superuser`, and the usual
date fields. `is_email_verified` is a property backed by allauth's `EmailAddress`, not a column.

### Media catalog

**`Media`** (`apps/media/models.py`) caches TMDB data locally.

| Field | Type / constraint |
|---|---|
| `id` | Char(32) primary key; auto-filled as `"{tmdb_id}_{media_type}"` on save |
| `tmdb_id` | Integer |
| `adult` | Boolean, default false |
| `media_type` | `movie` or `tv` |
| `title` | Char(255) |
| `overview` | Text, nullable |
| `poster_path`, `backdrop_path` | URL, nullable |
| `release_date` | Date, nullable |
| `genres` | JSON list |
| `vote_average` | Float, nullable |
| `created_at`, `updated_at` | DateTime |

Constraints: `unique_tmdb_media_type` on `(tmdb_id, media_type)`; index on `(tmdb_id, media_type)`.

### Social graph

**`Follow`**: `follower` and `following` FKs to `User` (`CASCADE`), `created_at` auto-updated. `unique_together`
`(follower, following)`, ordering `-created_at`, indexes on `(follower, -created_at)` and `(following, -created_at)`.
`clean()` rejects self-follow and `save()` always calls `full_clean()`.

**`Block`**: `blocker` and `blocked` FKs, optional `reason` (255), `created_at`. Constraints `unique_block` on
`(blocker, blocked)` and `no_self_block` (`blocker != blocked`); indexes on each side.

### Activity and notifications

**`Activity`**: nullable `user` FK, nullable `session` Char(200), `event_type` (choices in `activity/choices.py`),
`timestamp`, `properties` JSON, `context` JSON. Ordering `-timestamp`; indexes `(user, -timestamp)` and
`(event_type, -timestamp)`. A null user intentionally supports anonymous events.

**`Notification`**: `recipient` FK, nullable `actor` FK, generic `target` via `content_type` + `object_id` (max 36),
`event_type` (`follow`, `like`, `reply`, `mention`, `export_link_emailed`), `read`, `timestamp`. Constraints:

- `unique_notification_event` on `(recipient, actor, event_type, content_type, object_id)`.
- `unique_system_notification_event` on `(recipient, event_type, content_type, object_id)` when `actor IS NULL`.

Indexes: `(recipient, read, timestamp)` and `(object_id, content_type)`.

### Posts, votes, reactions, ratings

**`Post`**: `author` and `media` FKs, nullable `parent` and `root` self-FKs, `path` Char(512), `depth` small int,
`title` Char(300), `body` Text, `is_deleted`, timestamps. Indexes: `(root, path)`, `(root, depth)`,
`(parent, created_at)`, `(author, -created_at)`, `(media, -created_at)`, `(media, parent, -created_at)`. Top-level means
`parent_id IS NULL`; deletion is soft (`is_deleted`).

**`Reaction`**: `user`, `kind` (`like`/`dislike`), `media`, `created_at`. `unique_together (user, media)`; index
`(media, kind)`.

**`PostVote`**: `user`, `post`, `value` (+1/-1), timestamps. Constraints `unique_user_post` and `post_vote_value_pm1`
(`value IN (1, -1)`); indexes `(post, value)` and `(user, -created_at)`.

**`MediaPreference`**: `user`, `media`, nullable `rate` with validators 1.0–5.0, timestamps. Constraint
`unique_user_media`; index `(media, rate)`. The service also enforces `MIN_RATE=1.0`, `MAX_RATE=5.0`. Note that the AI
service's interaction payload accepts `rating_value` in **0–10**; the two scales are not normalized at the boundary.

### Watchlists

**`Watchlist`**: `user`, `name` Char(100), nullable `description`, `visibility` (`public`, `private`,
`followers_only`), `is_default`, M2M `media` through `WatchlistItem`, timestamps. Constraints:

- `unique_default_watchlist_per_user` on `user` when `is_default = TRUE`.
- `unique_watchlist_name_per_user` on `(user, name)`.

Indexes: `(user, -updated_at)`, `(visibility, -updated_at)`. Ordering `-is_default, -updated_at`.

**`WatchlistItem`**: `watchlist`, `media`, `status` (`plan_to_watch`, `watching`, `completed`, `dropped`),
`added_at`, `updated_at`. `unique_together (watchlist, media)`; indexes `(watchlist, status, -added_at)` and
`(media, -added_at)`.

### Chat

**`Conversation`**: `kind` (`direct`/`group`), optional `name`, `created_by` (`SET_NULL`), timestamps. Index on
`updated_at`. There is no database unique constraint on a direct pair; the service reuses an existing direct conversation.

**`ConversationParticipant`**: `conversation`, `user`, `joined_at`, nullable `last_read_at`. Constraint
`unique_conversation_participant` on `(conversation, user)`; index `(user, -joined_at)`.

**`Message`**: `conversation`, nullable `sender` (`SET_NULL`), `body`, `created_at`, nullable `edited_at`. Indexes
`(conversation, -created_at)` and `(conversation, -id)` (`chat_msg_conv_id_idx`); ordering `-created_at`.

### AI outbox

**`Interaction`** (`apps/ai_gateway/models.py`) is the delivery outbox, not the AI service's `interactions` table.

| Field | Type / constraint |
|---|---|
| `user_id` | Char(36); string copy of the Django UUID, not a FK |
| `tmdb_id` | BigInteger |
| `content_type` | `movie`/`tv` |
| `action` | `view`, `like`, `dislike`, `watchlist`, `rate`, `search_query`, `removed_watchlist` |
| `rating_value` | Float, nullable |
| `delivered` | Boolean, indexed |
| `attempts` | Positive integer |
| `available_at` | DateTime, indexed; retry scheduling |
| `claim_token`, `claimed_until`, `processing` | Claim/lease state for the drain worker |
| `timestamp` | Auto-created |

Ordering `timestamp`; index `(delivered, timestamp)`.

### GDPR exports

**`ExportRequest`**: UUID primary key, `user` FK, `status` (`pending`, `ready`, `failed`), `storage_key` Char(500),
nullable `size_bytes`, `expires_at`, `created_at`, nullable `completed_at`, `error` Text. Ordering `-created_at`;
indexes on `status`, `expires_at`, and `(user, status)`. `mark_ready()` and `mark_failed()` update only their relevant
fields.

### Demo seed ledger

**`SeedBatch`**: unique `label` slug (32), timestamps, `configuration` JSON.
**`SeedRecord`**: `batch` FK, generic `content_type` + `object_id` (150), target GFK. Constraint
`unique_seed_owned_object` on `(content_type, object_id)` ensures a real object is never claimed twice. Reused real
records are intentionally not registered.

## AI database

Schema creation lives in `apps/ai/app/db/sql/000_core_baseline.sql` and `001_ingest_queue_baseline.sql`; HNSW index
migrations are under `apps/ai/migrations/`.

### ER overview

```mermaid
erDiagram
    CATALOG_ITEMS ||--o{ CATALOG_ITEM_GENRES : has
    CATALOG_ITEMS ||--o{ CATALOG_ITEM_PEOPLE : credits
    CATALOG_ITEMS ||--o{ CATALOG_ITEM_KEYWORDS : keywords
    CATALOG_ITEMS {
        bigint tmdb_id PK
        varchar content_type PK
        text title
        text overview
        vector text_embedding
        vector poster_embedding
    }
    INTERACTIONS {
        serial id PK
        text user_id
        bigint tmdb_id
        varchar content_type
        varchar action
        float rating_value
    }
    CONVERSATIONS {
        serial id PK
        text conversation_id
        text user_id
        varchar role
        text content
    }
    INGEST_QUEUE {
        bigint tmdb_id PK
        varchar content_type PK
        real popularity
        varchar status
    }
```

### Catalog tables

**`catalog_items`** — primary key `(tmdb_id, content_type)`. Columns: `title`, `original_title`, `overview`,
`original_language`, `release_date` (text), `vote_average`, `vote_count`, `popularity`, `adult` (integer), `poster_path`,
`backdrop_path`, `text_document`, `text_embedding vector(384)`, `poster_embedding vector(512)`, `embedding_version`,
`poster_embedding_version`, `poster_embedding_error`, `poster_embedding_attempted_at`.

**`catalog_item_genres`** — PK `(catalog_tmdb_id, content_type, genre_id)`, composite FK to `catalog_items` with
`ON DELETE CASCADE`.

**`catalog_item_people`** — PK `(catalog_tmdb_id, content_type, person_tmdb_id, role_type, character_name)`, composite FK
with cascade; `credit_order` preserves billing order. `idx_people_person` on `person_tmdb_id` supports cast lookups.

**`catalog_item_keywords`** — PK `(catalog_tmdb_id, content_type, keyword_tmdb_id)`, composite FK with cascade.

**`interactions`** — `id` serial PK, `user_id` text, `tmdb_id` bigint, `content_type` default `movie`, `action`,
`rating_value`, `created_at`. Indexes `idx_interactions_user` and `idx_interactions_item`.

**`conversations`** — `id` serial PK, `conversation_id` text, `user_id` text, `role`, `content`, `created_at`. Indexes
`idx_conversations_conversation_id` and `idx_conversations_owner` on `(conversation_id, user_id)`.

**`ingest_queue`** — PK `(tmdb_id, content_type)`, `popularity`, `status` (`pending`, `in_progress`, `done`, `skipped`,
`failed`), `attempts`, `last_error`, `skip_reason`, `enqueued_at`, `claimed_at`, `processed_at`. Index
`idx_ingest_queue_status_pop` on `(status, popularity DESC)`.

### Vector indexes

| Index | Column / operator | Parameters | Notes |
|---|---|---|---|
| `idx_catalog_text_hnsw` | `text_embedding vector_cosine_ops` | `m=16`, `ef_construction=128` after bulk rebuild | 384-d MiniLM vectors |
| `idx_catalog_poster_hnsw` | `poster_embedding vector_cosine_ops` | `m=16`, `ef_construction=128` after bulk rebuild | 512-d CLIP vectors; NULLs are not indexed |
| `idx_people_person` | `catalog_item_people(person_tmdb_id)` | B-tree | Supports by-cast joins |

The initial `001_hnsw_indexes.sql` uses `ef_construction=64`; `004_rebuild_hnsw_after_bulk.sql` drops and recreates both
vector indexes with `128` and `maintenance_work_mem='1GB'`, then runs `ANALYZE`. `003_drop_hnsw_for_bulk_load.sql` removes
them before large ingests.

## Cross-service identity and integrity

| Concept | Django | AI | Join rule |
|---|---|---|---|
| User | `User.id` UUID | `interactions.user_id`, `conversations.user_id` text | String equality only; no FK |
| Title | `Media.tmdb_id` + `Media.media_type`; `Media.id` is `<tmdb_id>_<media_type>` | `(tmdb_id, content_type)` | Composite logical key; no FK |
| Rating | `MediaPreference.rate` 1.0–5.0 | `interactions.rating_value` 0–10 | Not normalized; the gateway sends what the client supplied |
| Interaction | `ai_gateway.Interaction` outbox row | `interactions` table | Celery imports outbox rows via `/ai/data/import` |

Because the databases are separate, deleting a Django user does not cascade into AI `interactions` or `conversations`.
GDPR deletion/export behavior is described on [Privacy and GDPR Data Exports](../workflows/privacy-and-data-exports.md).

## Related pages

- [Django Backend Architecture](../architecture/backend.md) — app boundaries and migrations.
- [FastAPI AI Service Architecture](../architecture/ai-service.md) — schema initialization and embedding versions.
- [API Endpoint Reference](api-endpoints.md) — routes that read and write these tables.
- [AI Gateway, Recommendations, and Chat](../workflows/ai-recommendations-and-chat.md) — how outbox rows become AI
  interactions.
