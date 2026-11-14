---
type: reference
title: Backend Data Model Reference
description: Full Django model inventory with fields, constraints, indexes, relationships, denormalized counters, soft deletes, and cross-service key conventions.
tags: [backend, data-model, django, postgres, schema, constraints, indexes]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-1379ddc0e5112dd7bc9fe8db
    resource: repo://apps/ai/app/db/sql/000_core_baseline.sql
  - id: openwiki-source-b06c6ead616ffa782573f34c
    resource: repo://backend/apps/activity/models.py
  - id: openwiki-source-124b7ad60d1fd68b7e898653
    resource: repo://backend/apps/ai_gateway/mappers.py
  - id: openwiki-source-555ae95071efa260695b7326
    resource: repo://backend/apps/ai_gateway/models.py
  - id: openwiki-source-67ee0a0f63d3e5aedab6ab56
    resource: repo://backend/apps/chat/managers.py
  - id: openwiki-source-d403a1c6c11aaa5b313c50b1
    resource: repo://backend/apps/chat/models.py
  - id: openwiki-source-8af7756e9d703930b86367f1
    resource: repo://backend/apps/demo_data/models.py
  - id: openwiki-source-7c54f0a81b9e3581b0fb1716
    resource: repo://backend/apps/gdpr/models.py
  - id: openwiki-source-ffe42710b8078c1627e04572
    resource: repo://backend/apps/media/models.py
  - id: openwiki-source-019ffe507baf7bf430300d41
    resource: repo://backend/apps/notifications/migrations/0006_discussion_notifications.py
  - id: openwiki-source-7ca9160ea948e587c31c068d
    resource: repo://backend/apps/notifications/migrations/0007_alter_notification_event_type.py
  - id: openwiki-source-2c11a757ef8a8500fe7c97d1
    resource: repo://backend/apps/notifications/migrations/0008_vote_notifications.py
  - id: openwiki-source-e0ab9d54b3a0c945e536089a
    resource: repo://backend/apps/notifications/models.py
  - id: openwiki-source-2b0b09197869aafa2d74a656
    resource: repo://backend/apps/posts/managers.py
  - id: openwiki-source-af4dd44f4b2b662184b16d2b
    resource: repo://backend/apps/posts/models.py
  - id: openwiki-source-3262c44c2bc76bbbe07b44f9
    resource: repo://backend/apps/preferences/models.py
  - id: openwiki-source-568dcb2f10e25ca5a5cac8bb
    resource: repo://backend/apps/preferences/services.py
  - id: openwiki-source-da142590b1bee211a5fecdf5
    resource: repo://backend/apps/reactions/models.py
  - id: openwiki-source-a4a679973007069a1833dab6
    resource: repo://backend/apps/social/models.py
  - id: openwiki-source-ec47b00772255dc91669ddca
    resource: repo://backend/apps/social/signals.py
  - id: openwiki-source-3d3471dbd35b94b2bcc4316d
    resource: repo://backend/apps/users/models.py
  - id: openwiki-source-399891f63011e52f4cdb331f
    resource: repo://backend/apps/watchlists/models.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Backend Data Model Reference

`backend-db` is the application system of record: users and auth, media cache, social graph, posts/votes/reactions,
ratings, watchlists, notifications/activity, chat, AI outbox, GDPR exports, demo-seed ledger, plus allauth/SimpleJWT/Celery
tables. Every project model below lives in `backend/apps/<app>/models.py`.

## ER diagram

```mermaid
erDiagram
    User ||--o{ Follow : follower
    User ||--o{ Follow : following
    User ||--o{ Block : blocker
    User ||--o{ Block : blocked
    User ||--o{ MediaPreference : rates
    User ||--o{ Reaction : reacts
    User ||--o{ PostVote : votes
    User ||--o{ Post : authors
    User ||--o{ Watchlist : owns
    User ||--o{ ConversationParticipant : joins
    User ||--o{ Message : sends
    User ||--o{ Notification : receives
    User ||--o{ Activity : generates
    User ||--o{ ExportRequest : requests
    Media ||--o{ MediaPreference : rated
    Media ||--o{ Reaction : reacted
    Media ||--o{ Post : discussed
    Media ||--o{ WatchlistItem : listed
    Watchlist ||--o{ WatchlistItem : contains
    Post ||--o{ Post : parent
    Post ||--o{ PostVote : voted
    Conversation ||--o{ ConversationParticipant : has
    Conversation ||--o{ Message : contains
    SeedBatch ||--o{ SeedRecord : owns
```

