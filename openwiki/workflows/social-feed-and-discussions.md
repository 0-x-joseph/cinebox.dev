---
type: workflow
title: Social Feed and Discussions
description: Discussion posts, replies, thread path/depth semantics, hot/top/new ranking, offset pagination, soft deletion, post votes, media reactions, and how these actions feed activity, notifications, and the AI outbox.
tags: [posts, discussions, threads, votes, reactions, ratings, feed]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-124b7ad60d1fd68b7e898653
    resource: repo://backend/apps/ai_gateway/mappers.py
  - id: openwiki-source-0dc9462c97427a9e178a7215
    resource: repo://backend/apps/notifications/signals.py
  - id: openwiki-source-2b0b09197869aafa2d74a656
    resource: repo://backend/apps/posts/managers.py
  - id: openwiki-source-af4dd44f4b2b662184b16d2b
    resource: repo://backend/apps/posts/models.py
  - id: openwiki-source-d7c72bf8f7866d1d679fc1aa
    resource: repo://backend/apps/posts/services.py
  - id: openwiki-source-85ae1fc67de1dd9f0bb15f68
    resource: repo://backend/apps/posts/views.py
  - id: openwiki-source-568dcb2f10e25ca5a5cac8bb
    resource: repo://backend/apps/preferences/services.py
  - id: openwiki-source-da142590b1bee211a5fecdf5
    resource: repo://backend/apps/reactions/models.py
  - id: openwiki-source-e52685b0676f03f810e86e18
    resource: repo://backend/apps/reactions/services.py
  - id: openwiki-source-aed4c717bdd14e43d22fba48
    resource: repo://backend/apps/reactions/views.py
  - id: openwiki-source-1139fa24f6cb662ada0b5838
    resource: repo://front-end/components/media/post-thread.tsx
  - id: openwiki-source-87f46294d1968cea24080c28
    resource: repo://front-end/lib/posts-api.ts
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Social Feed and Discussions

The community layer has three separate interaction types:

- **Posts** (`apps.posts`): titled top-level discussions and nested replies attached to a `Media` row.
- **Post votes** (`apps.reactions.PostVote`): one ±1 vote per user per post.
- **Media reactions** (`apps.reactions.Reaction`): one like/dislike per user per title.

Ratings (`apps.preferences`) are a fourth, separate signal: a 1–5 score per user per title.

## Posts and threads

### Model and path semantics

`Post` has `author`, `media`, nullable `parent` and `root` self-FKs, `path` (Char 512), `depth`, `title` (300), `body`,
`is_deleted`, and timestamps. A top-level post has `parent=NULL`, `depth=0`, and `root` pointing to itself. A reply sets
`root = parent.root or parent`, `depth = parent.depth + 1`, and:

```text
root path:   00000042
reply path:  00000042/00000043
```

`path` is zero-padded 8-digit post ids, so lexical ordering matches creation/thread order. `MAX_DEPTH = 10`; a reply whose
`parent.depth + 1 > 10` is rejected with `DepthLimitExceeded` (400). Replies at depth 10 are the deepest allowed; the
frontend hides the reply action at `depth >= 10`.

`PostQuerySet`:

- `top_level_for_media(media)` filters `parent IS NULL` (deleted posts are still included).
- `in_thread(root_id)` filters `pk=root_id OR root_id=root_id`, ordered by `path`.
- `with_counts()` annotates `upvotes`, `downvotes`, and `replies_count` (`Count("children")`, direct children only).
- `newest()` orders `-created_at`; `top_ranked()` orders `(upvotes - downvotes) DESC, created_at DESC`.

