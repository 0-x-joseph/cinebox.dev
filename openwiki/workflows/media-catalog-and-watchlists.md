---
type: workflow
title: Media Catalog, Discovery, Ratings, and Watchlists
description: TMDB-backed media details and discovery, the local Media cache, ratings/preferences, watchlist CRUD and visibility, caching/invalidation, and the frontend routes and clients.
tags: [media, tmdb, catalog, ratings, watchlists, discovery]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-124b7ad60d1fd68b7e898653
    resource: repo://backend/apps/ai_gateway/mappers.py
  - id: openwiki-source-ffe42710b8078c1627e04572
    resource: repo://backend/apps/media/models.py
  - id: openwiki-source-b26449c6c408b69192c70881
    resource: repo://backend/apps/media/serializers.py
  - id: openwiki-source-3dbfbd458b98745161cde957
    resource: repo://backend/apps/media/services.py
  - id: openwiki-source-032d15f3e4c6c2d2a4a42a09
    resource: repo://backend/apps/media/views.py
  - id: openwiki-source-3262c44c2bc76bbbe07b44f9
    resource: repo://backend/apps/preferences/models.py
  - id: openwiki-source-568dcb2f10e25ca5a5cac8bb
    resource: repo://backend/apps/preferences/services.py
  - id: openwiki-source-1e3cdf6c43c5699a84df217c
    resource: repo://backend/apps/watchlists/managers.py
  - id: openwiki-source-399891f63011e52f4cdb331f
    resource: repo://backend/apps/watchlists/models.py
  - id: openwiki-source-b019f62e56b4089ecd85b571
    resource: repo://backend/apps/watchlists/services.py
  - id: openwiki-source-2913690888c8ed95b898eb12
    resource: repo://backend/apps/watchlists/signals.py
  - id: openwiki-source-981bd3d3981e5c2e304e62a2
    resource: repo://backend/apps/watchlists/views.py
  - id: openwiki-source-a8fc5a8047a7e0a4a11e830a
    resource: repo://front-end/app/media/%5BmediaType%5D/%5BtmdbId%5D/page.tsx
  - id: openwiki-source-7bb826651d4a9f3d11e2f91b
    resource: repo://front-end/app/watchlists/%5Bid%5D/page.tsx
  - id: openwiki-source-be1ee22a163a132c96716674
    resource: repo://front-end/app/watchlists/page.tsx
  - id: openwiki-source-88cc7bc033b923fcd044c846
    resource: repo://front-end/components/media/community-rating.tsx
  - id: openwiki-source-aad89fd67a033375124801c0
    resource: repo://front-end/components/media/media-details.tsx
  - id: openwiki-source-30179d55e6dd5584941fa435
    resource: repo://front-end/components/watchlist/media-collections.tsx
  - id: openwiki-source-c22df41530a972ef618ed4e0
    resource: repo://front-end/lib/media-api.ts
  - id: openwiki-source-8dad824f4badba8d70fd972d
    resource: repo://front-end/lib/media-ratings-api.ts
  - id: openwiki-source-3fd38b9c6a715df0f3fa6805
    resource: repo://front-end/lib/watchlist-api.ts
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Media Catalog, Discovery, Ratings, and Watchlists

The media domain has two layers. `apps.media` is mostly a TMDB pass-through with Redis caching, plus a write-once local
`Media` row created when a title is first opened. `apps.preferences` and `apps.watchlists` store user state keyed by
`Media.id` (the string `<tmdb_id>_<media_type>`). Frontend routes for discovery, detail, ratings, and lists all go through
the same-origin `/backend` proxy.

## Media data flow

```mermaid
flowchart LR
    UI["Discover / detail page"] --> API["Django media API"]
    API --> Cache["Redis media cache"]
    API --> TMDB["TMDB API"]
    API --> Media[("Media row / write-once")]
    Media --> Ratings["MediaPreference"]
    Media --> Lists["WatchlistItem"]
    Media --> Posts["Post"]
    UI --> Img["/media-image proxy"] --> TMDBImg["image.tmdb.org"]
```