## `users.User`

Extends `AbstractUser`; the primary key is a UUID.

| Field | Type | Notes |
|---|---|---|
| `id` | `UUIDField` PK | `uuid4`, not editable |
| `avatar` | `URLField(500)` | Legacy/provider URL |
| `avatar_key` | `CharField(255)` | Uploaded object key; default `""` |
| `bio` | `TextField` | Not blank-constrained at DB |
| `date_of_birth` | `DateField` | Nullable; not exposed by profile serializers |
| `display_name` | `CharField(50)` | Blank allowed |
| `is_private` | `BooleanField` | Default `False` |
| `language` | `CharField(10)` | Default `en` |
| `timezone` | `CharField(50)` | Default `UTC` |
| `followers_count` | `IntegerField` | Denormalized, default 0 |
| `following_count` | `IntegerField` | Denormalized, default 0 |
| `last_active` | `DateTimeField` | `auto_now` |
| `created_at`, `updated_at` | `DateTimeField` | Auto |

Inherited: `username` (unique), `email`, `password`, `first_name`, `last_name`, `is_staff`, `is_superuser`, `is_active`,
`date_joined`, `last_login`. `is_email_verified` is a property over allauth `EmailAddress`, not a column.

Constraints come from `AbstractUser` (`username` unique). `avatar_key` being blank is the "no uploaded avatar" state;
`AvatarField` then falls back to `avatar`.

## Social graph

### `social.Follow`

| Field | Type |
|---|---|
| `follower` | FK `User`, cascade, `related_name="following_relations"` |
| `following` | FK `User`, cascade, `related_name="follower_relations"` |
| `created_at` | `DateTimeField(auto_now=True)` |

- `unique_together (follower, following)`.
- Ordering `-created_at`.
- Indexes `(follower, -created_at)`, `(following, -created_at)`.
- `clean()` rejects self-follow and `save()` calls `full_clean()`, so service code and admin both hit the validation.

### `social.Block`

| Field | Type |
|---|---|
| `blocker` | FK `User`, cascade |
| `blocked` | FK `User`, cascade, `related_name="blocker_by"` |
| `reason` | `CharField(255)`, blank/null |
| `created_at` | `DateTimeField(auto_now_add=True)` |

- `UniqueConstraint (blocker, blocked)` `unique_block`.
- `CheckConstraint ~Q(blocker=F("blocked"))` `no_self_block`.
- Indexes on `blocker` and `blocked`.

Blocks are directional rows; "blocked either way" is a query over both directions, not a symmetric row.

## Media and user state

### `media.Media`

| Field | Type | Notes |
|---|---|---|
| `id` | `CharField(32)` PK | Auto-filled `f"{tmdb_id}_{media_type}"` on save |
| `tmdb_id` | `IntegerField` | Required |
| `adult` | `BooleanField` | Default false |
| `media_type` | `CharField(10)` | `movie`/`tv` |
| `title` | `CharField(255)` | |
| `overview` | `TextField` | Nullable |
| `poster_path`, `backdrop_path` | `URLField` | Absolute TMDB URLs |
| `release_date` | `DateField` | Nullable |
| `genres` | `JSONField` | List of genre names |
| `vote_average` | `FloatField` | Nullable |
| `created_at`, `updated_at` | `DateTimeField` | Auto |

- `UniqueConstraint (tmdb_id, media_type)` `unique_tmdb_media_type`.
- Redundant index on `(tmdb_id, media_type)`.
- Rows are write-once via `MediaService._get_or_create`; there is no refresh path.

### `preferences.MediaPreference`

| Field | Type |
|---|---|
| `user` | FK `User`, cascade, `related_name="user_rating"` |
| `media` | FK `Media`, cascade, `related_name="rating"` |
| `rate` | `FloatField`, nullable, validators 1.0–5.0 |
| `created_at`, `updated_at` | Auto |

- `UniqueConstraint (user, media)` `unique_user_media`.
- Index `(media, rate)` for stats/top-rated.
- The validator is application-level; the DB does not enforce 1–5.

### `reactions.Reaction`

| Field | Type |
|---|---|
| `user` | FK `User`, cascade |
| `kind` | `CharField(10)`, `like`/`dislike`, indexed |
| `media` | FK `Media`, cascade |
| `created_at` | Auto |

- `unique_together (user, media)`.
- Index `(media, kind)` for counts.

### `reactions.PostVote`

