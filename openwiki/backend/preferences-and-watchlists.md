---
type: reference
title: Preferences and Watchlists Backend
description: Rating preferences and watchlist implementation — 1–5 ratings, stats/top-rated caches, visibility matrix, default-list lifecycle, item statuses, toggle/move semantics, permissions, signals, and invalidation.
tags: [backend, ratings, preferences, watchlists, permissions, caching]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T23:48:54.228Z
sources:
  - id: openwiki-source-3262c44c2bc76bbbe07b44f9
    resource: repo://backend/apps/preferences/models.py
  - id: openwiki-source-568dcb2f10e25ca5a5cac8bb
    resource: repo://backend/apps/preferences/services.py
  - id: openwiki-source-1e3cdf6c43c5699a84df217c
    resource: repo://backend/apps/watchlists/managers.py
  - id: openwiki-source-399891f63011e52f4cdb331f
    resource: repo://backend/apps/watchlists/models.py
  - id: openwiki-source-5bc4a85d27cf0e981fa7622a
    resource: repo://backend/apps/watchlists/permissions.py
  - id: openwiki-source-b019f62e56b4089ecd85b571
    resource: repo://backend/apps/watchlists/services.py
  - id: openwiki-source-2913690888c8ed95b898eb12
    resource: repo://backend/apps/watchlists/signals.py
  - id: openwiki-source-981bd3d3981e5c2e304e62a2
    resource: repo://backend/apps/watchlists/views.py
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# Preferences and Watchlists Backend

`apps.preferences` stores a 1.0–5.0 rating per user/media; `apps.watchlists` stores named lists and items with status and
visibility. Both key off `Media.id` (`<tmdb_id>_<media_type>`). The rating scale is independent of the AI service’s 0–10
interaction scale.

## Ratings

`MediaPreference`:

- `user` FK, `media` FK, nullable `rate` with validators 1.0–5.0, timestamps.
- Unique `(user, media)`; index `(media, rate)`.
- `MediaPreferenceService.MIN_RATE=1.0`, `MAX_RATE=5.0`.

Service behavior:

- `_validate_rate` rejects non-numeric/out-of-range values; `None` is allowed by the validator but the public write
  serializers require a value.
- `set_rate` uses `update_or_create`, logs `MEDIA_RATED` with `media_id`, `tmdb_id`, `media_type`, `rating`, then
  invalidates `pref:<version>:media:<id>`, `top`, and `user:<id>` namespaces.
- `remove_rate` deletes and logs `RATE_REMOVED` only if a row existed.
- `bulk_set_rates` writes each rating and invalidates all affected media plus the user.
- `set_rates_from_items` resolves media ids with `Media.objects.in_bulk`; any missing id raises
  `PreferenceMediaNotFound`.
- `get_rate` raises `MediaPreferenceNotFound`; `get_rate_or_none` returns `None`.
- `media_stats` returns `{average, count, distribution}`; `top_rated_media` annotates `Avg(rate)` and a filtered
  `Count`, filters `votes >= min_votes` and `avg_rate IS NOT NULL`, orders `-avg_rate, -votes`.
- `user_preferences_summary` returns `{total_rated, average_given}`.

Cache TTLs:

| Cache | TTL |
|---|---|
| Media stats (`pref:v1:media:<id>`) | 300 s |
| User summary (`pref:v1:user:<id>`) | 300 s |
| Top rated (`pref:v1:top`) | 120 s |
| Namespace generation | 30 days |

All caches use `cached_namespace`; writes bump generations on commit and fail open if Redis is down.

REST:

