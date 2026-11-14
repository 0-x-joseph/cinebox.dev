---
type: reference
title: Posts and Reactions Backend
description: Django posts/threads and reactions implementation — path/depth invariants, ranking and caches, soft deletion, post-vote and media-reaction state machines, activity/notification/AI side effects, and tests.
tags: [backend, posts, threads, votes, reactions, ranking, caching]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-124b7ad60d1fd68b7e898653
    resource: repo://backend/apps/ai_gateway/mappers.py
  - id: openwiki-source-2b0b09197869aafa2d74a656
    resource: repo://backend/apps/posts/managers.py
  - id: openwiki-source-af4dd44f4b2b662184b16d2b
    resource: repo://backend/apps/posts/models.py
  - id: openwiki-source-d7c72bf8f7866d1d679fc1aa
    resource: repo://backend/apps/posts/services.py
  - id: openwiki-source-da142590b1bee211a5fecdf5
    resource: repo://backend/apps/reactions/models.py
  - id: openwiki-source-4c0fac9a21a90fc406f36b0a
    resource: repo://backend/apps/reactions/serializers.py
  - id: openwiki-source-e52685b0676f03f810e86e18
    resource: repo://backend/apps/reactions/services.py
  - id: openwiki-source-aed4c717bdd14e43d22fba48
    resource: repo://backend/apps/reactions/views.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Posts and Reactions Backend

`apps.posts` owns discussion posts/threads; `apps.reactions` owns post votes and media like/dislike reactions. They are
separate state machines even though both are “votes” in the UI. Ratings live in `apps.preferences`.

## Post model and invariants

`Post`:

| Field | Type |
|---|---|
| `author` | FK User, cascade |
| `media` | FK Media, cascade |
| `parent` | nullable self-FK, cascade |
| `root` | nullable self-FK, cascade |
| `path` | Char(512), indexed |
| `depth` | PositiveSmallInteger, indexed, default 0 |
| `title` | Char(300), blank |
| `body` | Text, blank |
| `is_deleted` | Boolean |
| `created_at`/`updated_at` | DateTime |

Indexes: `(root, path)`, `(root, depth)`, `(parent, created_at)`, `(author, -created_at)`, `(media, -created_at)`,
`(media, parent, -created_at)`.

Invariants enforced by `PostService`:

- Top-level: `parent=NULL`, `depth=0`, `root` points to itself, `path` is `f"{id:08d}"`.
- Reply: `root=parent.root or parent`, `depth=parent.depth+1`, `path=f"{parent.path}/{id:08d}"`,
  `title` is optional and `body` required.
- `MAX_DEPTH=10`; `parent.depth+1 > 10` raises `DepthLimitExceeded` (400). Depth 10 is the deepest allowed.
- `path` zero-padding makes lexical order match thread order.
- `root` for a top-level post is itself, so `root_id` is non-null for all rows created through the service.

`PostQuerySet`:

- `top_level_for_media(media)` = `media=media, parent__isnull=True` (includes soft-deleted rows).
- `in_thread(root_id)` = `pk=root_id OR root_id=root_id`, ordered `path`.
- `with_counts()` annotates `upvotes`, `downvotes`, `replies_count` (`Count("children", distinct=True)`, direct children
  only).
- `newest()` = `-created_at`; `top_ranked()` = `(upvotes-downvotes) DESC, created_at DESC`.
- `participant_author_ids(post)` returns distinct authors of the parent post plus every descendant reply below `post`,
  using the root/path prefix. Edit/delete notifications use it.
- `movie_comments_by(author, include_tv=False)` filters non-deleted movie/tv posts and orders `-created_at,-pk`.

## Create, reply, edit, delete

