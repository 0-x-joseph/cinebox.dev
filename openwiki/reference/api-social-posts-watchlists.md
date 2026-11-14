---
type: reference
title: "API Reference: Social, Posts, Reactions, Preferences, and Watchlists"
description: Detailed endpoint reference for follow/block, posts/threads, votes/reactions, ratings, watchlists, and notifications with parameters, auth/ownership, pagination, errors, and side effects.
tags: [api, social, posts, reactions, ratings, watchlists, notifications, reference]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-e0ab9d54b3a0c945e536089a
    resource: repo://backend/apps/notifications/models.py
  - id: openwiki-source-c733d76f7f0369baa3d647e3
    resource: repo://backend/apps/notifications/services.py
  - id: openwiki-source-a86353a655fe27b7704af3fd
    resource: repo://backend/apps/notifications/urls.py
  - id: openwiki-source-8d770df6915c4b622abcb55c
    resource: repo://backend/apps/notifications/views.py
  - id: openwiki-source-2b0b09197869aafa2d74a656
    resource: repo://backend/apps/posts/managers.py
  - id: openwiki-source-d7c72bf8f7866d1d679fc1aa
    resource: repo://backend/apps/posts/services.py
  - id: openwiki-source-e04bad680d091d1bd8c277e3
    resource: repo://backend/apps/posts/urls.py
  - id: openwiki-source-85ae1fc67de1dd9f0bb15f68
    resource: repo://backend/apps/posts/views.py
  - id: openwiki-source-568dcb2f10e25ca5a5cac8bb
    resource: repo://backend/apps/preferences/services.py
  - id: openwiki-source-9feed0a1bc3a4de59d70f380
    resource: repo://backend/apps/preferences/urls.py
  - id: openwiki-source-4c0fac9a21a90fc406f36b0a
    resource: repo://backend/apps/reactions/serializers.py
  - id: openwiki-source-e52685b0676f03f810e86e18
    resource: repo://backend/apps/reactions/services.py
  - id: openwiki-source-67c322645f4fe382fcda2e35
    resource: repo://backend/apps/reactions/urls.py
  - id: openwiki-source-aed4c717bdd14e43d22fba48
    resource: repo://backend/apps/reactions/views.py
  - id: openwiki-source-4ac4f7580e3ccba1e4fe306b
    resource: repo://backend/apps/social/pagination.py
  - id: openwiki-source-5498a926dc690ff9f4a18947
    resource: repo://backend/apps/social/serializers.py
  - id: openwiki-source-d83054e232be3f4e5b7509c1
    resource: repo://backend/apps/social/services/block.py
  - id: openwiki-source-809558891590e76913de1c98
    resource: repo://backend/apps/social/urls.py
  - id: openwiki-source-4bd7f190215c0a610bed1751
    resource: repo://backend/apps/social/views/block.py
  - id: openwiki-source-0be007e1c341e974c72f82c2
    resource: repo://backend/apps/social/views/follow.py
  - id: openwiki-source-1e3cdf6c43c5699a84df217c
    resource: repo://backend/apps/watchlists/managers.py
  - id: openwiki-source-399891f63011e52f4cdb331f
    resource: repo://backend/apps/watchlists/models.py
  - id: openwiki-source-5bc4a85d27cf0e981fa7622a
    resource: repo://backend/apps/watchlists/permissions.py
  - id: openwiki-source-b019f62e56b4089ecd85b571
    resource: repo://backend/apps/watchlists/services.py
  - id: openwiki-source-a2886931f4b037f133c4f385
    resource: repo://backend/apps/watchlists/urls.py
  - id: openwiki-source-981bd3d3981e5c2e304e62a2
    resource: repo://backend/apps/watchlists/views.py
  - id: openwiki-source-11aa4ab3f8b71d8717a929a5
    resource: repo://backend/core/renderers.py
  - id: openwiki-source-6be4859da2e407b024535dfa
    resource: repo://front-end/app/backend/%5B...path%5D/route.ts
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# API Reference: Social, Posts, Reactions, Preferences, and Watchlists

