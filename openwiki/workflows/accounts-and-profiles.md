---
type: workflow
title: Accounts, Profiles, and Social Graph
description: Profile editing, avatar storage, public/private profile rules, follow and block behavior, counters, caches, activity/notification side effects, and the exact permission boundaries.
tags: [users, profiles, follow, block, privacy, avatars, social-graph]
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
  - id: openwiki-source-d7c72bf8f7866d1d679fc1aa
    resource: repo://backend/apps/posts/services.py
  - id: openwiki-source-a4a679973007069a1833dab6
    resource: repo://backend/apps/social/models.py
  - id: openwiki-source-5498a926dc690ff9f4a18947
    resource: repo://backend/apps/social/serializers.py
  - id: openwiki-source-d83054e232be3f4e5b7509c1
    resource: repo://backend/apps/social/services/block.py
  - id: openwiki-source-2330b301c126be1c3a06dc6d
    resource: repo://backend/apps/social/services/follow.py
  - id: openwiki-source-ec47b00772255dc91669ddca
    resource: repo://backend/apps/social/signals.py
  - id: openwiki-source-0be007e1c341e974c72f82c2
    resource: repo://backend/apps/social/views/follow.py
  - id: openwiki-source-b806128bb2abc96e7a5e4eb5
    resource: repo://backend/apps/users/avatar.py
  - id: openwiki-source-abcb16541cb8f8456de51c4f
    resource: repo://backend/apps/users/serializers.py
  - id: openwiki-source-5bab3468019e57e34e219c61
    resource: repo://backend/apps/users/services.py
  - id: openwiki-source-9f2398e97b75dfa70a9ca0e6
    resource: repo://backend/apps/users/views.py
  - id: openwiki-source-b019f62e56b4089ecd85b571
    resource: repo://backend/apps/watchlists/services.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-658113264dbe5a5bb1fb3506
    resource: repo://front-end/components/profile/account-security.tsx
  - id: openwiki-source-542650b06e4323fd7a71166c
    resource: repo://front-end/components/profile/profile-editor.tsx
  - id: openwiki-source-01b39eb36ab171690a0a08f8
    resource: repo://front-end/lib/form-validation.ts
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Accounts, Profiles, and Social Graph

Profiles are served by `apps.users`; the follow and block graph lives in `apps.social`. The two apps interact through
`UserService` (profile visibility/content access), `FollowService`, `BlockService`, and signal-driven counters and
notifications. Most profile reads are public, but private-profile content and block relationships are enforced in the
service layer rather than by a single permission class.

## Profile fields

`User` extends `AbstractUser` with a UUID primary key. The API exposes different projections.

| Field | `GET /users/me/` | `PATCH /users/me/` | `GET /users/<username>/` | Notes |
|---|---|---|---|---|
| `id` | read-only | — | read-only | UUID |
| `username` | read-only | editable | read-only | Unique; cache keys and lists use it |
| `display_name` | read-only | editable | read-only | Max 50 |
| `first_name`, `last_name` | read-only | editable | absent | Max 150 each; empty string clears |
| `email` | read-only | — | absent | Unique email; verification via allauth |
| `avatar` | read-only | separate endpoint | read-only | Storage-resolved or legacy OAuth URL |
| `bio` | read-only | editable | read-only | Text |
| `is_private` | read-only | editable | absent | Controls guest visibility and profile content |
| `is_verified` | read-only | — | absent | Computed from allauth `EmailAddress` |
| `has_password` | read-only | — | absent | From `has_usable_password`; false for OAuth/passkey-only accounts |
| `language`, `timezone` | read-only | editable | `timezone` only | Public profile exposes timezone |
| `followers_count`, `following_count` | read-only | — | read-only | Denormalized counters |
| `last_active` | read-only | — | absent | Auto-updated |
| `created_at`, `updated_at` | read-only | — | `created_at` only | |
| `date_of_birth` | absent | — | absent | Model field, not serialized |
| `is_staff`, `is_superuser`, `password` | absent | — | absent | Never exposed by these serializers |

`PATCH /users/me/` validates `UserUpdateSerializer` (`username`, `display_name`, `first_name`, `last_name`, `bio`,
`is_private`, `language`, `timezone`), locks the row with `select_for_update`, updates only the supplied fields, and
returns `{"message": "User updated successfully"}` — not the full profile. A username change invalidates the old and new
public profile caches and the follower/following list caches. A duplicate username becomes a field validation error.
An empty first or last name is accepted and clears the stored value.

The frontend profile editor exposes all eight editable fields, validates first/last names at 150 characters, and supports
removing the uploaded avatar (`DELETE /users/me/avatar/`). `has_password` drives whether `AccountSecurity` renders the
change-password form; OAuth/passkey-only accounts see no password form.

The public serializer is cached for 300 seconds under `users:public:<version>:v3:<username>`; `GET /users/<username>/` is
`@never_cache` at the HTTP layer, but the service cache still serves the payload.

## Private profiles

The exact rule is implemented in two different places, and they do not mean the same thing:

1. **Profile header** — `UserService.get_profile(username, viewer)`:
   - If `owner.is_private` and the viewer is not authenticated, raise `NotAuthenticated` (401).
   - If `owner.is_private` and the viewer is **any authenticated user**, return the public profile.
   - Guests can read public profiles.
2. **Profile-scoped content** — `UserService.enforce_profile_content_access(owner, viewer)`:
   - Owner always passes.
   - If `owner.is_private`, every non-owner is denied (`403`).
   - If either direction of a `Block` exists, the viewer is denied (`403`).

Callers of the second rule include `WatchlistService.get_user_public_watchlists` and
`PostService.list_movies_by_author`. In other words, a private profile's header is visible to signed-in users, but its
watchlists and movie posts are visible only to the owner. This is stricter than the header behavior and is what the
implementation actually enforces.

