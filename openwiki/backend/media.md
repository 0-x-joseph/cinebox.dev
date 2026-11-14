---
type: reference
title: Media Catalog Backend
description: Django media app — TMDB client/mappers, write-once Media cache, detail enrichment and fallback, search/discover/trending/genres, Redis TTLs, activity tracking, and error mapping.
tags: [backend, media, tmdb, catalog, caching, discovery]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-a8e8e8baf1bc1365f353ef93
    resource: repo://backend/apps/media/clients.py
  - id: openwiki-source-926b7abd1d06a367cc432843
    resource: repo://backend/apps/media/exceptions.py
  - id: openwiki-source-6d6f4316f52f309fcf9bd18c
    resource: repo://backend/apps/media/mappers.py
  - id: openwiki-source-ffe42710b8078c1627e04572
    resource: repo://backend/apps/media/models.py
  - id: openwiki-source-b26449c6c408b69192c70881
    resource: repo://backend/apps/media/serializers.py
  - id: openwiki-source-3dbfbd458b98745161cde957
    resource: repo://backend/apps/media/services.py
  - id: openwiki-source-3c21b828073d6205da422353
    resource: repo://backend/apps/media/tests.py
  - id: openwiki-source-032d15f3e4c6c2d2a4a42a09
    resource: repo://backend/apps/media/views.py
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# Media Catalog Backend

`apps.media` is mostly a TMDB pass-through with Redis caching. A successful detail request also writes a local `Media` row;
search, discover, trending, and genres do not persist titles. User state elsewhere (ratings, watchlists, posts) keys off
`Media.id`, the composed string `<tmdb_id>_<media_type>`.

## TMDB client

`apps/media/clients.py`:

- Captures `TMDB_BASE_URL` and `TMDB_API_KEY` at **module import**.
- Defaults: `language="en-US"`, `include_adult=False`, `page=0`.
- Sends `api_key`, `language`, optional `page`, plus endpoint params; `include_adult` is stored but not added to requests.
- Uses `requests.get(..., timeout=10)` with `Accept: application/json`.
- Error mapping:
  - `Timeout` → `TMDBConnectionError("Request to TMDB timed out")`
  - `ConnectionError` → `TMDBConnectionError("Unable to connect to TMDB API")`
  - HTTP error → `TMDBAPIError(message, status_code=res.status_code)` (`status_message` used when present)
  - any other exception → `TMDBConnectionError("Unexpected error communicating with TMDB API")`

Because settings are captured at import, `override_settings` cannot retarget an already-imported client; tests patch the
client/module instead.

## Mappers

`map_movie` / `map_tv` produce:

| Field | Movie | TV |
|---|---|---|
| `tmdb_id` | `id` | `id` |
| `title` | `title` or `"Unknown"` | `name` or `"Unknown"` |
| `overview` | `overview` or `""` | same |
| `poster_path`/`backdrop_path` | absolute `https://image.tmdb.org/t/p/original/<path>` | same |
| `release_date` | `release_date` | `first_air_date` |
| `vote_average` | `vote_average` | same |
| `genres` | list of genre **names** | same |

`map_search_item(item, media_type)` returns only `tmdb_id`, `media_type`, `title`, `poster_path` (also absolute). Multi
search uses `item["media_type"]`; unknown types are dropped (`None`).

`map_detail_extras(data, media_type)`:

| Field | Rule |
|---|---|
| `tagline` | string or `""` |
| `runtime` | movie `runtime`; TV first `episode_run_time` or null |
| `directors` | deduplicated crew with `job == "Director"` |
| `creators` | TV `created_by` names |
| `cast` | first 12 cast entries with id/name/character/profile URL |
| `trailers` | YouTube `type == "Trailer"` with key matching `[A-Za-z0-9_-]{6,64}`; official first, max 3 |
| `watch_providers` | country codes matching `[A-Z]{2}`, buckets flatrate/rent/buy/free/ads, provider id/name/logo |
| `recommendations` | first 8 mapped search items |
| `languages` | spoken-language English names |
| `studios` | production company names |

The detail response appends these to the `Media` fields and includes `extras_available`.

## Media persistence

`Media`:

- `id` Char(32) primary key, auto-filled `f"{tmdb_id}_{media_type}"` on save if empty.
- `tmdb_id` integer, `media_type` movie/tv, `title`, nullable `overview`, absolute poster/backdrop URLs, nullable
  `release_date`, genres JSON list, nullable `vote_average`, timestamps.
- `unique_tmdb_media_type` on `(tmdb_id, media_type)`, plus an index on the same pair.

`MediaService._get_or_create` is write-once:

1. Return the existing `(tmdb_id, media_type)` row if present.
2. Otherwise fetch TMDB details (unless data was supplied) and map.
3. Validate `MediaSerializer(data=mapped, validators=[])`; invalid → `MediaValidationError` (400).
4. `Media.objects.get_or_create(tmdb_id, media_type, defaults=validated_fields)`.

There is no refresh/update endpoint. Existing rows are never overwritten by this path, so a changed TMDB title/poster is
not picked up unless the row is deleted.

