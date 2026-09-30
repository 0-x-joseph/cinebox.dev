---
type: app-service
title: media - TMDB Catalog and Discovery
description: The TMDBClient, the map-then-serialize pipeline, cache-on-first-fetch detail endpoints, the search, discover, trending and genres passthrough endpoints, and the TMDB-shaped pagination payloads they return.
tags: [media, tmdb, catalog, search, caching, external-api]
---

# `media` — TMDB Catalog and Discovery

`media` is the only app that talks to a third party. It wraps the TMDB v3 REST API, maps TMDB payloads into the local
`Media` model, caches detailed titles on first fetch, and passes search/discover/trending/genres queries through without
persisting them. Files: `backend/media/clients.py`,
`backend/media/mappers.py`, `backend/media/services.py`,
`backend/media/views.py`, `backend/media/serializers.py`,
`backend/media/urls.py`, `backend/media/tests.py`.

Every route in this app is `AllowAny` (there is no `@permission_classes`, and no `DEFAULT_PERMISSION_CLASSES` is
configured), so the entire catalog surface is public and every request writes an [activity](../apps/activity.md) row —
including anonymous ones.

## Endpoints

All paths are prefixed with `/api/v1/media/`.

| Method | Path | View | Service | Persists? |
|---|---|---|---|---|
| GET | `movies/<int:tmdb_id>/` | `get_movie` | `get_or_create_movie` | Yes (cache) |
| GET | `tv/<int:tmdb_id>/` | `get_tvshow` | `get_or_create_tv` | Yes (cache) |
| GET | `search/<str:query>/` | `search` | `search_multi` | No |
| GET | `search/movies/<str:query>/` | `search_movie` | `search_movies` | No |
| GET | `search/tv/<str:query>/` | `search_tv` | `search_tv` | No |
| GET | `discover/movies/` | `discover_movies` | `discover_movies` | No |
| GET | `discover/tv/` | `discover_tv` | `discover_tv` | No |
| GET | `trending/` | `trending` | `trending` | No |
| GET | `genres/` | `genres` | `get_genres` | No |

There is no `POST`, `PUT`, or `PATCH` route: the local catalog can only be populated as a side effect of fetching a
detail endpoint.

## `TMDBClient`

`backend/media/clients.py` is 31 lines and holds the whole HTTP boundary:

```python
BASE_URL = settings.TMDB_BASE_URL
API_KEY = settings.TMDB_API_KEY

class TMDBClient:
    def __init__(self, language="en-US", include_adult=False, page=0): ...
    def _get(self, endpoint, params=None): ...
```

Three properties define how it behaves:

1. **`BASE_URL` and `API_KEY` are module-level constants bound at import time.** `override_settings` cannot retarget the
   client, and tests that need a different host must patch `requests.get` (or the whole `TMDBClient`) instead. See
   [Testing Reference](../reference/testing.md).
2. **The API key travels as a query parameter**, not a bearer header (`params={"api_key": API_KEY, ...}`). It therefore
   appears in `requests` logs and in any upstream error message that echoes the URL.
3. **`page` is only sent when greater than zero** (`if self.page > 0`). The default instance therefore relies entirely on
   the caller-supplied params for paging, and `include_adult` is stored but **never used** in the request.

`_get` builds a default parameter dict (`api_key`, `language`, optionally `page`), merges caller params **on top**, calls
`requests.get` with `{"accept": "application/json"}`, and `raise_for_status()`s before returning `res.json()`. Because
caller params win, a client-supplied `?query=`, `?page=`, `?language=`, or even `?api_key=` overrides the server's value
for that request — the service layer passes `request.GET.dict()` straight through (see below).

## The map → validate → save pipeline

Detail endpoints follow one shape, implemented in
`backend/media/services.py`:

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant V as media.views.get_movie
    participant S as media.services
    participant DB as Media table
    participant T as TMDBClient
    participant M as media.mappers

    C->>V: GET /api/v1/media/movies/550/
    V->>T: TMDBClient()
    V->>S: get_or_create_movie(550, client)
    S->>DB: filter tmdb_id=550, media_type=movie
    alt cached
        DB-->>S: Media row
    else not cached
        S->>T: _get("movie/550")
        T-->>S: raw TMDB JSON
        S->>M: map_movie(data)
        M-->>S: flat dict with absolute image URLs
        S->>S: MediaSerializer(data).is_valid(raise_exception=True)
        S->>DB: serializer.save()
    end
    S-->>V: Media instance
    V->>V: MediaSerializer(movie).data
    V->>V: log_with_req MOVIE_VIEW with serializer data
    V-->>C: 200 with the serialized Media