All routes are under `/api/v1/`; responses use the standard envelope. Page-number endpoints return
`{count,next,previous,results}`, which the renderer unwraps to `data=results` and `meta.pagination`. Posts use raw
`limit`/`offset` and return `{count,results}` without next/previous.

## Social graph

Mounted at `/social/`; all routes require authentication.

| Method | Path | Request | Response |
|---|---|---|---|
| POST | `toggle-follow/<user_id>/` | path UUID; no body | 200 `{status:"followed"|"unfollowed"}` |
| GET | `followers/<username>/` | `page` (number or `last`) | 20/page `FollowPage` |
| GET | `followings/<username>/` | `page` | 20/page |
| GET | `followers/<username>/count/` | — | `{followers:int}` |
| GET | `following/<username>/count/` | — | `{following:int}` |
| POST | `blocks/` | `{user_id: UUID, reason?: ≤255}` | 201 block |
| DELETE | `blocks/<uuid:user_id>/` | — | 204 |
| GET | `blocks/<uuid:user_id>/status/` | — | `{is_blocked,has_blocked,is_blocked_by}` |
| GET | `blocks/list/` | `page` ≥1, `page_size` default 20 | blocked users with `user_id,username,reason,created_at` |
| GET | `blocks/blockers/` | — | all blockers `user_id,username,created_at` (no reason) |

Follow page result: `{id, follower: PublicUser, following: PublicUser, created_at}`. `PublicUser` is id, username,
display_name, avatar, bio, followers_count, following_count, timezone, created_at.

Errors: 400 self-follow/invalid UUID, 401, 403 blocked follow, 404 unknown user. Block: 400 self, 409 already blocked;
unblock 404 if absent. Side effects: follow/unfollow activity; follow notification; block deletes both follow directions
and invalidates caches. Follower lists do not enforce private-profile/block visibility.

## Posts and discussions

Mounted at `/posts/`.

| Method | Path | Auth | Request/query | Response |
|---|---|---|---|---|
| POST | `/` | User | `{media, title, body?}`; `media` is `"<tmdb_id>_<movie|tv>"`; title required ≤300 | 201 post |
| POST | `/<id>/reply/` | User | `{body, title?}`; body required | 201 post |
| GET | `/<id>/` | Public | — | 200 post |
| PATCH | `/<id>/edit/` | Author | `{title?, body?}` | 200 post |
| DELETE | `/<id>/delete/` | Author | — | 200 soft-deleted post |
| GET | `/<id>/thread/` | Public | — | 200 list of posts (root + descendants, max 2000) |
| GET | `media/<media_id>/feed/` | Public | `sort=hot|top|new` default hot; `limit` 1–100 default 20; `offset` ≥0 | 200 `{count,results}` |
| GET | `me/` | User | `limit` 1–100 default 20, `offset` | 200 `{count,results}` |
| GET | `user/<username>/movies/` | Public + profile access | `limit` 1–100 default 10, `offset`, `include_tv` bool | 200 `{count,results}` with media_title/poster/year/tmdb_id |

Post fields: id, author UUID, author_username, media id, parent/root ids, path, depth, title, body, is_deleted, upvotes,
downvotes, score, hot, my_vote, replies_count, created_at, updated_at.

Rules: depth ≤10; top-level title, reply body; soft delete clears title/body and hides content but retains row/children/
votes; deleted posts still appear with `is_deleted=true` until the UI filters them. Feed only top-level posts; count
includes deleted. `my_vote` is null for guests. Caches: detail 5m, thread 60s, feed 60s.

