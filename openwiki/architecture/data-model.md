---
type: data-model
title: Data Model and Migrations
description: The seven ORM models, their constraints and indexes, cross-model deletion behaviour, the migration inventory, and the one pending migration drift in the social app.
tags: [data-model, orm, migrations, schema, indexes, constraints]
---

# Data Model and Migrations

Seven models across seven apps plus Django's `contenttypes` framework. Owned by
`backend/users/models.py`, `backend/media/models.py`,
`backend/reviews/models.py`, `backend/social/models.py`,
`backend/activity/models.py`,
`backend/notifications/models.py`, and
`backend/ai_gateway/models.py`. The database is SQLite (`backend/db.sqlite3`); see
[Configuration and Runtime](../architecture/configuration-and-runtime.md) for why.

```mermaid
erDiagram
    USER ||--o{ ACTIVITY : "performs"
    USER ||--o{ REVIEW : "writes"
    USER ||--o{ FOLLOW : "appears as follower"
    USER ||--o{ FOLLOW : "appears as following"
    USER ||--o{ NOTIFICATION : "receives"
    USER ||--o{ NOTIFICATION : "acts as actor"
    MEDIA ||--o{ REVIEW : "is reviewed by"
    CONTENTTYPE ||--o{ NOTIFICATION : "types the generic target"

    USER {
        int id
        string username
        string email
        string avatar
        string display_name
        bool is_private
        bool is_verified
        int followers_count
        int following_count
        datetime last_active
    }
    MEDIA {
        int id
        int tmdb_id
        string media_type
        string title
        string poster_path
        json genres
        float vote_average
        date release_date
    }
    REVIEW {
        int id
        int media_id
        int user_id
        text content
        int rating
    }
    FOLLOW {
        int id
        int follower_id
        int following_id
        datetime created_at
    }
    ACTIVITY {
        int id
        int user_id
        string session
        string event_type
        datetime timestamp
        json properties
        json context
    }
    NOTIFICATION {
        int id
        int recipient_id
        int actor_id
        int object_id
        string event_type
        bool read
    }
    INTERACTION {
        int id
        string user_id
        int tmdb_id
        string content_type
        string action
        float rating_value
        bool delivered
        int attempts
    }
```

Entity relationships. `INTERACTION` has no foreign key to any of these tables — `user_id` is a plain string.

## User

Model: `users.User` — extends `AbstractUser` and is the project's `AUTH_USER_MODEL`, so its `id` is the target of nearly
every foreign key in the database.

Custom fields: `avatar` (`ImageField(upload_to="avatars/")`, nullable), `bio` (`TextField`, effectively optional — Django
supplies `""` for a non-null string field with no default), `date_of_birth` (nullable), `display_name`
(`CharField(max_length=50, blank=True)`), `is_private`, `is_verified`, `language` (default `"en"`), `timezone` (default
`"UTC"`), `followers_count`, `following_count` (both plain integers, not derived), `last_active` (`auto_now=True`),
`created_at` (`auto_now_add=True`), `updated_at` (`auto_now=True`).

Reverse accessors created by other apps: `user.activities`, `user.reviews`, `user.notification` (received),
`user.notification_created` (acted), `user.following_relations`, `user.follower_relations`.

`followers_count`/`following_count` are **denormalised counters** maintained by signals in the `social` app, not by
aggregation. See [social](../apps/social.md) for the invariant and its failure modes.

