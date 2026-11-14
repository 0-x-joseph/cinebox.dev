---
type: workflow
title: Notifications and Activity Log
description: The Activity event backbone, notification creation and deduplication, read-state REST API, block and self suppression, retention, and how Activity rows feed the AI outbox.
tags: [notifications, activity, signals, celery, events, retention]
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
  - id: openwiki-source-124b7ad60d1fd68b7e898653
    resource: repo://backend/apps/ai_gateway/mappers.py
  - id: openwiki-source-177256c5bccad490249fd36b
    resource: repo://backend/apps/ai_gateway/signals.py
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
  - id: openwiki-source-2b0b09197869aafa2d74a656
    resource: repo://backend/apps/posts/managers.py
  - id: openwiki-source-d7c72bf8f7866d1d679fc1aa
    resource: repo://backend/apps/posts/services.py
  - id: openwiki-source-568dcb2f10e25ca5a5cac8bb
    resource: repo://backend/apps/preferences/services.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Notifications and Activity Log

`apps.activity` is an append-only event log. `apps.notifications` derives a user-facing inbox from signals and a small
number of service calls. Both are synchronous within the request transaction; only retention and GDPR link notifications
use Celery. `apps.ai_gateway` listens to `Activity.post_save` and enqueues AI interaction rows, which are delivered
asynchronously.

## Activity log

`Activity` rows contain `user` (nullable), `session` key, `event_type`, `timestamp`, `properties` JSON, and `context` JSON.
`log_with_req(request, ...)` records request metadata (`ip`, `user_agent`, `referrer`, `path`, session key) and the
authenticated user; `log(user, ...)` records only the user and empty context. The manager exposes `for_user`,
`for_event`, `since(hours)`, and `recent(limit)`.

`EventType` in `apps/activity/choices.py` defines 34 choices across content, session, watchlist, reactions, ratings, posts,
and GDPR. Current producers cover the events in the mapping table below. `LOGIN`, `LOGOUT`, `RESET_PASSWD`,
`FORGOT_PASSWD`, and `PAGE_VIEW` are defined but not emitted by current application code (`PAGE_VIEW` appears only in a
test).

### Action mapping

| User action | Activity event | Properties (representative) | Notification | AI outbox |
|---|---|---|---|---|
| Open movie detail with `view=true` | `movie_view` | media fields | — | `view` (movie) |
| Open TV detail with `view=true` | `tv_view` | media fields | — | `view` (tv) |
| Search | `search_query` | query, type, params | — | — |
| Follow user | `followed_user` | target user id | `follow` to target | — |
| Unfollow user | `unfollowed_user` | target user id | — | — |
| Create watchlist | `watchlist_created` | list id, name, visibility | — | `watchlist` |
| Update watchlist | `watchlist_updated` | list id, changed fields | — | — |
| Delete watchlist | `watchlist_deleted` | list id, name | — | `removed_watchlist` |
| Add list item | `watchlist_item_added` | list id, media id, status | — | `watchlist` |
| Remove list item | `watchlist_item_removed` | media id, list ids | — | `removed_watchlist` |
| Change item status | `watchlist_status_changed` | media id, list id, old/new | — | — |
| Move item between lists | `watchlist_item_moved` | media id, from/to list | — | — |
| Like/dislike media | `like` / `dislike` | media id | — | `like` / `dislike` |
| Remove media reaction | `reaction_removed` | media id | — | — |
| Rate media | `media_rated` | media id, rating (1–5) | — | `rate` (doubled to 0–10) |
| Remove rating | `rate_removed` | media id | — | — |
| Create reply | `post_created` | post/media/parent/root ids | `reply` to parent author; mentions are plain text | — |
| Edit post | `post_updated` | post id | `post_updated` to parent author + descendant authors, per activity | — |
| Delete post | `post_deleted` | post id | `post_deleted` to parent author + descendant authors, per activity | — |
| Upvote post | `liked_post` (`UPVOTE_POST`) | post id, value, action | `upvote` to post author on new/switch | — |
| Downvote post | `downvote_post` | post id, value, action | `downvote` to post author on new/switch | — |
| Remove vote | `reaction_removed` | post id | — | — |
| GDPR export request/download/link/revoke | `export_*` events | export id | `export_link_emailed` for a sent link | — |

