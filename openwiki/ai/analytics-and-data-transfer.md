---
type: reference
title: AI Analytics and Data Transfer
description: Catalog, operations, and user taste analytics computations, plus AI-service export/import formats, limits, validation, and ownership rules.
tags: [ai, analytics, taste-profile, data-export, data-import, csv, xml]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-fa83d3cd5ddfecf4cca77f3e
    resource: repo://apps/ai/app/api/routes/data_transfer.py
  - id: openwiki-source-94430a0486611d75c190e66e
    resource: repo://apps/ai/app/core/telemetry.py
  - id: openwiki-source-965ed19aebf46dccd28be71d
    resource: repo://apps/ai/app/repositories/catalog.py
  - id: openwiki-source-d23f67ee097f805ad846c47e
    resource: repo://apps/ai/app/repositories/conversation.py
  - id: openwiki-source-cb3269de4c526cf288b13ee9
    resource: repo://apps/ai/app/repositories/interaction.py
  - id: openwiki-source-932478c28d734f6f8d0247c4
    resource: repo://apps/ai/app/services/analytics.py
  - id: openwiki-source-208cf73a2e35f85c942730ed
    resource: repo://apps/ai/app/services/data_transfer.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# AI Analytics and Data Transfer

The AI service exposes three analytics surfaces and a separate user-data transfer surface. Analytics reads the catalog,
the in-process telemetry collector, and the `interactions` table. Data transfer reads and writes only the verified user's
`interactions` and `conversations` rows.

## Analytics routes

| Method | Route | Auth | Purpose |
|---|---|---|---|
| GET | `/ai/analytics/catalog` | Public | Catalog summary, genre distribution, year trends, popularity leaders |
| GET | `/ai/analytics/catalog/export` | Public | Same data as JSON or CSV |
| GET | `/ai/analytics/operations` | Public | In-process telemetry, rate-limit state, interaction counts |
| GET | `/ai/analytics/overview` | Public | Catalog summary + operational summary |
| GET | `/ai/analytics/users/me` | `X-Internal-Auth` | Personal taste profile |

Django gates `catalog`, `catalog/export`, `operations`, and `overview` behind user authentication even though the AI
routes are public; `users/me` is protected at both layers.

### Catalog analytics

`CatalogRepository.get_catalog_analytics` accepts:

| Query | Validation | Effect |
|---|---|---|
| `content_type` | `movie` or `tv` | Filters `catalog_items.content_type` |
| `start_year` | 1900–2100 | `SUBSTRING(release_date,1,4) >= start_year` |
| `end_year` | 1900–2100 | `SUBSTRING(release_date,1,4) <= end_year` |
| `min_votes` | ≥0 | `COALESCE(vote_count,0) >= min_votes` |

Result:

```json
{
  "summary": {
    "total_items": 0,
    "movie_count": 0,
    "tv_count": 0,
    "avg_vote_average": 0.0,
    "avg_popularity": 0.0
  },
  "genre_distribution": [
    {"genre_id": 28, "genre_name": "Action", "count": 0, "avg_rating": 0.0}
  ],
  "release_year_trends": [
    {"year": 2024, "count": 0, "avg_rating": 0.0, "avg_popularity": 0.0}
  ],
  "popularity_leaders": [
    {"tmdb_id": 0, "content_type": "movie", "title": "", "popularity": 0.0,
     "vote_average": 0.0, "vote_count": 0, "release_date": "", "poster_path": null}
  ],
  "metadata": {
    "data_source": "tmdb_catalog_batch",
    "filters": {"content_type": null, "start_year": null, "end_year": null, "min_votes": 0}
  }
}
```

Computation details:

- Genre names are resolved through `embedder.GENRE_MAP`; unknown ids become `Genre <id>`.
- Genre distribution joins `catalog_item_genres`, groups by `genre_id`, orders by item count descending, and returns at
  most 20 genres.
- Year trends only include rows whose `release_date` matches `^[0-9]{4}`, group by the four-digit year, order ascending,
  and return at most 50 years.
- Popularity leaders order by `popularity DESC`, limit 10, and round popularity/vote average to two decimals.
- Redis caches the whole result for 300 seconds under
  `cache:analytics:catalog:<type>:<start>:<end>:<min_votes>`. A Redis failure only logs debug and falls through to SQL.

CSV export writes four labelled sections: summary (`Metric,Value`), genre distribution, release-year trends, and
popularity leaders. JSON export is the raw analytics object, indented.

### Operational analytics

`GET /ai/analytics/operations` returns:

```json
{
  "telemetry": {
    "total_requests": 0,
    "status_codes": {},
    "route_counts": {},
    "average_latency_ms": 0.0,
    "error_rate": 0.0
  },
  "rate_limiting": {
    "status": "active",
    "redis_connected": true,
    "bypassed_requests_count": 0
  },
  "interactions": {
    "total_interactions": 0,
    "distinct_active_users": 0,
    "action_breakdown": {"like": 0, "dislike": 0, "watchlist": 0, "view": 0, "rate": 0}
  },
  "recent_events": [],
  "timestamp": "…"
}
```

- `TelemetryCollector` retains the last 1000 request events **in process memory**; the numbers reset on restart and are
  per worker, not cluster-wide.
- `total_interactions` is actually the platform's positive-interaction count (`like`/`watchlist`/`view`, or `rate` with
  `rating_value >= 5` or null), not a raw row count.
- `action_breakdown` only exposes like/dislike/watchlist/view/rate; other actions are omitted even though they exist in
  `interactions`.
- `recent_events` returns the last 30 telemetry events with request id, timestamp, method, path, status, duration, user id,
  and error.
- Rate limiting reports `"bypassed"` when Redis ping fails. The bypass counter increments whenever a limiter fails open.

`GET /ai/analytics/overview` combines `catalog.summary`, `telemetry`, `rate_limiting`, `interactions`, and a
`generated_at` timestamp.

### User taste profile

`GET /ai/analytics/users/me` returns a rule-based synthesis of the authenticated user's interaction history:

| Field | Computation |
|---|---|
| `taste_persona` | Top genre mapped to a fixed archetype; `Curious Newcomer` for zero events or no genre |
| `top_genre` | First genre in affinity order |
| `critic_profile` | Rated-title count, user average, catalog average, delta, critic persona |
| `content_type_breakdown` | All interactions split movie/TV; preferred type if one side ≥60%, else `balanced` |
| `temporal_patterns` | Hour/day counts; periods morning 05–11, afternoon 12–17, evening 18–22, night otherwise |
| `engagement_metrics` | Discovery ratio, watchlist retention, sentiment approval, rating completion |
| `activity_summary` | Counters and full action breakdown |
| `genre_affinity` | Top 10 genres with affinity score and share |
| `rating_distribution` | Rounded rating buckets, descending |
| `decade_breakdown` | Release decades for consumed titles, ascending, limit 10 |

#### Genre affinity

The query includes interactions where action is `like`, `watchlist`, or `rate` with `rating_value >= 6`, joins
`catalog_item_genres`, and sums:

- `like`: 2.0
- `rate >= 7.0`: `rating_value / 4.0`
- `watchlist`: 1.0
- otherwise: 0.5 (the WHERE clause means the fallback is not normally reached)

Only the top 10 genres are returned. `share_percentage` is each score divided by the sum of those top-10 scores, so the
shares sum to 100 within the returned set, not across the user's whole history.

#### Critic persona thresholds

`get_user_critic_divergence` compares the user's rating average with the catalog's `vote_average` for the same titles
(only catalog rows with `vote_average > 0`):

| Delta (`user_avg - catalog_avg`) | Persona |
|---|---|
| > 1.0 | Generous Enthusiast |
| ≥ 0.3 | Optimistic Viewer |
| > -0.3 | Consensus Aligned |
| ≥ -1.0 | Selective Critic |
| < -1.0 | Tough Critic |
| No rated titles | Unrated Explorer |

#### Engagement metrics

- `discovery_ratio = views / max(1, searches)` only when `searches > 0`, else `null`.
- `watchlist_retention_rate = max(0, watchlist - removed_watchlist) / watchlist * 100` when watchlist > 0.
- `sentiment_approval_rate = likes / (likes + dislikes) * 100` when reactions exist.
- `rating_completion_rate = ratings / views * 100` when views > 0.

All rates are rounded to one decimal place. The activity summary counts all interactions, distinct titles, action totals,
and the average rating.

#### Persona map

`Drama → Dramatic Cinephile`, `Science Fiction → Sci-Fi Visionary`, `Action → Adrenaline Enthusiast`,
`Animation → Animation Connoisseur`, `Horror → Midnight Screamer`, `Crime → Noir Investigator`, `Comedy → Joy Seeker`,
`Thriller → Suspense Seeker`, `Romance → Hopeless Romantic`, `Adventure → Epic Voyager`, `Fantasy → Mythic Dreamer`,
`Documentary → Truth Seeker`, `Mystery → Puzzle Solver`, `War → History Chronicler`, `Western → Frontier Wanderer`,
`Music → Rhythm Enthusiast`, `Family → Family Curator`. Unknown genres become `<Genre> Explorer`.

## Data export

`GET /ai/data/export` requires `X-Internal-Auth`. Query parameters:

| Parameter | Values | Default |
|---|---|---|
| `data_type` | `all`, `interactions`, `conversations` | `all` |
| `format` | `json`, `csv`, `xml` | `json` |