| Field | Type |
|---|---|
| `user` | FK `User`, cascade |
| `post` | FK `posts.Post`, cascade, `related_name="votes"` |
| `value` | `SmallIntegerField`, `1`/`-1`, indexed |
| `created_at`, `updated_at` | Auto |

- `UniqueConstraint (user, post)` `unique_user_post`.
- `CheckConstraint value IN (1,-1)` `post_vote_value_pm1`.
- Indexes `(post, value)`, `(user, -created_at)`.

### `posts.Post`

| Field | Type | Notes |
|---|---|---|
| `author` | FK `User`, cascade | |
| `media` | FK `Media`, cascade | |
| `parent` | self-FK, nullable, cascade | Direct parent |
| `root` | self-FK, nullable, cascade | Thread root (`related_name="thread_nodes"`) |
| `path` | `CharField(512)`, indexed | `00000001/00000002/...` |
| `depth` | `PositiveSmallIntegerField`, indexed, default 0 | Max 10 enforced in service |
| `title` | `CharField(300)` | Blank default |
| `body` | `TextField` | Blank default |
| `is_deleted` | `BooleanField` | Soft delete |
| `created_at` (indexed), `updated_at` | Auto | |

Indexes: `(root, path)`, `(root, depth)`, `(parent, created_at)`, `(author, -created_at)`, `(media, -created_at)`,
`(media, parent, -created_at)`. No DB check enforces depth/path/root consistency; `PostService` is the invariant owner.

## Watchlists

### `watchlists.Watchlist`

| Field | Type | Notes |
|---|---|---|
| `user` | FK `User`, cascade, indexed | |
| `name` | `CharField(100)` | |
| `description` | `TextField` | Blank/null |
| `visibility` | `CharField(20)` | `public`/`private`/`followers_only`, default private, indexed |
| `is_default` | `BooleanField` | Default false |
| `media` | M2M through `WatchlistItem` | |
| `created_at` (indexed), `updated_at` | Auto | |

- `UniqueConstraint (user)` with `condition=Q(is_default=True)` `unique_default_watchlist_per_user`.
- `UniqueConstraint (user, name)` `unique_watchlist_name_per_user`.
- Ordering `-is_default, -updated_at`.
- Indexes `(user, -updated_at)`, `(visibility, -updated_at)`.

### `watchlists.WatchlistItem`

| Field | Type |
|---|---|
| `watchlist` | FK `Watchlist`, cascade, `related_name="items"` |
| `media` | FK `Media`, cascade, `related_name="watchlist_items"` |
| `status` | `CharField(20)`, `plan_to_watch`/`watching`/`completed`/`dropped`, default plan_to_watch, indexed |
| `added_at` (indexed), `updated_at` | Auto |

- `unique_together (watchlist, media)`.
- Ordering `-added_at`.
- Indexes `(watchlist, status, -added_at)`, `(media, -added_at)`.

## Activity and notifications

### `activity.Activity`

| Field | Type | Notes |
|---|---|---|
| `user` | nullable FK `User`, cascade, indexed | Null for anonymous/system |
| `session` | `CharField(200)`, nullable, indexed | Django session key |
| `event_type` | `CharField(100)` | `EventType.choices` (not DB-constrained) |
| `timestamp` | `DateTimeField`, indexed, default now | |
| `properties` | `JSONField` | Event payload |
| `context` | `JSONField` | IP/UA/referrer/path/session |

Ordering `-timestamp`; indexes `(user, -timestamp)`, `(event_type, -timestamp)`. Append-only in practice (admin is
read-only); no retention task.

### `notifications.Notification`

| Field | Type | Notes |
|---|---|---|
| `recipient` | FK `User`, cascade | |
| `actor` | nullable FK `User`, cascade | Null for system notifications |
| `content_type` | FK `ContentType`, cascade | Limited to social/users/posts/gdpr in admin |
| `object_id` | `CharField(36)` | UUID strings |
| `target` | `GenericForeignKey` | |
| `event_type` | `CharField(50)` | follow/upvote/downvote/reply/post_updated/post_deleted/export_link_emailed |
| `activity_id` | nullable `PositiveBigIntegerField` (editable false) | Links post-change alerts to their Activity row |
| `read` | `BooleanField`, indexed | |
| `timestamp` | `DateTimeField`, indexed | |

- `UniqueConstraint (recipient, actor, event_type, content_type, object_id)` `unique_notification_event`, conditional on
  `activity_id IS NULL`.