`TMDBClient` (`apps/media/clients.py`) captures `TMDB_BASE_URL` and `TMDB_API_KEY` at import, sends a 10-second request,
adds `language` and optional `page`, and maps HTTP 404 to `MediaNotFoundError` (404), other TMDB errors to
`TMDBAPIError`/`MediaServiceError` (502), and timeouts/connection errors to `TMDBConnectionError` (503).

### Persisted vs pass-through

| Surface | Persisted? | Cache |
|---|---|---|
| Movie/TV detail | Creates a `Media` row on first successful fetch (`get_or_create`) | Enriched extras cached 6 h; `Media` row itself never refreshed |
| Search (multi/movie/TV) | No; TMDB results mapped to items | 10 min per query/page/params/language |
| Discover (movie/TV) | No | 6 h |
| Trending | No | 1 h |
| Genres | No | 24 h |
| Ratings, watchlists, posts | Yes, keyed by `Media.id` | Domain-specific |

Detail requests fetch TMDB with `append_to_response=credits,videos,recommendations,watch/providers`. The mapped extras
include tagline, runtime (episode runtime for TV), directors, creators, top 12 cast, up to 3 official-first YouTube
trailers, regional JustWatch provider buckets (`flatrate`, `rent`, `buy`, `free`, `ads`), up to 8 recommendations,
languages, and studios. If TMDB enrichment fails but a `Media` row exists, the API returns the basic row with
`extras_available: false` instead of failing the page; if no row exists, it returns 404.

`Media` stores `id` (`<tmdb_id>_<media_type>`), `tmdb_id`, `media_type`, `title`, `overview`, absolute TMDB poster/backdrop
URLs, `release_date`, genres (names), `vote_average`, and timestamps. Uniqueness is `(tmdb_id, media_type)`; the
`id` is the API-facing key used by ratings, watchlists, and posts.

### Endpoint behavior

| Endpoint | Notes |
|---|---|
| `GET /media/movies/<tmdb_id>/` | Detail; `?view=true` records a `MOVIE_VIEW` activity after success |
| `GET /media/tv/<tmdb_id>/` | Detail; `?view=true` records `TV_VIEW` |
| `GET /media/search/<query>/` | Multi search; logs a `SEARCH_QUERY` activity |
| `GET /media/search/movies/<query>/`, `/search/tv/<query>/` | Typed search; logs a search activity |
| `GET /media/discover/movies/`, `/discover/tv/` | Passes query params to TMDB discover |
| `GET /media/trending/` | `media_type=all|movie|tv`, `time_window=day|week` |
| `GET /media/genres/` | Movie and TV genre lists |

`ViewTrackingField` records a view only when the `view` parameter is exactly `true`; omitting it or sending any other value
does not create an activity. Search activity properties include the query and passed params, but the AI outbox mapper does
not translate `SEARCH_QUERY` into an AI interaction (see [AI Gateway, Recommendations, and Chat](ai-recommendations-and-chat.md)).

The frontend rewrites absolute TMDB image URLs into `/media-image/<size>/<path>`; the Next route handler allowlists sizes
and extensions and caches for seven days. Detail normalization also rewrites cast, provider logos, backdrops, and
recommendation posters.

## Ratings and preferences

Ratings use a **1.0–5.0** scale, not 0–10. The model validators and `MediaPreferenceService.MIN_RATE`/`MAX_RATE` agree;
`media-ratings-api.ts` also rejects values outside 1–5.