The AI mapping is intentionally narrower than the Activity vocabulary: see
[AI Gateway, Recommendations, and Chat](ai-recommendations-and-chat.md#interaction-outbox). In particular,
`search_query`, post events, follow events, and rating/reaction removals are not sent to the AI service.

## Notifications

### Categories

`Notification.Type`: `follow`, `upvote`, `downvote`, `reply`, `post_updated`, `post_deleted`,
`export_link_emailed`.

Each row has `recipient`, nullable `actor`, generic `target` (`content_type` + `object_id`), `event_type`, nullable
`activity_id`, `read`, and `timestamp`. Generic targets are limited by `limit_choices_to` to `social`, `users`, `posts`,
and `gdpr`.

### Creation and deduplication

`NotificationService.notify(recipient, actor, event_type, target, *, activity_id=None)`:

1. Normalizes aliases (`followed_user` → `follow`, `upvoted_post` → `upvote`, `downvoted_post` → `downvote`,
   `post_created` → `reply`).
2. Rejects unsupported types and `export_link_emailed` (that type has a dedicated path).
3. Requires `post_updated`/`post_deleted` to target a `Post` with an `activity_id`; rejects `activity_id` elsewhere.
4. Suppresses self-notifications (`actor == recipient`) and inactive recipients.
5. Suppresses any pair with a block in either direction.
6. Suppresses a `Post` target unless the row's deletion state matches: normal events need `is_deleted=False`,
   `post_deleted` needs `is_deleted=True`.
7. Uses `get_or_create` on the applicable unique tuple, so repeat signals are idempotent. Post changes also dedupe on
   `(recipient, activity_id)`.

Signals and service calls:

| Trigger | Producer | Notification |
|---|---|---|
| `post_save` Follow (created) | `notifications.signals.followed_user` | `follow` to the followed user |
| `pre_save`/`post_save` PostVote | `remember_vote` + `react_post` | `upvote`/`downvote` for a new vote or direction switch, once per actor/target/direction; no alert for unchanged saves or removal |
| Reply creation | `PostService.reply` → `notify_reply` | `reply` to the parent author |
| Post edit/deletion | `PostService` → `notify_post_changed` | `post_updated`/`post_deleted` to parent + descendant reply authors, linked to the activity |
| GDPR link email task | `notify_export_link_emailed` | `export_link_emailed`, system actor (null) |

Mentions are no longer parsed: `@username` text creates no alert on creation or edit. A no-op edit returns before saving,
so it creates neither Activity nor notification. Post-change recipients come from
`PostQuerySet.participant_author_ids(post)`.

`notify_export_link_emailed` validates that the export exists and belongs to the recipient; a mismatch returns no
notification. It is the only notification created from a Celery task.

### Inbox and read state

`NotificationService.inbox(user)` delegates to `NotificationQuerySet.inbox_for(user)`:

- Filters `recipient=user`.
- Excludes actors the user blocked and actors who blocked the user.
- Orders by `-timestamp, -id` and selects actor/content-type relations.
- `username` on the legacy endpoint must equal the caller's username or 404.
- `unread_count` adds `unread()`; `mark_read`/`mark_all_read` update only unread rows on the same filtered queryset, so a
  blocked actor's notification cannot be marked/read/counted.
- `read_before(cutoff)` powers retention batches.

The serializer hydrates subjects lazily:

| Subject | Payload |
|---|---|
| Post | kind/id/availability, root/parent ids, title/excerpt (null if deleted), `is_deleted`, media summary |
| User | kind/id/availability, actor profile |
| Export | kind/id/availability (`status == ready` and not expired), status, expiry |
| Missing/unsupported | `{kind, id, available:false}` |

`hydrate_subjects` batches lookups for users, posts, and export requests so a page does not issue one query per row.
Export subjects are owner-checked again at serialization time.

REST endpoints (all authenticated, always scoped to caller):

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/notifications/` | Paginated inbox (20/page) |
| GET | `/api/v1/notifications/unread-count/` | Unread count |
| POST | `/api/v1/notifications/read-all/` | Mark all read |
| POST | `/api/v1/notifications/<pk>/read/` | Mark one read |
| POST | `/api/v1/notifications/toggle-read/` | Mark by body `{id}` |
| GET | `/api/v1/notifications/<username>/` | Legacy inbox; must be self |

Responses set `Cache-Control: private, no-store`. The list endpoint uses `NotificationPageSerializer.paginate`: page size
20, `count`/`next`/`previous`/`results`, and batched subject hydration for the page.

## Synchronous versus asynchronous

| Work | Timing |
|---|---|
| Activity row creation | Synchronous in the request/service transaction |
| AI outbox `Interaction` row creation | Synchronous `Activity.post_save` signal |
| Follow/vote notifications | Synchronous `post_save`/`pre_save` signals |
| Reply and post edit/delete notifications | Synchronous service calls inside the post transaction |
| GDPR link notification | Celery task `notify_export_link_emailed` |
| AI interaction delivery | Celery `drain_outbox` every 10 s, then per-user delivery tasks |
| Read-notification purge | Celery beat daily at 03:00 |
| GDPR export purge | Celery beat every 300 s |

If a notification signal raises, the originating request/service transaction can fail; there is no outbox for
notifications. The AI outbox is the only durable hand-off.

## Retention and operations

- Read notifications older than `NOTIFICATION_READ_RETENTION_DAYS` (default 90) are deleted by
  `apps.notifications.tasks.purge_read_notifications`, daily at 03:00, in up to 10 batches of 1000 (10,000 per run).
  Unread notifications are retained.
- `Activity` has **no retention or anonymization task**. Its `context` stores IP, user agent, referrer, path, and session
  key. The admin is read-only (no add/delete) and its search field is `properties__movie_id`, while producers write
  `media_id`/`tmdb_id`; expect that search to be ineffective for current rows.
- The notification admin allows viewing/filtering but is not an outbox or delivery console.
- To inspect counts:

```bash
docker compose exec -T api python manage.py shell -c "
from apps.activity.models import Activity
from apps.notifications.models import Notification
print('activity', Activity.objects.count())
print('unread', Notification.objects.filter(read=False).count())
print('read', Notification.objects.filter(read=True).count())
"
```

## Related pages

- [AI Gateway, Recommendations, and Chat](ai-recommendations-and-chat.md) — outbox delivery and its failure modes.
- [Social Feed and Discussions](social-feed-and-discussions.md) — post/reply/vote producers.
- [Data Model Reference](../reference/data-model.md) — `Activity` and `Notification` constraints.
- [Operations and Troubleshooting](../reference/operations.md) — purge and inspection commands.