- Partial `UniqueConstraint (recipient, event_type, content_type, object_id)` where `actor IS NULL`
  `unique_system_notification_event`.
- `UniqueConstraint (recipient, activity_id)` `unique_notification_activity`.
- Indexes `(recipient, read, timestamp)`, `(object_id, content_type)`.
- Ordering `-timestamp, -id`.
- Manager: `NotificationQuerySet` with `inbox_for`, `unread`, `with_display_relations`, `read_before`.
- Migrations `0006_discussion_notifications` (activity field/constraints, delete mentions), `0007` (event choices),
  `0008_vote_notifications` (like→upvote merge, downvote support).

`content_type`'s `limit_choices_to` is an admin/form hint, not a DB constraint.

## Chat

### `chat.Conversation`

| Field | Type |
|---|---|
| `kind` | `CharField(10)`, `direct`/`group`, indexed |
| `name` | `CharField(255)`, blank, group only |
| `created_by` | nullable FK `User`, `SET_NULL` |
| `created_at`, `updated_at` | Auto |

Index on `updated_at`. There is **no** unique constraint for a direct participant pair.

### `chat.ConversationParticipant`

| Field | Type |
|---|---|
| `conversation` | FK `Conversation`, cascade |
| `user` | FK `User`, cascade, `related_name="chat_participations"` |
| `joined_at` | Auto |
| `last_read_at` | Nullable |

- `UniqueConstraint (conversation, user)` `unique_conversation_participant`.
- Index `(user, -joined_at)`.

### `chat.Message`

| Field | Type |
|---|---|
| `conversation` | FK `Conversation`, cascade |
| `sender` | nullable FK `User`, `SET_NULL` |
| `body` | `TextField` |
| `created_at` | Auto, indexed |
| `edited_at` | Nullable, unused by any endpoint |

Indexes `(conversation, -created_at)`, `(conversation, -id)`; ordering `-created_at`. Sender `SET_NULL` means deleting a
user leaves messages with `sender=NULL`; serializers return a null sender.

## AI outbox

### `ai_gateway.Interaction`

| Field | Type | Notes |
|---|---|---|
| `user_id` | `CharField(36)` | Django UUID copied as a string, **not** an FK |
| `tmdb_id` | `BigIntegerField` | |
| `content_type` | `CharField(10)` | `movie`/`tv` |
| `action` | `CharField(50)` | 7 outbox actions |
| `rating_value` | `FloatField`, nullable | 0–10 |
| `delivered` | `BooleanField`, indexed | Terminal success |
| `attempts` | `PositiveIntegerField` | Max 5 |
| `available_at` | `DateTimeField`, indexed, default now | Backoff schedule |
| `claim_token` | `UUIDField`, nullable | Fencing token |
| `claimed_until` | `DateTimeField`, nullable | 120 s lease |
| `processing` | `BooleanField` | Claimed-and-active flag |
| `timestamp` | `DateTimeField(auto_now_add=True)` | Ordering |

Ordering `timestamp`; index `(delivered, timestamp)`. There is no uniqueness: the same activity can be enqueued more than
once and delivery is at-least-once.

## GDPR and demo data

### `gdpr.ExportRequest`

| Field | Type | Notes |
|---|---|---|
| `id` | `UUIDField` PK | `uuid4` |
| `user` | FK `User`, cascade | Owner |
| `status` | `CharField(10)`, indexed | `pending`/`ready`/`failed` |
| `storage_key` | `CharField(500)` | Private object key |
| `size_bytes` | `BigIntegerField`, nullable | |
| `expires_at` | `DateTimeField`, indexed | Not a status |
| `created_at` | Auto | |
| `completed_at` | Nullable | |
| `error` | `TextField` | Truncated to 2000 on failure |

Ordering `-created_at`; index `(user, status)`. `is_expired` is a property, so an expired `ready` row remains `ready` in
the status column until purged.

### `demo_data.SeedBatch`

| Field | Type |
|---|---|
| `label` | `SlugField(32)`, unique |
| `created_at` | Auto |
| `completed_at`, `cleaned_at` | Nullable |
| `configuration` | `JSONField` |

The unique label plus `completed_at`/`cleaned_at` implements idempotency and the cleanup tombstone.

### `demo_data.SeedRecord`

| Field | Type |
|---|---|
| `batch` | FK `SeedBatch`, cascade, `related_name="records"` |
| `content_type` | FK `ContentType`, cascade |
| `object_id` | `CharField(150)` |
| `target` | `GenericForeignKey` |