Errors: 400 invalid media/title/body/depth; 401; 403 non-author; 404 missing media/post/user. Side effects: post/reply/
edit/delete activity. Replies notify the parent author. Edits/deletions notify the parent author plus descendant reply
authors, once per activity; unchanged edits produce no activity or notification. Mentions are plain text and create no
alerts.

## Reactions

Mounted at `/reactions/`.

| Method | Path | Auth | Request | Response |
|---|---|---|---|---|
| POST | `media/<media_id>/` | User | `{kind:"like"|"dislike"}` | 201 created, 200 switched/removed; `{media_id,counts:{like,dislike},user_reaction}` |
| DELETE | `media/<media_id>/` | User | `{kind}` required | same toggle semantics; 200/201 |
| GET | `media/<media_id>/state/` | User | — | 200 state |
| POST | `bulk/` | User | `{media_ids:[str,...]}` 1–200, deduped | `{results:[{media_id,like_count,dislike_count,user_reaction}]}` |
| POST | `posts/<post_id>/upvote/` | User | — | 201 created / 200 toggled/removed; vote state |
| POST | `posts/<post_id>/downvote/` | User | — | same |
| POST | `posts/<post_id>/vote/` | User | `{value:1|-1}` | 201 created / 200 switched/removed |
| DELETE | `posts/<post_id>/vote/remove/` | User | — | 200 state |
| GET | `posts/<post_id>/vote/state/` | Public | — | `{post_id,upvotes,downvotes,score,user_vote}` |

Post-vote state machine: none→create; same→delete; other→switch. Media reactions: none→create; same→delete; other→switch.
`DELETE media/<id>/` still requires `kind` and is a toggle, not an unconditional remove. Side effects: activity; an
`upvote`/`downvote` notification on a new vote or direction switch, once per actor/target/direction; no alert on vote
removal or unchanged saves; media like/dislike to AI; post votes not to AI.

Errors: 400 invalid kind/value; 401; 404 media/post. Post vote state is public; media state is authenticated.

## Ratings and preferences

Mounted at `/preferences/`.

| Method | Path | Auth | Request/query | Response |
|---|---|---|---|---|
| POST | `media/<media_id>/rate/` | User | `{rate: 1.0–5.0}` | 200 rating `{id,media,media_title,rate,created_at,updated_at}` |
| DELETE | `media/<media_id>/rate/delete/` | User | — | 204; 404 if none |
| GET | `media/<media_id>/my-rate/` | User | — | 200 rating; 404 if none |
| GET | `ratings/me/` | User | — | list of ratings |
| POST | `ratings/bulk/` | User | `{items:[{media,rate}]}` | list of ratings |
| GET | `ratings/summary/` | User | — | `{total_rated,average_given}` |
| GET | `media/<media_id>/stats/` | Public | — | `{average,count,distribution}` |
| GET | `media/top-rated/` | Public | `min_votes` default 1, `limit` default 10 | list `{id,title,avg_rate,votes}` |

Ratings are 1–5, not 0–10. A missing `my-rate` is 404 (the Next proxy converts that optional case to 204). Side effects:
`MEDIA_RATED`/`RATE_REMOVED` activity; rate is doubled to 0–10 for the AI outbox. Caches: media stats 5m, user summary
5m, top 2m.

Errors: 400 out of range/bad media; 401; 404 media/rating. Stats/top are public; writes are authenticated.

## Watchlists

Mounted at `/watchlist/`.

