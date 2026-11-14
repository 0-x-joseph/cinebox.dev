---
type: reference
title: Notifications and Activity Backend
description: Activity model/vocabulary and producers, notification types/signals/deduplication/suppression, subject hydration, inbox/read endpoints, retention, and the Activity-to-AI outbox bridge.
tags: [backend, notifications, activity, signals, celery, retention]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-aff02503ff99bbbbd0303806
    resource: repo://backend/apps/activity/admin.py
  - id: openwiki-source-e0aa6aca6b99a5b418e8ac46
    resource: repo://backend/apps/activity/choices.py
  - id: openwiki-source-b06c6ead616ffa782573f34c
    resource: repo://backend/apps/activity/models.py
  - id: openwiki-source-8d54416d1ce5dff0463cf19d
    resource: repo://backend/apps/activity/services.py
  - id: openwiki-source-bc3fc35025ec93ceae59f5bb
    resource: repo://backend/apps/gdpr/services/exports.py
  - id: openwiki-source-032d15f3e4c6c2d2a4a42a09
    resource: repo://backend/apps/media/views.py
  - id: openwiki-source-40e8be96c61dd74ee3966241
    resource: repo://backend/apps/notifications/managers.py
  - id: openwiki-source-019ffe507baf7bf430300d41
    resource: repo://backend/apps/notifications/migrations/0006_discussion_notifications.py
  - id: openwiki-source-7ca9160ea948e587c31c068d
    resource: repo://backend/apps/notifications/migrations/0007_alter_notification_event_type.py
  - id: openwiki-source-2c11a757ef8a8500fe7c97d1
    resource: repo://backend/apps/notifications/migrations/0008_vote_notifications.py
  - id: openwiki-source-e0ab9d54b3a0c945e536089a
    resource: repo://backend/apps/notifications/models.py
  - id: openwiki-source-e0f31a37b45549f7d79b6556
    resource: repo://backend/apps/notifications/serializers.py
  - id: openwiki-source-c733d76f7f0369baa3d647e3
    resource: repo://backend/apps/notifications/services.py
  - id: openwiki-source-0dc9462c97427a9e178a7215
    resource: repo://backend/apps/notifications/signals.py
  - id: openwiki-source-06c10ea1707a4423061fc862
    resource: repo://backend/apps/notifications/tasks.py
  - id: openwiki-source-d7c72bf8f7866d1d679fc1aa
    resource: repo://backend/apps/posts/services.py
  - id: openwiki-source-568dcb2f10e25ca5a5cac8bb
    resource: repo://backend/apps/preferences/services.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Notifications and Activity Backend

`apps.activity` is an append-only event log. `apps.notifications` derives an inbox from signals and service calls. Both are
synchronous in the originating request; only retention and GDPR link notifications run in Celery. The AI outbox listens to
`Activity.post_save` and enqueues delivery rows.

## Activity model

`Activity`:

| Field | Type |
|---|---|
| `user` | nullable FK to `User`, cascade, indexed |
| `session` | Char(200), nullable, indexed |
| `event_type` | Char(100), `EventType.choices` |
| `timestamp` | DateTime, indexed, default now |
| `properties` | JSON |
| `context` | JSON |

Ordering `-timestamp`; indexes `(user, -timestamp)` and `(event_type, -timestamp)`. `ActivityQuerySet` exposes
`for_user`, `for_event`, `since(hours)`, and `recent(limit)`.

`log_with_req(request, event_type, properties)` records:

```json
{"ip": "...", "user_agent": "...", "referrer": "...", "path": "..."}
```

plus the session key and authenticated user. `log(user, event_type, properties)` records an empty context. The context is
personal data in the activity log; there is no retention/anonymization task.

### Event vocabulary

`EventType` defines 34 choices across content, session, watchlist, reactions, ratings, posts, and GDPR. Producers cover the
events in the mapping table below. `LOGIN`, `LOGOUT`, `RESET_PASSWD`, `FORGOT_PASSWD`, and `PAGE_VIEW` are defined but not
emitted by current application code (`PAGE_VIEW` appears only in a test).

## Mapping