| Method | Path | Auth | Behavior |
|---|---|---|---|
| POST | `/preferences/media/<media_id>/rate/` | Authenticated | Create/update rating; body `{rate}` |
| DELETE | `/preferences/media/<media_id>/rate/delete/` | Authenticated | Delete; 404 if none |
| GET | `/preferences/media/<media_id>/my-rate/` | Authenticated | Own rating; 404 if none |
| GET | `/preferences/ratings/me/` | Authenticated | All own ratings |
| POST | `/preferences/ratings/bulk/` | Authenticated | `{items:[{media, rate}]}` bulk upsert |
| GET | `/preferences/ratings/summary/` | Authenticated | Total rated and average given |
| GET | `/preferences/media/<media_id>/stats/` | Public | Average, count, distribution |
| GET | `/preferences/media/top-rated/` | Public | `min_votes`, `limit`; returns title/avg/votes |

Writes use `update_or_create`, invalidate the namespaced media/top/user caches on commit, and log a `MEDIA_RATED` activity
with the 1–5 rating. The AI outbox mapper doubles that value to 0–10. Stats are cached 5 minutes, user summary 5 minutes,
and top-rated 2 minutes; the cache helpers fail open if Redis is unavailable.

Frontend: `components/media/personal-rating.tsx` and `lib/media-ratings-api.ts`; `/media/[mediaType]/[tmdbId]` also renders
community stats and discussion.

## Watchlists

### Visibility matrix

| Viewer | `private` | `public` | `followers_only` |
|---|---|---|---|
| Owner | Visible | Visible | Visible |
| Guest | No | Yes | No |
| Authenticated non-follower | No | Yes | No |
| Authenticated follower | No | Yes | Yes, unless either side blocks |
| Blocked pair | No | Public discovery may still show it | No |

`WatchlistQuerySet.visible_to` implements the authenticated/guest rules: public lists, the viewer's own lists, and
followers-only lists where `Follow(follower=viewer, following=owner)` exists with no block in either direction.

There is a deliberate/known inconsistency at the profile boundary:

- `GET /watchlist/<id>/` uses `visible_to`, so a public list of a private profile is readable.
- `GET /watchlist/user/<username>/public/` additionally calls `UserService.enforce_profile_content_access`, which rejects
  a private profile or a blocked pair even for its public list.
- `GET /watchlist/user/<username>/` and `/search/` use `visible_to` without the profile-content helper.
- Public discovery (`/watchlist/public/`, `/watchlist/trending/`, `/by-media/`) does not consult blocks.

### Default list

`watchlists.signals.create_default_watchlist` runs on user creation and calls `get_default_watchlist`:

- If a default exists, return it (row lock).
- Otherwise create “My Watchlist”, or “My Watchlist 2”, etc. if the name is taken, with `is_default=True`,
  `visibility=private`.
- The DB enforces one default per user (`unique_default_watchlist_per_user`).

The default list cannot be deleted (`delete_watchlist` raises 400). `POST /watchlist/<id>/set-default/` unsets the previous
default and sets the new one. `POST /watchlist/toggle/<media_id>/` without a `watchlist_id` adds to the default list, but
if the media exists in **any** of the user's lists, it removes it from all of them (the service searches across the user's
items when no list is specified).

### CRUD and item endpoints

| Method | Path | Behavior |
|---|---|---|
| GET | `/watchlist/public/` | Public discovery, `limit` default 50 |
| GET | `/watchlist/trending/` | Public lists with recent additions, `days` default 7, `limit` 20 |
| GET | `/watchlist/by-media/<media_id>/` | Visible lists containing a title |
| GET | `/watchlist/mine/` | Own lists, paginated 20 |
| GET, POST | `/watchlist/user/<username>/` | Visible lists; POST only for self |
| GET | `/watchlist/user/<username>/public/` | Public lists with private-profile/block enforcement |
| GET | `/watchlist/user/<username>/search/?q=` | Search a user's visible lists |
| GET, PATCH, DELETE | `/watchlist/<id>/` | Read visible; write owner-only; default cannot be deleted |
| POST | `/watchlist/<id>/set-default/` | Owner only |
| GET | `/watchlist/<id>/items/` | Authenticated and list-visible; optional `status` |
| POST | `/watchlist/<id>/items/add/` | Owner only; `{media_id, status}` |
| DELETE | `/watchlist/<id>/items/<media_id>/` | Owner only |
| PATCH | `/watchlist/<id>/items/<media_id>/status/` | Owner only; `{status}` |
| POST | `/watchlist/move/<media_id>/` | `{from_watchlist_id, to_watchlist_id}`, both owned |
| GET | `/watchlist/<id>/stats/` | Authenticated and list-visible; status counts |
| GET | `/watchlist/<id>/search/?q=` | Authenticated and list-visible; title search |
| GET, POST | `/watchlist/toggle/<media_id>/` | GET saved state; POST toggle (default list if no id) |