Two related gaps follow from the code:

- `GET /social/followers/<username>/` and `/followings/<username>/` require authentication but do **not** call the
  privacy or block helper, so their lists are readable for a private profile or across a block.
- `POST /social/toggle-follow/<user_id>/` checks blocks but not `is_private`, so a user can follow a private account.

## Avatar upload and storage

`POST /users/me/avatar/` accepts multipart form data in the `file` field. `DELETE` removes the uploaded avatar.

`AvatarService` / `apps/users/avatar.py`:

- Rejects files over 5 MB, images over 4096×4096 pixels, and formats other than JPEG/PNG/WebP.
- Runs Pillow decode, rejects decompression bombs and unreadable data, converts transparency to white for JPEG, and
  re-encodes at quality 85. The stored object is **not** the uploaded bytes, so EXIF/GPS metadata is discarded.
- Stores under `avatars/<first-16-hex-of-user-uuid>/<uuid>.<ext>` using the public `avatars` storage alias
  (`STORAGES["default"]`).
- Updates `avatar_key` under a row lock, invalidates profile caches, and deletes the previous object after commit.
- `DELETE` clears `avatar_key`; `AvatarField` then falls back to the legacy `User.avatar` URL (for example an OAuth
  picture). The old storage object is deleted after commit.

`AvatarField.to_representation` calls `get_avatars_storage().url(avatar_key)`. The S3 storage alias is configured with
`location="avatars"`, `AWS_S3_CUSTOM_DOMAIN` from `SEAWEEDFS_ASSET_HOST` (default `localhost`), `AWS_S3_URL_PROTOCOL="https:"`,
and `AWS_QUERYSTRING_AUTH=False`, so the returned URL is the public asset host path. Nginx proxies `/avatars/` to
`/cinebox-media/avatars/` on SeaweedFS. Django itself has no media-serving route.

## Follow graph

Data model: `Follow(follower, following, created_at)` with `unique_together (follower, following)`, ordering
`-created_at`, and a self-follow check in `clean()`. `save()` always calls `full_clean()`.

Endpoints (all require authentication):

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/v1/social/toggle-follow/<user_id>/` | Follow if absent, unfollow if present; returns `{"status": "followed"|"unfollowed"}` |
| GET | `/api/v1/social/followers/<username>/` | Paginated followers (20/page) |
| GET | `/api/v1/social/followings/<username>/` | Paginated following |
| GET | `/api/v1/social/followers/<username>/count/` | Denormalized follower count |
| GET | `/api/v1/social/following/<username>/count/` | Denormalized following count |

Behavior:

- `FollowService.toggle_follow` locks the user pair with `lock_user_pair`, checks for a block in either direction, then
  creates/deletes the follow. A block raises `PermissionDenied` (`403`).
- `post_save` / `post_delete` receivers in `social/signals.py` update `User.following_count` and `User.followers_count`
  with `F()` expressions, guarding against decrementing below zero.
- Follow/unfollow logs an `Activity`: `FOLLOWED_USER` or `UNFOLLOWED_USER` with `target_user_id`.
- A newly created follow triggers `NotificationService.notify_follow`: recipient = followed user, actor = follower,
  type `follow`, target = the follower's user object. Self-follows and blocked pairs are suppressed by `notify()`.
- Follower/following lists are cached for 300 seconds per username. Follow changes, block changes, and username changes
  invalidate the affected list caches on commit.

The follower/following list endpoints are readable by any authenticated caller; see the privacy caveat above.

## Block graph

Data model: `Block(blocker, blocked, reason, created_at)` with `unique_block`, `no_self_block`, indexes on each side.
The `reason` is a private note for the blocker.

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/v1/social/blocks/` | Body `{user_id, reason?}`; `201`; `409` if already blocked; `400` for self-block |
| DELETE | `/api/v1/social/blocks/<uuid:user_id>/` | `204`; `404` if not blocked |
| GET | `/api/v1/social/blocks/<uuid:user_id>/status/` | `{is_blocked, has_blocked, is_blocked_by}` |
| GET | `/api/v1/social/blocks/list/` | Users I blocked, paginated by `page`/`page_size`; includes my private `reason` |
| GET | `/api/v1/social/blocks/blockers/` | Users who blocked me; **excludes** their private reason |

`BlockService.block` is transactional and locks the pair. It:

1. Rejects self-block.
2. Creates the `Block` or raises `AlreadyBlockedError`.
3. Deletes all `Follow` rows in both directions.
4. Invalidates follow caches and per-user/per-pair block caches.

Effects elsewhere:

- **Follow:** any follow attempt between blocked users is denied (`403`).
- **Profile content:** `enforce_profile_content_access` denies profile-scoped watchlists and movie posts in both
  directions.
- **Notifications:** `NotificationService.notify` returns `None` for a blocked pair; `NotificationService.inbox` excludes
  notifications whose actor is blocked by or has blocked the user.
- **Chat:** direct conversation creation and messaging call `ConversationAccessService.require_unblocked`; the
  chat consumer also rejects blocked sends.
- **Discovery:** public watchlist discovery (`/watchlist/public/`, `/watchlist/trending/`) does not consult blocks, so a
  public list may still surface there.

Block/unblock itself does not write an `Activity` row in `BlockService`; only follow/unfollow does.

## Related pages

- [Authentication and Account Lifecycle](authentication.md) — registration and login that create the account.
- [Social Feed and Discussions](social-feed-and-discussions.md) — post visibility and author checks.
- [Chat and Presence](chat-and-presence.md) — participant and block enforcement in messaging.
- [Data Model Reference](../reference/data-model.md) — `User`, `Follow`, and `Block` constraints.