Avatar storage is not configured: there is no `MEDIA_ROOT`/`MEDIA_URL` and no route serving uploads. See
[users](../apps/users.md#avatar-and-file-storage).

## Media

Model: `media.Media` — the locally cached TMDB catalog, one row per `(tmdb_id, media_type)` pair.

```python
constraints = [UniqueConstraint(fields=["tmdb_id", "media_type"], name="unique_tmdb_media_type")]
indexes = [Index(fields=["tmdb_id", "media_type"])]
```

The composite constraint exists because TMDB movie and TV identifiers overlap: `tmdb_id` alone was initially `unique=True`
and had to be relaxed. `media_type` is constrained to `MediaTypeChoices` (`"movie"`, `"tv"`), `genres` is a
`JSONField(default=list)` holding genre *names* (not TMDB genre ids), `poster_path`/`backdrop_path` are `URLField`s holding
fully-qualified TMDB image URLs, and `release_date` is a `DateField` sourced from `release_date` (movies) or
`first_air_date` (TV).

Rows are **write-once**: no code path updates a `Media` after creation, so `updated_at` is effectively equal to
`created_at` and cached metadata never refreshes. The only way to refresh a cached title today is to delete its row.

Deleting a `Media` cascades to its `Review` rows.

## Review

Model: `reviews.Review`.

```python
constraints = [UniqueConstraint(fields=["user", "media"], name="unique_user_media_reviews")]
indexes = [Index(fields=["user", "created_at"]), Index(fields=["media", "created_at"])]
```

`media` and `user` are `CASCADE` foreign keys with `related_name="reviews"`. `rating` is a `PositiveIntegerField`
constrained to `Rating` (1–5) and is **nullable** — a review may be text-only. `content` is a required `TextField`.

The unique constraint is the durable guarantee that a user reviews a title once; the view also pre-checks it (see
[reviews](../apps/reviews.md)). The two indexes are `(user, created_at)` and `(media, created_at)`, so they support the
two listing endpoints' filter-plus-ordering shape (`ORDER BY created_at DESC` is served by a backwards index scan), but
they are not covering: the serializer needs `content`, `rating`, `user_id`, and `media_id`, so each page still fetches
rows from the table.

## Follow

Model: `social.Follow` — a directed edge table with `unique_together = ["follower", "following"]` and two descending composite indexes
(`["follower", "-created_at"]`, `["following", "-created_at"]`) that match the two list endpoints.

Two model-level invariants are enforced in Python rather than by the schema:

- `clean()` raises `ValidationError("Users cannot follow themselves.")` when `follower == following`.
- `save()` calls `full_clean()` first, so the self-follow check runs on every save — which is why
  `POST /api/v1/social/toggle-follow/<own id>/` surfaces as a 500 rather than a 400 (the view's broad `except` catches it).

`created_at` is `auto_now=True`, not `auto_now_add=True`, so it moves on any re-save of the row.

## Activity

Model: `activity.Activity` — the append-only event log and the write path that feeds the AI pipeline.

- `user` is a **nullable** `CASCADE` foreign key (`related_name="activities"`); anonymous traffic is recorded with
  `user = None`. This was a deliberate three-migration change (`0003` → `0004` → `0005`).
- `session` is a nullable/indexed `CharField(200)` holding the Django session key, renamed from `session_id` in `0003`.
- `event_type` is a `CharField(max_length=100)` over `EventType.choices` — see the [event catalog](../apps/activity.md#eventtype-catalog).
- `timestamp` is `db_index=True` with `default=timezone.now` (not `auto_now_add`), which is why the ordering field can be
  mutated in tests.
- `properties` and `context` are JSON fields, both defaulting to `{}`.
- `objects = ActivityQuerySet.as_manager()` adds `for_user`, `for_event`, `since`, and `recent`.

Indexes: `["user", "-timestamp"]`, `["event_type", "-timestamp"]`, plus `db_index=True` on `user`, `session`, and
`timestamp`. `Meta.ordering = ["-timestamp"]`.

## Notification

Model: `notifications.Notification`. `recipient` and `actor` are both `CASCADE` foreign keys to `User` (`related_name="notification"` and
`"notification_created"`). The target is a `GenericForeignKey` over `(content_type, object_id)` with
`limit_choices_to={"app_label__in": ["social", "users"]}` — the only generic-relation use in the project, and the reason
`django.contrib.contenttypes` is in `INSTALLED_APPS`.

`event_type` reuses `activity.choices.EventType` but with `max_length=50` rather than the activity log's `100`. `read` is
indexed, `timestamp` is `auto_now_add` and indexed, and there are indexes on `["recipient", "read", "timestamp"]` and
`["object_id", "content_type"]`.

`get_target_url()` ignores the generic target entirely and returns
`f"http://localhost:8000/api/v1/users/{self.recipient.username}"` — a hardcoded host and the *recipient's* profile rather
than the event's subject. The corresponding test assertion is commented out in the test suite; see
[Testing Reference](../reference/testing.md).

## Interaction

Model: `ai_gateway.Interaction` — the outbox table. It deliberately does **not** foreign-key `User` or `Media`:

- `user_id` is a `CharField(max_length=20)` — a stringified user id, decoupled from the backend's auth tables so the AI
  service's identity space is independent of this database.
- `tmdb_id` is a `BigIntegerField` (no FK to `Media`).
- `content_type` ∈ {`movie`, `tv`}; `action` ∈ {`view`, `like`, `dislike`, `watchlist`, `rate`}.
- `rating_value` is a nullable float; only `rate` is allowed to set it, enforced by the serializer rather than the schema.
- `delivered` (indexed) and `attempts` drive the retry machine; `timestamp` is `auto_now_add`, and
  `Meta.ordering = ["timestamp"]` (oldest-first, unlike every other model here).

Consequence of having no foreign keys: deleting a user leaves their outbox rows intact with a stale `user_id` string, and
`Interaction` rows cannot be joined to `User` or `Media` for auditing without a manual cast.

## Migration inventory

| App | Migrations | What the non-initial ones did |
|---|---|---|
| `users` | `0001_initial`, `0002_user_display_name_user_followers_count_and_more` | Added `display_name`, the two counters, `is_verified`, `language`, `last_active`, `timezone`. |
| `media` | `0001_initial`, `0002_alter_media_tmdb_id_and_more` | Dropped `unique=True` from `tmdb_id`, added the `(tmdb_id, media_type)` index and the `unique_tmdb_media_type` constraint. |
| `reviews` | `0001_initial` | — |
| `social` | `0001_initial`, `0002_alter_follow_follower_alter_follow_following` | Rewrote the `Follow` related names from `following_relations`/`follower_relations` to `following`/`follower`. |
| `activity` | `0001_initial` … `0005_alter_activity_user` | `0002` replaced a frozen timestamp default with `timezone.now`; `0003` renamed `session_id`→`session` and `user_id`→`user` and rebuilt the user index; `0004`/`0005` made `user` nullable and blank. |
| `notifications` | `0001_initial` | — |
| `ai_gateway` | `0001_initial` | — |

### Pending drift: `social`

`backend/social/migrations/0002_...` rewrote the `Follow` related names to `following` / `follower`, but
`social/models.py` declares `related_name="following_relations"` / `"follower_relations"` (the names from `0001_initial`).
Model state and migration state disagree:

```bash
cd backend && poetry run python manage.py makemigrations --check --dry-run
# Migrations for 'social':
#   social/migrations/0003_alter_follow_follower_alter_follow_following.py
#     ~ Alter field follower on follow
#     ~ Alter field following on follow
```

`related_name` is not a database column, so applying (or not applying) the missing migration changes **no physical
schema** — the practical effect is that the command above fails, which breaks any future CI or pre-commit gate that runs
it, and that reverse accessors must be written against the model (`user.following_relations`) rather than the migration
names. No code in the repository uses either reverse accessor.

## Focused tests

| Test | What it proves |
|---|---|
| `reviews.tests.ReviewAPITests.test_unique_user_media_constraint` | Creating a second review for the same `(user, media)` raises at the model layer. |
| `media.tests.MediaModelSerializerTests` | A fully populated `Media` serializes with `fields = "__all__"`. |
| `social.tests.SocialAPITests.test_toggle_follow_idempotent` | The `unique_together` edge never duplicates under repeated toggles. |
| `social.tests.SocialAPITests` counter tests | `followers_count`/`following_count` stay consistent with the edge table through follow and unfollow. |
| `activity.tests.ActivityServiceTest` | `user` is `None` for anonymous callers and the session key is recorded. |
| `ai_gateway.tests.InteractionModelTests` | Outbox defaults: `delivered=False`, `attempts=0`, `rating_value=None`. |
| `notifications.tests.NotifyServiceTests.test_notify_sets_recipient_actor_event_type_and_target` | `notify()` writes `recipient`, `actor`, `event_type`, and the generic `target` in one row, and `n.target` reads back as the exact instance passed in. |

The generic-key write path is covered only that indirectly: `notifications.tests.NotificationModelTests` contains **no active
test** — its only assertion, `test_get_target_url_points_at_the_target`, is commented out because `get_target_url` does not
behave as documented. See [Testing Reference](../reference/testing.md) and [notifications](../apps/notifications.md).

## Related pages

- [Backend Architecture Overview](../architecture/overview.md) — which app owns which model.
- [social](../apps/social.md) — the denormalised counter invariant.
- [activity](../apps/activity.md) — the event log's semantics.
- [ai-gateway](../apps/ai-gateway.md) — the outbox table's delivery lifecycle.