The export caps each dataset at **1000 rows** (`get_user_interactions(limit=1000)`,
`get_user_conversations(limit=1000)`) and does not paginate. A user with more rows gets a silently truncated archive.

### JSON

```json
{
  "user_id": "…",
  "exported_at": "2026-11-10T…",
  "interactions": [
    {"user_id": "…", "tmdb_id": 27205, "content_type": "movie", "action": "rate",
     "rating_value": 9.0, "created_at": "…"}
  ],
  "conversations": [
    {"id": 1, "conversation_id": "uuid", "user_id": "…", "role": "user",
     "content": "…", "created_at": "…"}
  ]
}
```

Sections are omitted when `data_type` excludes them.

### CSV

- `interactions`: columns `user_id,tmdb_id,content_type,action,rating_value,created_at`.
- `conversations`: columns `conversation_id,user_id,role,content,created_at`.
- `all`: one table with `record_type` plus the union of both field sets; interaction rows fill conversation columns with
  blanks and vice versa.

### XML

Root `<user_data user_id="…" exported_at="…">` with `<interactions><interaction>` and
`<conversations><message>` children. Each interaction has `tmdb_id`, `content_type`, `action`, `rating_value`,
`created_at`; each message has `conversation_id`, `role`, `content`, `created_at`.

The endpoint returns an attachment named `user_<user_id>_<data_type>.<format>` with `application/json`, `text/csv`, or
`application/xml`.

## Data import

`POST /ai/data/import?format=json|csv|xml` requires `X-Internal-Auth`. The body is parsed and validated, then inserted in
bulk. The verified token subject always becomes the row owner:

```python
target_user_id = verified_user_id
for item in interactions:
    item["user_id"] = target_user_id
for item in conversations:
    item["user_id"] = target_user_id
```

A `user_id` is still required by validation, even though it is overwritten. This prevents one user from importing data
for another.

### Validation rules

Interactions:

- `user_id` present.
- `tmdb_id` present, integer, > 0.
- `content_type` in `movie`/`tv` (case-insensitive, defaults to `movie` for JSON).
- `action` in the full action set: `view`, `like`, `dislike`, `watchlist`, `rate`, `search_query`,
  `removed_watchlist`, `liked_review`, `downvote_comment`, `edit_review`, `delete_review`, `comment`.
- `rating_value` required only for `rate`, forbidden for every other action, numeric, 0–10.

Conversations:

- `user_id` present.
- `conversation_id` valid UUID.
- `role` in `user`, `assistant`, `system`.
- `content` present (null is rejected; empty string is accepted).

Formats:

- JSON accepts top-level `{user_id, interactions:[], conversations:[]}`. A global `user_id` fills missing row values.
- CSV dispatches each row by `record_type` or by the presence of `tmdb_id`/`conversation_id`; `all` exports round-trip.
- XML reads `user_id` from the root or each child; `.//interaction` and `.//message` are parsed.

Empty input, no valid rows, malformed JSON/CSV/XML, invalid action/content type/UUID/role/rating, and invalid numeric
fields raise `DataTransferValidationError`; the route maps that to HTTP 400 with the exception text. Unexpected insert
errors become a generic 500. Imports commit both interaction and conversation inserts independently; there is no
all-or-nothing transaction across the two tables. There is no explicit payload size limit or row cap on import.

## Interaction action buckets and weights

The canonical action sets and affinity weights live in `app/services/interaction_weights.py`; the interaction repository
re-exports them for existing callers. The policy uses seven fixed buckets:

| Bucket | Actions / rating band | Production weight |
|---|---|---|
| `view` | `view` | 1.0 |
| `watchlist` | `watchlist` | 2.0 |
| `like` | `like` | 3.0 |
| `rate_high` | `rate` with rating ≥ 7.0 | 3.0 |
| `rate_mid` | `rate` with 5.0 ≤ rating < 7.0 | 1.0 |
| `rate_low` | `rate` with rating < 5.0 | -3.0 |
| `dislike` | `dislike` | -3.0 |

Analytics-only actions (`search_query`, `removed_watchlist`, `liked_review`, `downvote_comment`, `edit_review`,
`delete_review`, `comment`) return no bucket and a weight of `0.0`. The bucket order is fixed for the offline calibration
artifact and learning-to-rank features; the production values remain unchanged and are not loaded from that artifact.

## Related pages

- [AI Service Route Contracts](routes-and-contracts.md) — request/response route table.
- [AI Data Model](../reference/data-model-ai.md) — interactions/conversations tables.
- [Privacy and GDPR Data Exports](../workflows/privacy-and-data-exports.md) — Django archive path, which is separate.
- [AI Service Architecture](../architecture/ai-service.md) — service layering and caching.