```

The cache-miss path for a movie; the TV path is identical with `map_tv` and `_get("tv/<id>")`.

`get_or_create_movie`/`get_or_create_tv` are the only writers of `Media`. Their invariants:

- **First lookup is unscoped by user.** Any authenticated or anonymous request can cause a row to be inserted.
- **Caching is permanent.** Returning an existing row happens before any TMDB call, so metadata never refreshes.
- **Mapping is strict, and the strictness is where detail requests break.** `map_movie` requires `data["id"]` and
  `data["title"]` (direct indexing) but uses `.get()` for `overview`, `poster_path`, `backdrop_path`, `release_date`, and
  `vote_average`. Because the model declares those as non-nullable, `MediaSerializer` (a `ModelSerializer` over
  `fields = "__all__"`) rejects the common TMDB shapes that `.get()` happily produces. Verified against the real
  serializer:

  | TMDB payload shape | Serializer error | Result |
  |---|---|---|
  | `poster_path: null` (released title with no artwork) | `poster_path: This field may not be null.` | 500 |
  | `overview: ""` (very common for unreleased titles) | `overview: This field may not be blank.` | 500 |
  | `release_date: ""` | `release_date: Date has wrong format. Use one of these formats instead: YYYY-MM-DD.` | 500 |

  `is_valid(raise_exception=True)` turns each into a `ValidationError` that the view's broad `except` converts to a `500`
  carrying the DRF error dict. `MediaMapperTests.test_map_movie_missing_optional_fields` proves the mapper returns `None`;
  no test exercises the resulting validation failure end to end.
- **Duplicate inserts surface as serializer errors, not `IntegrityError`.** DRF 3.17 maps the model's
  `UniqueConstraint(fields=["tmdb_id", "media_type"])` onto a `UniqueTogetherValidator`, so the validation step reports
  "The fields tmdb_id, media_type must make a unique set." before the database sees the row.
- **No race protection.** Two concurrent first requests for the same title both miss the cache and both attempt to insert;
  the loser fails validation (or the constraint) and the view converts that into a `500`. There is no `get_or_create` or
  retry.
- **`_get` is private but is the de-facto public API.** Both the service layer and tests call `client._get(...)` directly;
  there is no higher-level typed method.

## Mapping rules

`backend/media/mappers.py` is the single translation layer, and its rules are the
contract any new field must follow:

| Rule | Detail |
|---|---|
| Image URLs | `_image_url(path)` prefixes `https://image.tmdb.org/t/p/original`; a falsy path maps to `None`. |
| Title | `title` for movies, `name` for TV — both normalized onto the model's `title`. |
| Release date | `release_date` for movies, `first_air_date` for TV. |
| Genres | TMDB genre objects are flattened to a list of **names** (`[g["name"] for g in data.get("genres") or []]`), so a missing `genres` key yields `[]` rather than `None`. Genres are stored as an untyped `JSONField` list, not as ids, so they cannot be joined or filtered reliably. |
| Search items | `map_search_item(item, media_type=None)` returns a 4-field summary. It infers `media_type` from the payload when not given, and **returns `None` for anything that is not `movie` or `tv`** — which is how `search/multi` results get filtered. |
| Movie vs TV in search | The `title` key is used for movies and `name` for TV, so a TV search item's `title` is `None` and vice versa (visible in the test fixtures `movie_search_item`/`tv_search_item`). |

## Search, discover, trending and genres

These endpoints do **not** touch the database. Each builds a params dict of `{"query": query}` (for search) merged with
`request.GET.dict()`, then calls the corresponding TMDB endpoint. Because `request.GET` is merged last:

- A client-supplied `query` query-string parameter overrides the `<str:query>` path segment.
- Pagination, `language`, and any TMDB filter (`with_genres`, `sort_by`, `year`, …) pass through unfiltered — there is no
  allowlist, so the client controls what is sent upstream.

### Response shapes and the renderer interaction

The service layer reshapes TMDB paging into this project's own convention, which is **not** DRF's:

```python
return {
    "next": data["page"] + 1,
    "previous": data["page"] - 1 if data["page"] > 1 else None,
    "count": data["total_pages"],
    "results": [map_search_item(r, MOVIE) for r in data["results"]],
}
```

Consequences a client must know:

- `next`/`previous` are **page numbers**, not URLs.
- `count` is **`total_pages`**, not the number of matching items.
- Because the payload has both `count` and `results`, `StandardJSONRenderer` treats it as paginated: it hoists the three
  keys into `meta.pagination` and replaces `data` with the **bare results array**. So the envelope's `data` is a list for
  search and discover.