| User action | Activity | Notification | AI outbox |
|---|---|---|---|
| Detail view (`view=true`) | `movie_view`/`tv_view` | — | `view` |
| Search | `search_query` | — | — |
| Follow | `followed_user` | `follow` to target | — |
| Unfollow | `unfollowed_user` | — | — |
| Watchlist create | `watchlist_created` | — | `watchlist` |
| Watchlist update | `watchlist_updated` | — | — |
| Watchlist delete | `watchlist_deleted` | — | `removed_watchlist` |
| Add item | `watchlist_item_added` | — | `watchlist` |
| Remove item | `watchlist_item_removed` | — | `removed_watchlist` |
| Item status | `watchlist_status_changed` | — | — |
| Move item | `watchlist_item_moved` | — | — |
| Media like/dislike | `like`/`dislike` | — | `like`/`dislike` |
| Remove reaction | `reaction_removed` | — | — |
| Rate media | `media_rated` (1–5) | — | `rate` (×2 → 0–10) |
| Remove rating | `rate_removed` | — | — |
| Create reply | `post_created` | `reply` to parent author | — |
| Edit post | `post_updated` | `post_updated` to participants | — |
| Delete post | `post_deleted` | `post_deleted` to participants | — |
| Upvote post | `liked_post` (`UPVOTE_POST`) | `upvote` to author | — |
| Downvote post | `downvote_post` | `downvote` to author | — |
| Remove vote | `reaction_removed` | — | — |
| GDPR request/download/link/revoke | `export_*` | `export_link_emailed` for sent link | — |

## Notification model

`Notification.Type`: `follow`, `upvote`, `downvote`, `reply`, `post_updated`, `post_deleted`,
`export_link_emailed`.

Fields: `recipient` FK, nullable `actor` FK, generic `target` (`content_type` FK + `object_id` Char(36)), `event_type`,
nullable `activity_id` (`PositiveBigIntegerField`, editable false), `read`, `timestamp`. `content_type` is limited to app
labels `social`, `users`, `posts`, `gdpr`.

Constraints:

- `unique_notification_event` on `(recipient, actor, event_type, content_type, object_id)`, only when
  `activity_id IS NULL`.
- `unique_system_notification_event` on `(recipient, event_type, content_type, object_id)` when `actor IS NULL`.
- `unique_notification_activity` on `(recipient, activity_id)`, so one post-change activity notifies a recipient once.

Indexes: `(recipient, read, timestamp)` and `(object_id, content_type)`.

`NotificationQuerySet` (`objects`) supplies `inbox_for(user)`, `unread()`, `with_display_relations()`, and
`read_before(cutoff)`.

### Migration history

- `0006_discussion_notifications` adds `activity_id`, replaces the event uniqueness constraint with the conditional
  version, adds the activity constraint, and deletes existing `mention` alerts.
- `0007_alter_notification_event_type` updates choices from `like` to `upvote`/`downvote` and adds the post-change types.
- `0008_vote_notifications` renames existing `like` rows to `upvote`, merging duplicate pairs while preserving the oldest
  ID/timestamp and combining read state; reversing removes downvote alerts and cannot restore merged rows.

## Creation and suppression

`NotificationService.notify(recipient, actor, event_type, target, *, activity_id=None)`:

1. Normalizes aliases: `followed_user`→`follow`, `upvoted_post`→`upvote`, `downvoted_post`→`downvote`,
   `post_created`→`reply`.
2. Rejects unsupported types and direct use for `export_link_emailed`.
3. Requires `post_updated`/`post_deleted` to target a `Post` with a non-null `activity_id`; rejects `activity_id` for every
   other event type.
4. Suppresses `actor == recipient`.
5. Suppresses inactive recipients.
6. Suppresses if either direction of a `Block` exists.
7. Suppresses a `Post` target unless a row exists with the expected deletion state: normal events require
   `is_deleted=False`, while `post_deleted` requires `is_deleted=True`.
8. `get_or_create` on the applicable unique tuple; duplicates return the existing row. Post changes additionally dedupe on
   `(recipient, activity_id)`.

`notify_export_link_emailed(recipient_id, export_id)` is separate: it validates that the export exists and belongs to the
recipient, then `get_or_create`s an `export_link_emailed` notification with a null actor.

## Signals and service triggers

| Trigger | Producer | Effect |
|---|---|---|
| `post_save` Follow (created) | `notifications.signals.followed_user` | `notify_follow`: recipient=followed user, actor=follower, target=follower user |
| `pre_save` PostVote | `notifications.signals.remember_vote` | Stores previous vote value for transition detection |
| `post_save` PostVote | `notifications.signals.react_post` | `notify_vote`: a new vote or direction switch creates `upvote`/`downvote`; unchanged rows and removals do not |
| Reply creation | `PostService.reply` | `notify_reply`: parent author receives `reply`; no mention parsing |
| Post edit | `PostService.update_post` | Logs `POST_UPDATED`, then `notify_post_changed` with the activity id |
| Post deletion | `PostService.delete_post` | Logs `POST_DELETED`, then `notify_post_changed` with the activity id |

`PostService.update_post` returns unchanged data without saving or notifying when neither title nor body actually changes.
Mentions are plain text: `@username` parsing no longer exists and creates no alert on creation or edit.

