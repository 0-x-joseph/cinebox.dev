---
type: reference
title: Notifications and Activity Backend
description: Activity model/vocabulary and producers, notification types/signals/deduplication/suppression, subject hydration, inbox/read endpoints, retention, and the Activity-to-AI outbox bridge.
tags: [backend, notifications, activity, signals, celery, retention]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T23:48:54.228Z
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
  - id: openwiki-source-568dcb2f10e25ca5a5cac8bb
    resource: repo://backend/apps/preferences/services.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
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
| Create post/reply | `post_created` | `reply` + `mention` | — |
| Edit post | `post_updated` | new mentions | — |
| Delete post | `post_deleted` | — | — |
| Upvote post | `liked_post` (`UPVOTE_POST`) | `like` to author | — |
| Downvote post | `downvote_post` | — | — |
| Remove vote | `reaction_removed` | — | — |
| GDPR request/download/link/revoke | `export_*` | `export_link_emailed` for sent link | — |

## Notification model

`Notification.Type`: `follow`, `like`, `reply`, `mention`, `export_link_emailed`.

Fields: `recipient` FK, nullable `actor` FK, generic `target` (`content_type` FK + `object_id` Char(36)), `event_type`,
`read`, `timestamp`. `content_type` is limited to app labels `social`, `users`, `posts`, `gdpr`.

Constraints:

- `unique_notification_event` on `(recipient, actor, event_type, content_type, object_id)`.
- `unique_system_notification_event` on `(recipient, event_type, content_type, object_id)` when `actor IS NULL`.

Indexes: `(recipient, read, timestamp)` and `(object_id, content_type)`.

## Creation and suppression

`NotificationService.notify(recipient, actor, event_type, target)`:

1. Normalizes aliases: `followed_user`→`follow`, `liked_post`→`like`, `post_created`→`reply`.
2. Rejects unsupported types and `export_link_emailed`.
3. Suppresses `actor == recipient`.
4. Suppresses inactive recipients.
5. Suppresses if either direction of a `Block` exists.
6. Suppresses a target with `is_deleted` when no non-deleted row exists.
7. Suppresses a `mention` when the same actor/recipient already has a `reply` for that target.
8. `get_or_create` on the unique tuple; duplicates return the existing row.

`notify_export_link_emailed(recipient_id, export_id)` is separate: it validates that the export exists and belongs to the
recipient, then `get_or_create`s an `export_link_emailed` notification with a null actor.

## Signals

| Signal | Producer | Effect |
|---|---|---|
| `post_save` Follow (created) | `notifications.signals.followed_user` | `notify_follow`: recipient=followed user, actor=follower, target=follower user |
| `pre_save` PostVote | `remember_vote` | Stores previous vote value for transition detection |
| `post_save` PostVote | `liked_post` | `notify_vote`: only a new upvote or transition to upvote creates `like`; downvotes/removals do not |
| `pre_save` Post | `remember_mentions` | Stores previous title+body mention set |
| `post_save` Post | `post_notifications` | Reply to parent author; mention notifications for new mentions |

Post signal skips raw saves, and skips updates that do not touch `title`/`body` when `update_fields` is provided. A reply
notification is created first; mentions to the same recipient are suppressed so the user does not get both reply and
mention for the same post. Mentions are parsed with:

```text
(?<![\w@])@([A-Za-z0-9_.-]{1,150})(?![\w.-])
```

and capped at `MAX_MENTIONS=50`. On edit, only mentions not present before are notified.

`notify_vote` uses the pre-save snapshot so changing a downvote to an upvote notifies, but re-saving an already-upvoted
row does not. Self-votes and blocked pairs are suppressed by `notify`.

## Inbox and read state

`NotificationService.inbox(user, username=None)`:

- `username` must equal the caller or raises 404.
- Filters `recipient=user`.
- Excludes actor ids the user blocked and actor ids who blocked the user.
- Orders `-timestamp, -id`.

`unread_count` filters `read=False` on that inbox. `mark_read` uses `get_object_or_404(inbox, pk=...)` and sets read only
for the caller's visible rows. A blocked actor's notification cannot be counted/read.

`mark_all_read` updates all unread inbox rows. `toggle-read` is just `mark_read` by body `{id}`.

REST (all `IsAuthenticated`):

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/notifications/` | 20/page; `Cache-Control: private, no-store` |
| GET | `/unread-count/` | `{unread_count}` |
| POST | `/read-all/` | `{updated}` |
| POST | `/<pk>/read/` | `{id, read}` |
| POST | `/toggle-read/` | body `{id}` |
| GET | `/<username>/` | legacy; must be self |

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
| Follow/vote/post notifications | Synchronous signals |
| GDPR link notification | Celery `notify_export_link_emailed` |
| Read-notification purge | Celery beat daily 03:00 |
| AI delivery | Celery `drain_outbox` every 10 s + per-user tasks |

Notification signals run inside the originating transaction; an unhandled receiver error can fail the request. There is no
notification outbox. The AI outbox is the only durable hand-off.

## Tests

`apps/notifications/tests.py` (~82 methods) covers notify suppression/dedup, follow/vote/post/mention signals, inbox block
filtering, read state, subject hydration/availability, pagination, export notification, and retention. `apps/activity` has
a small test module. Full commands: [Testing and Quality Gates](../reference/testing.md).

## Related pages

- [Posts and Reactions Backend](posts-and-reactions.md) — activity producers.
- [AI Gateway Backend](ai-gateway.md) — outbox bridge.
- [Notifications and Activity Log](../workflows/notifications-and-activity.md) — user-facing behavior.
- [Backend Data Model](../reference/data-model-backend.md) — constraints/indexes.