- `trending` returns only `{"results": [...]}` — no `count` — so the renderer leaves it alone and `data` stays an object
  with no `meta.pagination` at all. See
  [API Response Conventions](../architecture/api-conventions.md#the-two-pagination-shapes).
- `search` (multi) drops non-movie/non-TV items via the `if r` filter in the comprehension.
- `genres` makes **two** TMDB calls (`genre/movie/list`, `genre/tv/list`) and returns `{"movies": [...], "tv": [...]}`.

`trending` is also the only media service with input validation: `media_type` ∈ {`all`, `movie`, `tv`} and `time_window` ∈
{`day`, `week`}, both validated in Python and raising `ValueError`. `trending` is the only media view that maps that
`ValueError` to a `400`; every other failure path in the app returns `{}` with `500`.

## Error handling and activity logging

The views' error handling is deliberately coarse and inconsistent:

| View | Failure behaviour |
|---|---|
| `get_movie`, `get_tvshow` | `500` with `{"error": str(e)}` — leaks the exception message (upstream URL, validation detail) to the caller. |
| `search`, `search_movie`, `search_tv`, `discover_movies`, `discover_tv`, `genres` | `500` with an empty body `{}`. |
| `trending` | `400 {"error": ...}` for invalid `media_type`/`time_window`, `500 {}` otherwise. |

Activity logging is on every route:

| Event | Payload |
|---|---|
| `MOVIE_VIEW`, `TV_VIEW` | The full serialized `Media` dict (title, tmdb_id, media_type, genres, …) |
| `SEARCH_QUERY` (movie) | `{"type": "movie", "query": query}` |
| `SEARCH_QUERY` (tv, multi) | `{"query": query}.update(request.GET.dict())` — **`dict.update()` returns `None`**, so `properties` arrives as `None` and `log_with_req` substitutes `{}` |

That last row is a live bug: TV and multi search events are recorded with no query in `properties`. It has no downstream
effect today because `SEARCH_QUERY` is not mapped by the [AI pipeline](../workflows/ai-interaction-delivery.md), but any
analytics over search terms will be empty for those two routes. `MOVIE_VIEW`/`TV_VIEW` do feed the pipeline.

## Focused tests

`backend/media/tests.py` — 432 lines, the largest suite in the repo, structured in four
layers plus fixtures (`movie_payload()`, `tv_payload()`, `movie_search_item()`, `tv_search_item()`, `search_response()`)
and a `FakeClient` that records `(endpoint, params)` calls and replays queued responses.

Note that the suite pins the **service** return shape (`next`/`previous`/`count`) but never the *declared* serializer shape,
which is where the stale `MediaSearchResponseSerializer` (`page`/`total_pages`) goes unnoticed — see
[Endpoint Reference — stale media response schemas](../reference/endpoints.md#stale-media-response-schemas).

| Class | What it proves |
|---|---|
| `MediaMapperTests` | Every mapping rule: absolute image URLs, `None` for missing poster/backdrop, `[]` for missing genres, TV `name`→`title` and `first_air_date`→`release_date`, media-type inference, and `None` for unsupported types such as `person`. |
| `TMDBClientTests` | URL construction, default `api_key`/`language` params, absence of `page` when unset, presence when `page=2`, caller param merging, and `HTTPError` propagation from `raise_for_status`. |
| `MediaServiceTests` | Create-on-miss, cache-hit returning the same row **without a second HTTP call** (`FakeClient.calls` length), TV creation, invalid payload raising, search/discover reshaping, `search_multi` filtering, trending validation, and the two-call genres path. |
| `MediaModelSerializerTests` | A fully populated `Media` serializes all fields. |
| `MediaAPITests` | End-to-end through the view with `views.TMDBClient` patched: detail caching (`_get.call_count == 1` across two requests), 500 on upstream failure, results counts and media-type mix for each search variant, and the genres shape. |

The suite never performs a real network call and never asserts the rendered envelope (`response.data` is pre-render).

## Validation

```bash
cd backend
poetry run python manage.py test media                    # whole app
poetry run python manage.py test media.tests.MediaServiceTests      # mapping and caching
poetry run python manage.py test media.tests.MediaAPITests          # endpoint contracts
```

`TMDB_API_KEY` and `TMDB_BASE_URL` must be present in the environment for Django to import settings at all; a live TMDB
key is not needed because every test patches the client.

## Scope boundaries

- **Detail endpoints only populate the cache.** There is no bulk ingest, no scheduled refresh, no way to invalidate a
  cached row except deleting it, and no `Media` write endpoint.
- **No watchlist, rating, or per-user state lives here.** Those belong to `reviews` and (unimplemented) watchlist work.
- **No rate limiting or caching of TMDB responses**, so repeated searches hit TMDB every time.
- **`include_adult` is dead configuration** and `adult` is always stored as the model default `False`, because no mapper
  copies TMDB's `adult` flag onto the row.

## Related pages

- [Data Model](../architecture/data-model.md) — the `Media` entity and its composite constraint.
- [reviews](../apps/reviews.md) — the only consumer of `Media` rows.
- [API Response Conventions](../architecture/api-conventions.md) — why `data` is a list on search routes.
- [activity](../apps/activity.md) — where the `*_VIEW` and `SEARCH_QUERY` events land.
