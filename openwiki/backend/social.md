---
type: reference
title: Social Graph Backend
description: Follow and Block models, locking and count signals, follower/following/count endpoints, block status/list semantics, cache keys/invalidation, and cross-domain block effects.
tags: [backend, social, follow, block, privacy, caching]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-e81e3c78fdc09b61f3cedbe4
    resource: repo://backend/apps/chat/services.py
  - id: openwiki-source-c733d76f7f0369baa3d647e3
    resource: repo://backend/apps/notifications/services.py
  - id: openwiki-source-0dc9462c97427a9e178a7215
    resource: repo://backend/apps/notifications/signals.py
  - id: openwiki-source-a4a679973007069a1833dab6
    resource: repo://backend/apps/social/models.py
  - id: openwiki-source-5498a926dc690ff9f4a18947
    resource: repo://backend/apps/social/serializers.py
  - id: openwiki-source-d83054e232be3f4e5b7509c1
    resource: repo://backend/apps/social/services/block.py
  - id: openwiki-source-96a3962bcc524c10cacd2e8e
    resource: repo://backend/apps/social/services/common.py
  - id: openwiki-source-2330b301c126be1c3a06dc6d
    resource: repo://backend/apps/social/services/follow.py
  - id: openwiki-source-ec47b00772255dc91669ddca
    resource: repo://backend/apps/social/signals.py
  - id: openwiki-source-0be007e1c341e974c72f82c2
    resource: repo://backend/apps/social/views/follow.py
  - id: openwiki-source-5bab3468019e57e34e219c61
    resource: repo://backend/apps/users/services.py
  - id: openwiki-source-1e3cdf6c43c5699a84df217c
    resource: repo://backend/apps/watchlists/managers.py
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# Social Graph Backend

`apps.social` owns the directed follow graph and the directional block graph. Both use pair locks and cache invalidation;
blocks also affect profile content, notifications, and chat. The implementation is not a single permission layer — each
consumer calls `UserService`, `BlockService`, or `ConversationAccessService` as needed.

## Models

### Follow

| Field | Constraint |
|---|---|
| `follower` | FK User, cascade |
| `following` | FK User, cascade |
| `created_at` | auto_now |

- `unique_together (follower, following)`.
- Ordering `-created_at`.
- Indexes `(follower, -created_at)`, `(following, -created_at)`.
- `clean()` rejects self-follow; `save()` calls `full_clean()` before writing.

### Block

| Field | Constraint |
|---|---|
| `blocker` | FK User, cascade |
| `blocked` | FK User, cascade, related_name `blocker_by` |
| `reason` | Char(255), blank/null |
| `created_at` | auto |

- `unique_block` on `(blocker, blocked)`.
- `no_self_block` check constraint `blocker != blocked`.
- Indexes on `blocker` and `blocked`.

`reason` is a private note for the blocker. `BlockedUserSerializer` exposes it in “users I blocked”; `BlockerUserSerializer`
does not expose it in “users who blocked me”.

## Follow service

`lock_user_pair(user_a, user_b)` selects both rows ordered by pk with `select_for_update()`; all follow/block writes use it
to avoid deadlocks and count races.

| Method | Behavior |
|---|---|
| `follow_user(follower, target)` | lock pair; reject if either block; `get_or_create`; invalidate on created |
| `unfollow_user(follower, target)` | lock pair; delete; invalidate if deleted |
| `toggle_follow(follower, target)` | lock pair; delete if following, else create; log activity; return `followed`/`unfollowed` |
| `is_following` | existence query |
| `get_following` / `get_followers` | select_related follow rows |
| `get_following_count` / `get_followers_count` | read denormalized `User` counters |
| `get_following_list` / `get_followers_list` | cached serializer data, 300 s |

`toggle_follow` logs `FOLLOWED_USER` or `UNFOLLOWED_USER` with `target_user_id`. The follow `post_save` signal creates a
`follow` notification to the target (self/block suppression in `NotificationService`). Unfollow has no notification.

### Counters

`social/signals.py`:

- `post_save` Follow (created): `followers_count +1` on `following`, `following_count +1` on `follower` via `F()`.
- `post_delete`: decrement both, guarded by `>0` reads before update.

The counters are denormalized and read directly by the count endpoints. A concurrent follow/unfollow is serialized by
`lock_user_pair`; signal updates use `F()` so they do not read-modify-write in Python.

### Follow caches

| Key | TTL |
|---|---|
| `social:followings:v1:<username>` | 300 s |
| `social:followers:v1:<username>` | 300 s |

`invalidate_follow_caches` clears both usernames' list keys on commit and invalidates both public profile caches.
`invalidate_profile_lists` (used on username changes) collects all follower/following usernames and clears their list keys.

## Follow views