`UniqueConstraint (content_type, object_id)` `unique_seed_owned_object`. The ledger claims only objects the seeder
created; reused real rows are never registered.

## Denormalized counters

| Counter | Maintained by | Source of truth |
|---|---|---|
| `User.followers_count` | `social.signals` on Follow create/delete (`F()` +1/-1, zero-guarded) | Follow rows |
| `User.following_count` | Same signals | Follow rows |
| `Post` vote counts | Not stored; annotated/cached (`react:v1:post:<id>`, 120 s) | PostVote rows |
| `Post.replies_count` | Not stored; `Count("children")` annotation | Post rows |
| `Watchlist.item_count` | Not stored; serializer counts/annotation | WatchlistItem rows |
| `Conversation` unread | Not stored; computed from `last_read_at` | Message rows |
| `Media` rating stats | Not stored; cached 300 s | MediaPreference rows |
| `seed_demo` follow/posts counters | Recomputed manually inside the seeder | Seed fixture data |

Only the user follow counters are written columns; the rest are derived. Drift is repaired by recounting, not by a signal
backfill command.

## Soft deletes and lifecycle fields

| Model | Mechanism | Effect |
|---|---|---|
| `Post` | `is_deleted=True`, title/body cleared | Row, votes, and children retained; detail/thread/feed include it; UI hides it |
| `Conversation.created_by` | `SET_NULL` | Group creator deleted → null |
| `Message.sender` | `SET_NULL` | Deleted user's messages remain with null sender |
| `ExportRequest` | status + `expires_at` | Expired rows are purged with their object; expiry is not a status |
| `SeedBatch` | `cleaned_at` tombstone | Cleanup keeps the label so automatic seeding will not recreate it |
| `Interaction` | `delivered` + `attempts` | No delete; saturated rows stay ineligible |
| `Notification` | `read` + retention task | Read rows older than 90 days deleted; unread kept |

Media rows are never soft-deleted by the app; `Media` deletes cascade to posts, reactions, ratings, watchlist items, and
post votes.

## Cross-service identity keys

| Key | Backend | AI | Relationship |
|---|---|---|---|
| User | `User.id` UUID → string | `interactions.user_id`, `conversations.user_id` text | No FK; same UUID string |
| Title | `Media.id` = `"<tmdb_id>_<media_type>"` | `catalog_items.(tmdb_id, content_type)` | No FK; composite pair must match |
| TMDB id | `Media.tmdb_id` int | `catalog_items.tmdb_id` bigint | Value equality only |
| Rating | `MediaPreference.rate` 1.0–5.0 | `interactions.rating_value` 0–10 | Backend doubles the value for the outbox |
| Content type | `Media.media_type` `movie`/`tv` | `catalog_items.content_type` `movie`/`tv` | Same vocabulary, no shared enum |
| GDPR/chat ids | UUID strings | `conversation_id` text | AI conversation ids are generated client/route side |

The outbox is the only durable bridge: `Activity` → `Interaction` → `POST /ai/data/import`. There is no database-level
join between `backend-db` and `ai-db`, and restoring one does not restore the other.

## Migration notes and index caveats

- `Media.id` is a string PK, so FKs to `Media` store `"<tmdb_id>_<type>"`; changing the id format would break every
  dependent table.
- `Post.root` is self-referential and nullable for legacy rows, but `PostService` always sets it (top-level root = self).
- `Notification.object_id` is 36 chars, sized for UUIDs; non-UUID targets would need a migration.
- `Interaction.user_id` is 36 chars, sized for the Django UUID; it has no index on `user_id` alone (only
  `(delivered, timestamp)`).
- `unique_together` on Follow/Reaction/WatchlistItem is enforced as a composite unique constraint; Django's `full_clean`
  is not automatically called for these models except `Follow.save()`.
- `Follow.created_at` uses `auto_now`, so updates rewrite the timestamp.
- `MediaPreference.rate` accepts NULL at the DB even though write serializers require a value.
- `PostVote.value` is the only DB-checked enum in the project models.
- `SeedRecord.object_id` is a string, so GFK lookups depend on the target model's pk type.

## Related pages

- [Django Backend Architecture](../architecture/backend.md) — app map.
- [Backend Core Runtime and Settings](../backend/core-runtime.md) — database/cache/storage configuration.
- [AI Data Model Reference](data-model-ai.md) — pgvector schema.
- [Data Model Reference](data-model.md) — cross-service overview.
- [Backend Request Lifecycle](../backend/request-lifecycle.md) — how models are reached.