`notify_vote` uses the pre-save snapshot so changing an upvote to a downvote (or back) notifies once per actor, target,
and direction. Re-saving an already-current vote, saving metadata fields, and removing a vote do not create or recreate
alerts. Raw saves are ignored. Self-votes and blocked pairs are suppressed by `notify`.

`notify_post_changed` selects recipients through `PostQuerySet.participant_author_ids(post)`: the parent post author plus
authors of every descendant reply under the changed post. The changed post's author is excluded by the normal
`actor == recipient` suppression. Each edit/deletion is a separate activity, so repeated actions notify separately while
concurrent duplicates within one action collapse on `(recipient, activity_id)`.

## Inbox and read state

`NotificationService.inbox(user, username=None)` delegates to `NotificationQuerySet.inbox_for(user)`:

- `username` must equal the caller or raises 404.
- Filters `recipient=user`.
- Excludes actor ids the user blocked and actor ids who blocked the user.
- Adds `select_related("actor", "content_type")` and orders `-timestamp, -id`.

`unread_count` adds `unread()`. `mark_read` uses `get_object_or_404(inbox, pk=...)` and updates only unread rows, so a
blocked actor's notification cannot be counted or read. `mark_all_read` updates all unread inbox rows. `toggle-read` is
just `mark_read` by body `{id}`.

REST (all `IsAuthenticated`):

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/notifications/` | `NotificationPageSerializer`, 20/page; `Cache-Control: private, no-store` |
| GET | `/unread-count/` | `{unread_count}` |
| POST | `/read-all/` | `{updated}` |
| POST | `/<pk>/read/` | `{id, read}` |
| POST | `/toggle-read/` | body `{id}` |
| GET | `/<username>/` | legacy; must be self |

`NotificationPageSerializer.paginate` runs `LimitOffsetPagination` at page size 20, hydrates subjects for the page, and
returns `count`, `next`, `previous`, and `results`.

## Subject hydration

`hydrate_subjects` batches user/post/export lookups for a page. `NotificationSerializer.get_subject` returns:

| Subject | Payload |
|---|---|
| Post | kind `post`, id, `available: true`, root/parent ids, title/excerpt (null when soft-deleted), `is_deleted`, media summary (tmdb_id, media_type, title, poster) |
| User | kind `user`, id, `available: true`, actor profile (id, username, display_name, avatar) |
| Export | kind `export`, id, `available` only when ready and unexpired, status, expires_at |
| Missing/unsupported | kind/id/`available:false` |

A soft-deleted post remains `available: true` with null title/excerpt and `is_deleted: true`. An export subject is checked
against the recipient again at serialization, so another user's export cannot be exposed.

## Retention and admin

- `purge_read_notifications` runs daily at 03:00 (`NOTIFICATION_READ_RETENTION_DAYS`, default 90), batches of 1000,
  up to 10 batches per run, deleting only `read=True` rows older than cutoff. Unread notifications remain.
- `NotificationAdmin` lists recipient/actor/event/read/timestamp, filters, and raw-id selects. It is not a delivery/outbox
  console.
- `ActivityAdmin` is read-only (`has_add_permission`/`has_delete_permission` false). Its search field is
  `properties__movie_id`, while current producers write `media_id`/`tmdb_id`, so that search is ineffective for new rows.
- Activity has no retention or anonymization task; its context stores IP/UA/referrer/path/session.

## Synchronous vs asynchronous

| Work | Timing |
|---|---|
| Activity creation | Synchronous in the request/service transaction |
| AI outbox enqueue | Synchronous `Activity.post_save` |
| Follow/vote notifications | Synchronous signals |
| Post edit/delete notifications | Synchronous service calls inside the post transaction |
| GDPR link notification | Celery `notify_export_link_emailed` |
| Read-notification purge | Celery beat daily 03:00 |
| AI delivery | Celery `drain_outbox` every 10 s + per-user tasks |

Notification signals run inside the originating transaction; an unhandled receiver error can fail the request. There is no
notification outbox. The AI outbox is the only durable hand-off.

## Tests

`apps/notifications/tests.py` covers notify suppression/dedup, follow/vote/discussion service notifications, mention
non-notification, inbox block filtering, read state, subject hydration/availability, pagination, export notification, and
retention. `apps/activity` has a small test module. Full commands: [Testing and Quality Gates](../reference/testing.md).

## Related pages

- [Posts and Reactions Backend](posts-and-reactions.md) — activity producers.
- [AI Gateway Backend](ai-gateway.md) — outbox bridge.
- [Notifications and Activity Log](../workflows/notifications-and-activity.md) — user-facing behavior.
- [Backend Data Model](../reference/data-model-backend.md) — constraints/indexes.