| Method | Path | Auth | Request/query | Response |
|---|---|---|---|---|
| GET | `public/` | Public | `limit` default 50 | list `Watchlist` |
| GET | `trending/` | Public | `days` default 7, `limit` default 20 | list |
| GET | `by-media/<media_id>/` | Public | `page`, `page_size` default 20, max 100 (frontend uses 5) | page |
| GET | `mine/` | User | `page`, `page_size` | page |
| GET, POST | `user/<username>/` | Read visible; POST self | POST `{name,description?,visibility?}` | page / 201 list |
| GET | `user/<username>/public/` | Public + profile access | `page` | public page |
| GET | `user/<username>/search/` | Public | `q` | page |
| GET, PATCH, DELETE | `/<id>/` | Read visible; write owner | PATCH `{name?,description?,visibility?}` | detail/200/204 |
| POST | `/<id>/set-default/` | Owner | — | 200 list |
| GET | `/<id>/items/` | Auth + list visible | `status?` | page of items |
| POST | `/<id>/items/add/` | Owner | `{media_id,status?}` | 201/200 `{item,created}` |
| DELETE | `/<id>/items/<media_id>/` | Owner | — | 204/404 |
| PATCH | `/<id>/items/<media_id>/status/` | Owner | `{status}` | 200 item |
| POST | `move/<media_id>/` | Owner of both | `{from_watchlist_id,to_watchlist_id}` | 200 item |
| GET | `/<id>/stats/` | Auth + visible | — | `{plan_to_watch,watching,completed,dropped,total}` |
| GET | `/<id>/search/` | Auth + visible | `q` | page of items |
| GET, POST | `toggle/<media_id>/` | User | POST `{watchlist_id?,status?}` | saved state / `{in_watchlist,item_id?}` |

`Watchlist`: id, name, description, visibility (`public|private|followers_only`), visibility_label, owner_username,
item_count, is_default, created_at, updated_at.
`WatchlistItem`: id, media id, media_title, media_poster, status (`plan_to_watch|watching|completed|dropped`),
status_label, added_at, updated_at.

Rules: one default list per user, unique names per user, unique item per list. Default cannot be deleted; toggle without a
list removes the title from all user lists if present anywhere. Visibility: public/own/followers-only with no block.
Item/stats reads are authenticated and list-visible; writes owner-only.

Errors: 400 duplicate name/item/status; 401; 403 private/non-owner/block; 404 user/list/media/item. Side effects:
watchlist activity; AI outbox watchlist/removed events; cache invalidation.

## Notifications

Mounted at `/notifications/`; all authenticated and self-scoped.

| Method | Path | Query/body | Response |
|---|---|---|---|
| GET | `/` | `page` | 20/page notifications |
| GET | `unread-count/` | — | `{unread_count}` |
| POST | `read-all/` | — | `{updated}` |
| POST | `/<pk>/read/` | — | `{id,read}` |
| POST | `toggle-read/` | `{id}` | `{id,read}` |
| GET | `/<username>/` | — | legacy; must be self |

Notification: id, event_type, actor profile/null, subject (`post`/`user`/`export` or unavailable), read, timestamp.
`event_type` is one of `follow`, `upvote`, `downvote`, `reply`, `post_updated`, `post_deleted`, `export_link_emailed`.
Post subjects include media summary and deleted/availability flags; exports are available only when ready/unexpired and
owned by the recipient. Blocked actors are excluded in both directions; self-actions are never notified. Vote alerts are
deduplicated per actor/target/direction, and post-change alerts per recipient/activity. Errors: 401; 404 wrong
username/notification.

## Pagination shapes

| Endpoint family | Shape |
|---|---|
| Social/followers, watchlists, notifications | `{count,next,previous,results}` (page number) |
| Posts feed/me/user movies | `{count,results}` (limit/offset, no links) |
| Ratings list | array |
| Watchlist items | `{count,next,previous,results}` |

The renderer moves `results` to `data` and page metadata to `meta.pagination` for the first shape; posts’ `{count,results}`
also matches the renderer’s count+results rule, producing `data=results` and `meta.pagination` with null links.

## Related pages

- [Posts and Reactions Backend](../backend/posts-and-reactions.md)
- [Preferences and Watchlists Backend](../backend/preferences-and-watchlists.md)
- [Notifications and Activity Backend](../backend/notifications-and-activity.md)
- [Social Graph Backend](../backend/social.md)
- [API Endpoint Reference](api-endpoints.md)