| Method | Path | Auth | Behavior |
|---|---|---|---|
| POST | `/preferences/media/<media_id>/rate/` | Authenticated | `{rate}` 1–5; create/update |
| DELETE | `/preferences/media/<media_id>/rate/delete/` | Authenticated | Delete; 404 if none |
| GET | `/preferences/media/<media_id>/my-rate/` | Authenticated | 404 if none |
| GET | `/preferences/ratings/me/` | Authenticated | Own ratings |
| POST | `/preferences/ratings/bulk/` | Authenticated | `{items:[{media, rate}]}` |
| GET | `/preferences/ratings/summary/` | Authenticated | Own summary |
| GET | `/preferences/media/<media_id>/stats/` | Public | Stats |
| GET | `/preferences/media/top-rated/` | Public | `min_votes`, `limit` |

`media_rate_stats_view` and `top_rated_media_view` use `permission_classes([])`, so they are effectively public.
`my-rate` returns 404 when absent; the Next proxy converts that optional case to 204.

## Watchlist model

`Watchlist`:

| Field | Type |
|---|---|
| `user` | FK, indexed |
| `name` | Char(100) |
| `description` | Text, nullable |
| `visibility` | `public`, `private`, `followers_only` (default private) |
| `is_default` | Boolean |
| `media` | M2M through `WatchlistItem` |
| timestamps | |

Constraints: `unique_default_watchlist_per_user` on `user` when `is_default`, `unique_watchlist_name_per_user` on
`(user, name)`. Indexes `(user, -updated_at)`, `(visibility, -updated_at)`. Ordering `-is_default, -updated_at`.

`WatchlistItem`: `watchlist`, `media`, `status` (`plan_to_watch`, `watching`, `completed`, `dropped`), `added_at`,
`updated_at`. `unique_together (watchlist, media)`; indexes `(watchlist, status, -added_at)`, `(media, -added_at)`.

## Visibility matrix

`WatchlistQuerySet.visible_to(viewer)`:

```text
guest -> public
authenticated -> own OR public OR (
    followers_only AND viewer follows owner AND no block either direction
)
```

| Viewer | private | public | followers_only |
|---|---|---|---|
| Owner | yes | yes | yes |
| Guest | no | yes | no |
| Auth non-follower | no | yes | no |
| Auth follower | no | yes | yes (no block) |
| Blocked pair | no | public discovery may still show | no |

Inconsistencies in the current routes:

- `GET /watchlist/<id>/` uses `visible_to`, so a public list of a private profile can be read.
- `GET /watchlist/user/<username>/public/` calls `UserService.enforce_profile_content_access`, which rejects a private
  profile or blocked pair even for public lists.
- `GET /watchlist/user/<username>/` and `/search/` use `visible_to` without the profile-content helper.
- Public discovery (`/watchlist/public/`, `/trending/`, `/by-media/`) does not consult blocks.
- Items/stats/search-in-list require authentication and use `get_watchlist_detail`/`visible_to`, so any authenticated
  viewer who can see a public/followers-only list can read its items and stats; writes remain owner-only.

## Default list lifecycle

`watchlists.signals.create_default_watchlist` on user `post_save` (created, non-raw):

1. Calls `get_default_watchlist(user)`.
2. Locks the owner row.
3. Returns the existing `is_default=True` list if any.
4. Otherwise picks “My Watchlist” or “My Watchlist 2/3/…” if names are taken, creates it private/default.
5. Catches IntegrityError for the one-default race and logs a warning.

`get_default_watchlist` is also used on add without a list id. The DB constraint enforces one default per user.

`delete_watchlist` rejects deleting the default (`ValidationError` 400). `set_default_watchlist` unsets the previous
default and sets the chosen list. `toggle_watchlist_item` without a `watchlist_id`:

- If the media is in **any** of the user's lists, `remove_from_watchlist(user, media)` deletes all matching items across
  lists (because no list filter is passed).
- Otherwise it adds to the default list.

## CRUD and permissions