### Create, reply, edit, delete

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/v1/posts/` | Authenticated; body `{media, title, body?}`; title required (stripped, ≤300); returns 201 |
| POST | `/api/v1/posts/<id>/reply/` | Authenticated; body `{body, title?}`; body required; depth check; returns 201 |
| GET | `/api/v1/posts/<id>/` | Public detail |
| PATCH | `/api/v1/posts/<id>/edit/` | Author only; title/body partial; top-level must keep a nonempty title, replies a nonempty body |
| DELETE | `/api/v1/posts/<id>/delete/` | Author only; soft delete |
| GET | `/api/v1/posts/<id>/thread/` | Public; root + all descendants, path order, max 2000 nodes |
| GET | `/api/v1/posts/media/<media_id>/feed/` | Public; top-level feed, `sort=hot|top|new`, `limit` 1–100, `offset` |
| GET | `/api/v1/posts/me/` | Authenticated; own posts, newest first |
| GET | `/api/v1/posts/user/<username>/movies/` | Public but private-profile/block enforced; `include_tv`, `limit` 1–100 |

Soft delete sets `is_deleted=True`, clears `title` and `body`, and keeps the row, replies, and votes. A deleted post still
appears in detail/thread/feed payloads with `is_deleted=true` and empty text; the frontend hides deleted nodes and filters
them from rendered reply counts. Editing a deleted post is rejected. A repeated delete is a no-op and logs no second
activity. There is no hard-delete endpoint and no cascade delete of the subtree.

`PostService.reply` writes `POST_CREATED` and notifies the parent author. Edits and deletions log `POST_UPDATED` or
`POST_DELETED` and notify the parent author plus authors of descendant replies, once per activity. An edit whose title and
body are unchanged returns early and creates no activity or notification. `@username` text is plain text and creates no
alerts.

Potential edge: `reply` does not reject a deleted parent; it only checks depth. The UI normally prevents replying to a
deleted node, and `notify_reply` returns no alert for a deleted parent.

### Ranking and pagination

- `new`: `-created_at` over the filtered queryset.
- `top`: `(upvotes - downvotes) DESC, created_at DESC`.
- `hot`: `sign(score) * log10(max(|score|, 1)) + created_at.timestamp()/45000`, rounded to 7 decimals. The feed first takes
  the top 2000 by score (`THREAD_NODE_LIMIT`) and then sorts that candidate set by hot score; it is not a global scan of
  every post ever created.

Feed pagination is a raw `limit`/`offset` window over the top-level dataset, with a `count` of all top-level posts
(including deleted). `limit` defaults to 20 and is capped at 100. The frontend requests 10 at a time and treats a short
page as the end.

### Caching

- Post detail: 5 minutes (`post:<id>` namespace).
- Thread: 60 seconds (`thread:<root_id>` namespace), capped at 2000 nodes.
- Feed: 60 seconds per media/sort/limit/offset (`feed:<media_id>` namespace).
- Create/reply/edit/delete and vote changes invalidate the post, thread, and feed namespaces; vote changes also invalidate
  the reaction count cache.
- Cache reads are fail-open; a Redis outage falls back to the database.

## Post votes

`PostVote` enforces `unique(user, post)` and a `value IN (1, -1)` check.

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/v1/reactions/posts/<id>/upvote/` | Set/remove an upvote |
| POST | `/api/v1/reactions/posts/<id>/downvote/` | Set/remove a downvote |
| POST | `/api/v1/reactions/posts/<id>/vote/` | Body `{value: 1|-1}` |
| DELETE | `/api/v1/reactions/posts/<id>/vote/remove/` | Remove the vote |
| GET | `/api/v1/reactions/posts/<id>/vote/state/` | Public vote state |

`PostVoteService.set_vote` is a toggle/switch state machine:

- No existing vote → create (`action=created`, HTTP 201).
- Existing vote with the same value → delete (`action=removed`, HTTP 200).
- Existing vote with the other value → update (`action=switched`, HTTP 200).

So `POST upvote` is not idempotent “set to +1”; calling it twice removes the upvote. The frontend mirrors this by removing
when `my_vote === value` and otherwise calling upvote/downvote. `remove_vote` always returns 200 and logs activity only if
a row was deleted.

Vote counts are cached for 2 minutes and invalidated on any vote change. `PostQuerySet.with_counts()` and
`PostVoteService.get_counts()` are separate paths; list/detail payloads use the annotated counts, while the vote-state
endpoint uses the reaction service. Both reflect the same rows.

### Side effects

- `UPVOTE_POST` / `DOWNVOTE_POST` / `REACTION_REMOVED` Activity rows.
- A new vote or direction switch creates an `upvote`/`downvote` notification for the post author, once per actor, target,
  and direction. Unchanged saves, metadata saves, and vote removal create no alert. Self-votes and blocked pairs are
  suppressed by `NotificationService`.