| Method | Path | Auth | Validation |
|---|---|---|---|
| POST | `/api/v1/posts/` | Authenticated | `media` required; top-level title required after trim |
| POST | `/<id>/reply/` | Authenticated | body required after trim; depth check |
| GET | `/<id>/` | Public | detail, including soft-deleted |
| PATCH | `/<id>/edit/` | Author | title/body optional; top-level must keep title; reply must keep body |
| DELETE | `/<id>/delete/` | Author | soft delete |
| GET | `/<id>/thread/` | Public | root + descendants, path order, max 2000 nodes |
| GET | `/media/<media_id>/feed/` | Public | top-level feed, sort/limit/offset |
| GET | `/me/` | Authenticated | own posts, newest |
| GET | `/user/<username>/movies/` | Public + profile access | movie posts; `include_tv`, limit/offset |

`PostService.reply` logs `POST_CREATED`, then calls `NotificationService.notify_reply`, which notifies the parent author
(no mention parsing). `PostService.update_post` validates the combined title/body, returns early when both are unchanged,
and otherwise saves and logs `POST_UPDATED`, then calls `notify_post_changed` with that activity id. `delete_post` logs
`POST_DELETED` and calls `notify_post_changed` for the same participant set. Participants are the parent author plus the
authors of descendant replies.

Soft delete sets `is_deleted=True`, clears `title` and `body`, and saves only those fields. It keeps votes and children. A
deleted post still appears in detail/thread/feed with `is_deleted=true` and empty strings; the frontend hides deleted
nodes. A repeated delete is a no-op and logs no second activity. `update_post` rejects a deleted post. `reply` does not
reject a deleted parent; it only checks depth, although the UI normally hides the action and `notify_reply` returns
without an alert when the parent is deleted. `@username` text is plain text and creates no notification.

`PostService.detail` caches `post:<id>` for 5 minutes. `thread` caches `thread:<root_id>` for 60 seconds and slices
`THREAD_NODE_LIMIT=2000`. `feed` caches `feed:<media_id>` for 60 seconds per sort/limit/offset.

`_invalidate_posts` bumps namespaces for `post:<id>`, `thread:<root_id||id>`, and `feed:<media_id>`. Create/reply/edit/
delete and vote changes call it; cache helpers fail open.

## Feed ranking

Constants:

```python
FEED_DEFAULT_LIMIT = 20
FEED_MAX_LIMIT = 100
THREAD_NODE_LIMIT = 2000
MAX_DEPTH = 10
```

`hot_score(score, created_at) = sign(score) * log10(max(abs(score), 1)) + created_at.timestamp() / 45000`, rounded to 7
decimals.

`_feed_page`:

- `new`: queryset `.newest()` then `offset:offset+limit`.
- `top`: `.top_ranked()` then slice.
- `hot`: takes the top **2000 by score** (`top_ranked()[:2000]`), sorts that candidate set by `hot_score`, then slices.
  This is not a global scan of every post; a very old high-score post outside the top 2000 by raw score is excluded from
  hot ranking.

Feed `count` is the total top-level rows (including deleted), not the number returned. `limit` is 1–100; the serializer
rejects invalid sort/limit/offset with a 400 `{"error": "..."}` shape.

## Post votes

`PostVote`:

- `unique(user, post)`, `value IN (1,-1)` check.
- Indexes `(post, value)`, `(user, -created_at)`.
- `PostVoteService.set_vote(user, post, value)` locks the user row and `select_for_update`s the vote.

State machine:

| Existing | Requested | Result | HTTP |
|---|---|---|---|
| none | +1/-1 | create | 201 |
| same | +1/-1 | delete (toggle off) | 200 |
| opposite | +1/-1 | switch value | 200 |
| any | remove endpoint | delete | 200 |

Views:

- `POST /reactions/posts/<id>/upvote/`
- `POST /downvote/`
- `POST /vote/` body `{value: 1|-1}`
- `DELETE /vote/remove/`
- `GET /vote/state/` (public; `user_vote` null for guests)

`_vote_state_response` returns post id, upvotes, downvotes, score, user vote; 201 only when the action is `created`.
`remove_vote` always returns 200 and logs only if a row was deleted.