| Method | Path | Permission |
|---|---|---|
| GET | `/watchlist/public/` | Public |
| GET | `/watchlist/trending/` | Public |
| GET | `/watchlist/by-media/<media_id>/` | Public, visible lists |
| GET | `/watchlist/mine/` | Authenticated |
| GET, POST | `/watchlist/user/<username>/` | Read visible; POST only self |
| GET | `/watchlist/user/<username>/public/` | Public + profile access |
| GET | `/watchlist/user/<username>/search/` | Public + visible |
| GET, PATCH, DELETE | `/watchlist/<id>/` | Read visible; write owner (`IsOwnerOrReadOnly`) |
| POST | `/watchlist/<id>/set-default/` | Owner |
| GET | `/watchlist/<id>/items/` | Authenticated, list-visible |
| POST | `/watchlist/<id>/items/add/` | Owner (`IsWatchlistOwner`) |
| DELETE | `/watchlist/<id>/items/<media_id>/` | Owner |
| PATCH | `/watchlist/<id>/items/<media_id>/status/` | Owner |
| POST | `/watchlist/move/<media_id>/` | Both lists owned |
| GET | `/watchlist/<id>/stats/` | Authenticated, list-visible |
| GET | `/watchlist/<id>/search/` | Authenticated, list-visible |
| GET, POST | `/watchlist/toggle/<media_id>/` | Authenticated |

Service methods:

- `create_watchlist` validates visibility, locks owner, creates, logs `WATCHLIST_CREATED`.
- `update_watchlist` validates visibility, only updates name/description/visibility, logs `WATCHLIST_UPDATED`.
- `delete_watchlist` refuses default, logs `WATCHLIST_DELETED`, deletes.
- `add_to_watchlist` locks owner, validates status, gets default when no id, `get_or_create`, logs
  `WATCHLIST_ITEM_ADDED` only when created.
- `remove_from_watchlist` deletes matching items (all lists if no id), logs `WATCHLIST_ITEM_REMOVED` with affected list
  ids.
- `update_item_status` updates the most recent matching item select_for_update; logs old/new status.
- `move_item_to_watchlist` locks owner, gets source/destination owner-scoped, rejects duplicate destination, updates the
  item, logs `WATCHLIST_ITEM_MOVED`.
- `set_default_watchlist` unsets previous and sets chosen.
- `get_watchlist_stats` permission-checks then caches status counts for 60 s.
- `search_user_watchlists` searches name/description; `search_in_watchlist` searches `media__title`.

Status counts (`statistics`) return all four statuses plus `total`. `WatchlistItemsPageSerializer` paginates 20 with
`page_size` up to 100.

## Caching and invalidation

`WatchlistService`:

- `PUBLIC_TTL=300`, `TRENDING_TTL=900`, `STATS_TTL=60`, namespace TTL 30 days.
- Public discovery is cacheable only for limits 20/50/100 and no `exclude_user`; trending only for days 7/30 and those
  limits.
- `cached_namespace` returns ids then reloads public rows by id, so deleted/private rows disappear even on a stale id
  list.
- `invalidate` bumps `watchlist:<id>` scopes and the `discovery` scope on commit.

Signals:

- `Watchlist` save/delete invalidates that list.
- `WatchlistItem` pre_save remembers the previous list on moves.
- Item save/delete invalidates current and previous list and discovery when membership/added_at changes.
- Creating a new user creates the default list.

Stats requests are permission-checked before reading cache. Redis failures fall through to DB.

## Tests

`apps/preferences/tests.py` (~74 methods) covers validation, set/delete/bulk, stats/top/summary, caches/invalidation, and
public/private views. `apps/watchlists/tests.py` (~119 methods) covers visibility, default creation/unique constraint,
CRUD, items/status/move/toggle, pagination, permissions, profile access, cache invalidation, signals, and demo data.

## Related pages

- [Media Catalog Backend](media.md) — `Media.id` and detail flow.
- [Frontend Profile, Social, and Watchlists](../frontend/profile-social-watchlists.md) — UI.
- [API Reference: Social, Posts, Reactions, Preferences, and Watchlists](../reference/api-social-posts-watchlists.md)
- [Media Catalog, Discovery, Ratings, and Watchlists](../workflows/media-catalog-and-watchlists.md)