- Post votes are **not** sent to the AI service: the AI outbox mapper handles only media-level like/dislike, not post
  votes.

## Media reactions

`Reaction` enforces `unique(user, media)` and kind `like`/`dislike`.

| Method | Path | Behavior |
|---|---|---|
| POST, DELETE | `/api/v1/reactions/media/<media_id>/` | Both require body `{kind}`; toggle semantics |
| GET | `/api/v1/reactions/media/<media_id>/state/` | Authenticated counts and user reaction |
| POST | `/api/v1/reactions/bulk/` | `{media_ids: [...]}`, 1–200 unique ids; counts + user reactions |

The legacy DELETE is **not** an unconditional remove: it calls the same toggle with a required `kind`. Repeating the same
kind removes it; sending the other kind switches it. The response is 201 when a reaction was created, otherwise 200, and
returns `{media_id, counts:{like,dislike}, user_reaction}`.

Side effects: `LIKE`/`DISLIKE`/`REACTION_REMOVED` Activity rows; no notification; the AI outbox maps `LIKE`/`DISLIKE` to
`like`/`dislike` (the removal event is not mapped). Media reaction counts are not cached in the view; the bulk endpoint
aggregates in one query group.

## Ratings

Ratings are covered with the media domain, but they belong in this event map:

- `POST /preferences/media/<id>/rate/` writes a 1.0–5.0 `MediaPreference`.
- Activity `MEDIA_RATED` carries the 1–5 value.
- No notification is created.
- The AI outbox doubles the value to 0–10 for its interaction payload.

## Action → side-effect matrix

| Action | Activity | Notification | AI outbox |
|---|---|---|---|
| Create top-level post | `post_created` | — | — |
| Reply | `post_created` | `reply` to parent author | — |
| Edit post | `post_updated` | `post_updated` to parent + descendant authors, per activity | — |
| Delete post | `post_deleted` | `post_deleted` to parent + descendant authors, per activity | — |
| Upvote | `liked_post` (`UPVOTE_POST`) | `upvote` to author on new/switch | — |
| Downvote | `downvote_post` | `downvote` to author on new/switch | — |
| Remove vote | `reaction_removed` | — | — |
| Like/dislike media | `like`/`dislike` | — | `like`/`dislike` |
| Remove media reaction | `reaction_removed` | — | — |
| Rate media | `media_rated` | — | `rate` (doubled) |

## Frontend

`/media/[mediaType]/[tmdbId]` renders the media detail, community ratings, personal rating, and the discussion timeline.

| Client | Responsibility |
|---|---|
| `lib/posts-api.ts` | Feed/thread/create/reply/edit/delete/vote helpers; `POSTS_PER_PAGE=10`; optimistic vote state application |
| `lib/community-api.ts` | Ratings summary/stats/top, bulk ratings, my posts, block status/list/block/unblock |
| `components/media/post-thread.tsx` | Thread UI, reply/edit/delete dialogs, vote buttons, depth-aware reply action, deleted-node hiding |
| `components/media/post-composer.tsx` | Expanding composer (first line title, remaining body; Ctrl/Cmd+Enter submit) |
| `components/media/media-discussion.tsx` | Sort tabs, pagination, guest/signed-in states |
| `components/media/community-ratings.tsx`, `personal-rating.tsx` | Public stats and the user's 1–5 rating |

Guest users can read posts and vote state; posting, replying, editing, deleting, and voting require authentication.
Optimistic vote updates are rolled back on failure. The UI hides deleted posts/replies and shows “Deleted post” where a
deleted node is retained.

## Related pages

- [Notifications and Activity](notifications-and-activity.md) — signal timing and retention.
- [Media Catalog, Discovery, Ratings, and Watchlists](media-catalog-and-watchlists.md) — media and rating storage.
- [AI Gateway, Recommendations, and Chat](ai-recommendations-and-chat.md) — what Activity reaches the AI service.
- [Data Model Reference](../reference/data-model.md) — `Post`, `PostVote`, `Reaction` constraints.