Counts are cached for 2 minutes in `react:v1:post:<id>` via `namespaced_cache_key`; every set/remove invalidates the
reaction namespace and calls `PostService.invalidate_post`, which also clears detail/thread/feed.

Side effects:

- Activity `UPVOTE_POST` (`"liked_post"`), `DOWNVOTE_POST`, or `REACTION_REMOVED`.
- A new vote or direction switch creates an `upvote`/`downvote` notification for the post author, once per actor, target,
  and direction. Re-saving the current value, metadata-only saves, and vote removal create no alert.
- Post votes are **not** mapped to the AI outbox. Only media like/dislike is.

## Media reactions

`Reaction`:

- `unique(user, media)`, kind `like`/`dislike`.
- Index `(media, kind)`.

`ReactionService.toggle(user, media, kind)`:

| Existing | Requested | Result |
|---|---|---|
| none | like/dislike | create |
| same kind | like/dislike | delete |
| other kind | like/dislike | switch |

The route `POST/DELETE /reactions/media/<media_id>/` **requires** `{kind}` for both methods and uses the same toggle for
both. DELETE is not an unconditional remove. Response is 201 when created, 200 when switched/removed, with
`{media_id, counts:{like,dislike}, user_reaction}`.

Other endpoints:

- `GET /reactions/media/<id>/state/` — authenticated counts + current user reaction.
- `POST /reactions/bulk/` — `{media_ids:[...]}` 1–200, deduplicated; per-media like/dislike counts and user reaction.
  Does not write.

Side effects: Activity `LIKE`/`DISLIKE`/`REACTION_REMOVED`; no notification; AI outbox maps `LIKE`/`DISLIKE` to
`like`/`dislike`, but `REACTION_REMOVED` is not mapped. Counts are aggregated on demand (no view-level cache); post votes
use the separate count cache.

## Action/notification/AI summary

| Write | Activity | Notification | AI |
|---|---|---|---|
| Create top-level post | `post_created` | — | — |
| Reply | `post_created` | reply to parent author | — |
| Edit post | `post_updated` | post_updated to participants (per activity) | — |
| Delete post | `post_deleted` | post_deleted to participants (per activity) | — |
| Upvote | `liked_post` | upvote to author (new/switch) | — |
| Downvote | `downvote_post` | downvote to author (new/switch) | — |
| Remove vote | `reaction_removed` | — | — |
| Media like/dislike | `like`/`dislike` | — | like/dislike |
| Remove media reaction | `reaction_removed` | — | — |

Vote/follow notifications are created synchronously by `notifications.signals`; reply and post-change notifications are
synchronous service calls from `PostService`. See
[Notifications and Activity Backend](notifications-and-activity.md).

## Frontend

`lib/posts-api.ts` uses `POSTS_PER_PAGE=10`, supports `hot/top/new`, applies optimistic vote state and rolls back on
failure, and parses the feed/thread shapes. `components/media/post-thread.tsx` hides deleted nodes, shows the reply action
only below depth 10, and supports reply/edit/delete dialogs. `lib/community-api.ts` handles ratings, blocks, and my posts.
The media detail page composes these with ratings and recommendations. See
[Frontend Home, Discover, and Media Pages](../frontend/home-discover-media.md).

## Tests

`apps/posts/tests.py` covers creation/reply validation, depth/path/root, soft delete, feed sorts/limits, thread cap,
author checks, profile access, caching, and reply/edit/delete notification behavior. `apps/reactions/tests.py` covers
toggle/switch/remove, idempotency, counts, bulk states, activity, cache invalidation, vote state, and upvote/downvote alert
semantics. Full commands: [Testing and Quality Gates](../reference/testing.md).

## Related pages

- [Social Feed and Discussions](../workflows/social-feed-and-discussions.md) — user-facing discussion behavior.
- [Notifications and Activity Backend](notifications-and-activity.md) — signal producers.
- [API Reference: Social, Posts, Reactions, Preferences, and Watchlists](../reference/api-social-posts-watchlists.md)
- [Backend Data Model](../reference/data-model-backend.md)