All require authentication (`IsAuthenticated`).

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/v1/social/toggle-follow/<user_id>/` | UUID validation; target 404; block → 403; self-follow → 400; returns `{status}` |
| GET | `/followers/<username>/` | Paginated 20/page; target 404 |
| GET | `/followings/<username>/` | Same |
| GET | `/followers/<username>/count/` | `{followers}` |
| GET | `/following/<username>/count/` | `{following}` |

`toggle_follow` accepts no body; target id is in the path. The follow service raises Django `PermissionDenied` for blocks,
which the view converts to 403. `FollowTargetSerializer` validates UUID before lookup.

**Privacy gaps in the current code:**

- Follower/following list and count endpoints do not consult `is_private` or blocks beyond authentication. Any
  authenticated user can list a private profile's graph.
- `toggle_follow` checks blocks but not `is_private`; a user can follow a private account.
- List caches are keyed by username and are not per-viewer; the returned rows are not filtered by the viewer's blocks.

## Block service

Cache keys:

```text
social:v1:user:<id>:blocked_ids
social:v1:user:<id>:blocker_ids
social:v1:user:<id>:block_version
social:v1:pair:<lo>:<hi>:blocked
```

TTLs: 600 s for blocked ids, blocker ids, and pair status; block-version key uses the same TTL and increments on each
invalidation. The pair key sorts the two UUID strings so direction does not matter.

| Method | Behavior |
|---|---|
| `block(blocker, blocked, reason)` | reject self; lock pair; `get_or_create`; 409 if exists; delete follows in both directions; invalidate follow + block caches |
| `unblock(blocker, blocked)` | delete; 404 if absent; invalidate |
| `has_blocked(a,b)` | directional existence |
| `is_blocked(a,b)` | either-direction cached pair lookup |
| `list_blocked_by` / `list_blockers_of` | querysets |
| `get_blockers` | all blockers, no pagination; excludes reason |
| `blocked_user_ids` / `blocker_user_ids` | cached lists |
| `blocked_both_ways_ids` | union |
| `exclude_blocked(queryset, user, user_field)` | exclude both directions |
| `blocked_ids_paginated` | page/page_size; cached by block version + params hash; includes private reason |

`block` does not write an Activity row. `unblock` also does not. Follow deletion caused by block does not create
unfollow activity because it deletes rows directly rather than calling `toggle_follow`.

## Block views

All require authentication.

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/v1/social/blocks/` | body `{user_id, reason?}`; 201; 400 self; 409 already |
| DELETE | `/blocks/<uuid:user_id>/` | 204; 404 absent |
| GET | `/blocks/<uuid:user_id>/status/` | `{is_blocked, has_blocked, is_blocked_by}` |
| GET | `/blocks/list/` | paginated blocked users with reason |
| GET | `/blocks/blockers/` | all blockers, no reason |

`CreateBlockSerializer` requires UUID `user_id` and optional `reason` max 255. `BlockStatusSerializer` exposes direction
flags. `BlockedUsersQuerySerializer` page ≥1, page_size default 20 (no upper bound in the serializer).

## Cross-domain block effects

| Area | Effect |
|---|---|
| Follow | `follow_user`/`toggle_follow` reject blocks with 403 |
| Profile content | `UserService.enforce_profile_content_access` rejects either-direction blocks for profile-scoped watchlists and movie posts |
| Notifications | `NotificationService.notify` suppresses blocked pairs; inbox excludes blocked/blocker actors |
| Chat | direct creation and sends call `ConversationAccessService.require_unblocked`; consumer `chat_message` drops blocked senders' frames |
| Watchlists | `visible_to` excludes followers-only lists for blocked pairs; public discovery does not consult blocks |
| Social lists | follower/following list endpoints do **not** consult blocks |

## Serializers

- `FollowSerializer`: id, nested public follower/following, created_at.
- `FollowStatusSerializer`: `followed`/`unfollowed`.
- `FollowTargetSerializer`: UUID user_id.
- `FollowersCountSerializer`: `{followers}`; `FollowingCountSerializer`: `{following}`.
- `BlockSerializer`: id, blocker/blocked ids + usernames, reason, created_at.
- `CreateBlockSerializer`: user_id UUID, optional reason.
- `BlockStatusSerializer`: user_id + three booleans.
- `BlockedUserSerializer`: user_id, username, reason, created_at.
- `BlockerUserSerializer`: user_id, username, created_at (no reason).
- `FollowPagination`: 20/page.

## Tests

`apps/social/tests/test_refactor.py` (22 methods) and `test_security.py` (8) cover follow toggle/self/block, count
signals, list/count endpoints, cache invalidation, block CRUD/status/list, privacy checks, and concurrency-safe behavior.
The suite runs with LocMem cache and the normal test DB. Full commands:
[Testing and Quality Gates](../reference/testing.md).

## Related pages

- [Users and Authentication App Internals](users-and-auth.md) — profile privacy helper.
- [Chat Backend](chat.md) — participant/block messaging rules.
- [Accounts, Profiles, and Social Graph](../workflows/accounts-and-profiles.md) — user-facing behavior.
- [Backend Data Model](../reference/data-model-backend.md) — Follow/Block constraints.