## Detail flow

`get_media_detail(tmdb_id, media_type, client)`:

1. Cache key `media:detail:<CACHE_VERSION>:<type>:<id>:<language>`.
2. On miss, fetch `/{type}/{id}?append_to_response=credits,videos,recommendations,watch/providers`.
3. Map extras and cache them for `DETAIL_TTL = 21600` (6 h).
4. `get_or_create_movie`/`get_or_create_tv` (write-once row).
5. Return `{**MediaSerializer(media).data, **extras}`.

Failure behavior:

- `requests.RequestException` or `TMDBAPIError` during extras fetch → `_detail_without_extras`:
  - If the `Media` row exists, return its basic fields with `extras_available: false` (HTTP 200).
  - If it does not exist, raise `MediaNotFoundError` (404).
- `TMDBConnectionError` (timeout/connection) is not caught by the detail `except`; it propagates to the view and becomes
  `MediaServiceError`/503.
- TMDB 404 for an unknown title becomes `MediaNotFoundError` → 404.

## Search, discover, trending, genres

| Endpoint | TMDB source | TTL |
|---|---|---|
| `/media/search/<query>/` | `search/multi` | 600 s |
| `/media/search/movies/<query>/` | `search/movie` | 600 s |
| `/media/search/tv/<query>/` | `search/tv` | 600 s |
| `/media/discover/movies/` | `discover/movie` | 21600 s |
| `/media/discover/tv/` | `discover/tv` | 21600 s |
| `/media/trending/` | `trending/<type>/<window>` | 3600 s |
| `/media/genres/` | `genre/movie/list` + `genre/tv/list` | 86400 s |

Search cache key: `media:search:<version>:<kind>:<lowercased query>:<page>:<params hash>:<language>`.
Discover key: `media:discover:<version>:<kind>:<params hash>:<language>`.
Trending key includes type/window/language. Genres key includes language.

`_page_result` returns:

```json
{
  "next": 2,
  "previous": null,
  "count": 500,
  "results": [{"tmdb_id": 550, "media_type": "movie", "title": "Fight Club", "poster_path": "https://…"}]
}
```

`next`/`previous` are **TMDB page numbers**, and `count` is **total pages**, not total results. Trending returns
`{"results":[...]}` only. Genres returns `{"movies":[...], "tv":[...]}`.

`_request` catches `TMDBAPIError` and `TMDBConnectionError` and wraps them in `MediaServiceError` (default 503), so
list/search failures are generally 503 rather than the client’s 502. `MediaValidationError` (bad TMDB shape) is 400.

All media endpoints are `AllowAny`.

## Activity tracking

- `get_movie` / `get_tvshow`: only when `?view=true` **exactly**; logs `MOVIE_VIEW`/`TV_VIEW` with
  `MediaSerializer(data).data` after a successful detail response.
- Search endpoints log `SEARCH_QUERY` with `type`, `query`, and the request query params.
- Discover/trending/genres do not log activity.
- The AI outbox maps movie/TV view to `view`; search is not mapped to an AI interaction.

`ViewTrackingField` returns `data == "true"`, so `view=True`, `view=1`, or an omitted parameter do not enable tracking.

## View error mapping

| Failure | Status |
|---|---|
| TMDB 404 on detail | 404 `MediaNotFoundError` |
| TMDB 404/5xx/connection in search/discover/trending/genres | 503 `MediaServiceError` (client’s 502 is wrapped) |
| TMDB connection error on detail | 503 |
| Invalid TMDB payload / serializer failure | 400 |
| Detail enrichment error with stored `Media` | 200 with `extras_available: false` |
| Detail enrichment error without stored `Media` | 404 |

The exception module defines 502 for `TMDBAPIError`, but the service’s `_request` wrapper converts list/search failures to
the 503 `MediaServiceError`; this is the effective behavior.

## Frontend consumption

`lib/media-api.ts` normalizes absolute TMDB URLs through `/media-image/<size>/<path>`, builds media pages, and handles
the `next`/`previous` page numbers and `count == total_pages` shape. Detail normalization rewrites cast, provider logos,
backdrops, and recommendation posters. See [Frontend Home, Discover, and Media Pages](../frontend/home-discover-media.md).

## Tests

`apps/media/tests.py` is the main suite (~79 test methods) covering client errors, mappers, detail fallback, cache keys,
search/discover pagination, trending/genres, activity logging, serializers, and schema. Existing tests patch the TMDB
client rather than `override_settings` because settings are captured at import.

## Related pages

- [Preferences and Watchlists Backend](preferences-and-watchlists.md) — user state keyed by `Media.id`.
- [Frontend Home, Discover, and Media Pages](../frontend/home-discover-media.md) — UI/data normalization.
- [API Reference: Auth, Users, and Media](../reference/api-auth-users-media.md) — endpoint fields/errors.
- [Media Catalog, Discovery, Ratings, and Watchlists](../workflows/media-catalog-and-watchlists.md) — user-facing flow.