Statuses: `plan_to_watch`, `watching`, `completed`, `dropped`. Item uniqueness is `(watchlist, media)`; adding a duplicate
to the same list returns 400 “Media already exists”. `Watchlist.name` is unique per user, and `WatchlistItem` changes
invalidate the affected list/discovery caches. Item and stats reads use `get_watchlist_detail`/`visible_to`, so an
authenticated viewer who can see a public or followers-only list can read its items and stats; writes remain owner-only.

### Caching and invalidation

`WatchlistService` uses namespaced cache keys:

- `discovery` namespace: public lists 5 min, trending 15 min.
- `watchlist:<id>`: status statistics 60 seconds.
- Mutations (`create/update/delete`, item add/remove/status/move/toggle) call `invalidate_namespaces` on commit through
  model signals or explicitly; `WatchlistItem` signals also invalidate the previous list when an item moves.
- Stats requests are permission-checked before reading the cached value.
- Cache is an optimization: failures fall through to the database.

### Frontend

| Route | Component | Backend surface |
|---|---|---|
| `/watchlists` | `WatchlistLibrary` | `mine`, create/edit/delete, toggle |
| `/watchlists/[id]` | `WatchlistDetail` | detail, items, stats, search, status, move |
| `/users/[username]/watchlists` | `WatchlistLibrary` | `user/<username>`, public lists |
| `/media/[mediaType]/[tmdbId]` | `MediaDetails` | detail, ratings, watchlist saved state, reactions, posts |
| `/discover` | `DiscoverExperience` | search, discover, genres, trending |
| `/home` | `HomeExperience` | trending/discovery rails (`home-discovery.ts`) |
| `/foryou` | `ForYouExperience` | AI recommendations (separate feature) |

Clients: `lib/media-api.ts` (details/search/discover/trending/genres plus image normalization), `lib/media-ratings-api.ts`
(1–5 ratings), `lib/watchlist-api.ts` (lists/items/toggle/move/stats; `byMedia(mediaId, page, pageSize=5)`), `lib/library-api.ts`
(saved/reaction library), `lib/community-api.ts` (ratings stats/top-rated/blocks). `lib/watchlist-events.ts` emits refresh
events after mutations. `MediaDetails` composes the extracted `CommunityRating` component (`community-rating.tsx`) and uses
the shared `AppLink` wrapper for card/navigation links. `MediaCollections` requests five by-media watchlist entries per
page.

## Failure behavior

| Failure | Result |
|---|---|
| TMDB 404 on a title | `404` with a media-not-found error |
| TMDB timeout/connection error | `503`; detail may fall back to a stored `Media` row with `extras_available:false` |
| TMDB 5xx/other API error | `502` |
| Rating outside 1–5 | `400` |
| Duplicate list name / duplicate item | `400` with a specific message |
| Non-owner write | `403` |
| Private/followers-only list access | `403` after `visible_to`/profile checks |
| Redis down | Reads go to the database or TMDB; writes still succeed |

## Related pages

- [Social Feed and Discussions](social-feed-and-discussions.md) — posts and votes attached to `Media`.
- [AI Gateway, Recommendations, and Chat](ai-recommendations-and-chat.md) — recommendations that use this catalog and
  ratings.
- [Data Model Reference](../reference/data-model.md) — `Media`, `MediaPreference`, `Watchlist`, `WatchlistItem`.
- [API Endpoint Reference](../reference/api-endpoints.md) — complete route tables.
