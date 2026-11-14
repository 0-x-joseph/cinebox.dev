---
type: reference
title: AI Recommendation Strategies
description: Exact retrieval, scoring, fallback, and personalization behavior for by-description, by-cast, by-covers, and for-you recommendations, including JIT interactions and rate limiting.
tags: [ai, recommendations, hybrid, pgvector, jit, collaborative-filtering]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-4340059ae3aeedb03a4cb82f
    resource: repo://apps/ai/app/api/routes/recommendations.py
  - id: openwiki-source-55e52543178b89391e046016
    resource: repo://apps/ai/app/main.py
  - id: openwiki-source-965ed19aebf46dccd28be71d
    resource: repo://apps/ai/app/repositories/catalog.py
  - id: openwiki-source-cb3269de4c526cf288b13ee9
    resource: repo://apps/ai/app/repositories/interaction.py
  - id: openwiki-source-159ff82e754ea6584d77349a
    resource: repo://apps/ai/app/services/interaction_weights.py
  - id: openwiki-source-3303c847a0d517a89b9b12d4
    resource: repo://apps/ai/app/services/rate_limiter.py
  - id: openwiki-source-349ca77a4db78b695540a59e
    resource: repo://apps/ai/app/services/recommender.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# AI Recommendation Strategies

The AI service exposes four recommendation strategies. Three are public content-similarity endpoints; `for-you` is
personalized and protected by the internal JWT. All return a `results` array and a `source` string, with per-item `score`,
`reason`, and `match_type`.

## Route and auth matrix

| Route | Auth | Strategy | `source` values |
|---|---|---|---|
| `POST /ai/recommend/by-description` | Public | Text-vector similarity to a seed | `content-based` |
| `POST /ai/recommend/by-cast` | Public | Shared cast/crew | `content-based` |
| `POST /ai/recommend/by-covers` | Public | Poster-vector similarity | `content-based` |
| `GET /ai/recommend/for-you` | `X-Internal-Auth` | Cold-start / content / hybrid | `popular-fallback`, `content-based`, `hybrid` |

The three public POST routes are rate-limited by `JitRateLimitMiddleware`: client IP from the first `X-Forwarded-For` hop
(or peer address), `JIT_RATE_LIMIT_PER_MINUTE` (default 30) per 60 seconds, `429` with `Retry-After`, and fail-open when
Redis is unavailable.

## By-description

Request body:

```json
{
  "tmdb_id": 27205,
  "content_type": "movie",
  "title": "optional fallback title",
  "overview": "optional fallback overview",
  "genre_ids": [878, 53],
  "poster_path": "/optional.jpg",
  "release_date": "2010-07-16"
}
```

Query: `limit` 1–50 (default 10), `offset` ≥0.

### Query construction

1. Load the seed's stored `text_embedding` if the catalog has the title.
2. If the caller supplies an overview with at least 20 non-whitespace characters and an embedder is available, build the
   query document from **genres + overview only** (title omitted):
   ```text
   Genres: Science Fiction, Thriller
   Overview: <caller overview>
   ```
   Embed that document. This is the overview-first path that avoids lexical title bias.
3. Otherwise use the stored seed vector.
4. If the catalog has no seed and a query vector exists, JIT-persist the seed with `ingest_jit_item` (title/overview,
   genre ids, text embedding, poster, release date).
5. If no query vector can be produced, return genre-popular items when `genre_ids` exist, otherwise popular catalog items,
   excluding the seed.

### Similarity and backfill

The vector query:

```sql
SELECT tmdb_id, content_type, title, poster_path,
       1 - (text_embedding <=> %s::vector) AS score
FROM catalog_items
WHERE text_embedding IS NOT NULL
  AND overview IS NOT NULL AND length(trim(overview)) >= 20
  AND NOT (tmdb_id = %s AND content_type = %s)
ORDER BY text_embedding <=> %s::vector
LIMIT %s OFFSET %s
```

Then:

- Keep only rows with `score >= 0.45` (`SIMILARITY_CUTOFF`), sort descending.
- If fewer than `limit`, backfill first with genre-popular items, then with general popular items.
- Backfill items have `match_type: "popularity"`, `reason: "Popular in <genre>"` or `"Popular on CineBox"`.
- Similar items have `reason: "Similarity: <round(score*100)>%"` and `match_type: "similarity"`.
- `score` is rounded to 4 decimals.

## By-cast

Request body is the same recommendation seed shape; `limit`/`offset` apply. The service JIT-ingests the seed with
`require_people=True`, so an existing row without people is backfilled from TMDB credits.

SQL behavior:

- `seed_people` = all `catalog_item_people` rows for the seed.
- `seed_total` = `SUM(crew ? 3 : 1)`.
- Each candidate's score = `SUM(shared person weight) / seed_total`, where **any** `role_type='crew'` person weighs 3 and
  cast weighs 1.
- Candidates exclude the seed and are ordered by score descending, limit/offset.
- `reason` = `"Shares: <up to 3 distinct shared names>"`; `match_type: "cast"`.

There is no minimum-overlap threshold: one shared crew member can produce a result. If no candidate rows exist, the
service backfills with genre-popular items (using `fallback_genre_ids` or the seed's stored genres), then general popular
items. Backfill items keep the popularity `match_type`/reason.

## By-covers

Request body:

```json
{
  "items": [
    {"tmdb_id": 27205, "content_type": "movie", "poster_path": "/optional.jpg"}
  ]
}
```

`items` must contain 1–3 distinct `(tmdb_id, content_type)` seeds. Duplicate seeds return 422.

Route behavior:

1. For each seed without a poster embedding, count it and try to resolve `poster_path` (JIT item ingest if absent). If
   CLIP is cold at request start, set `cold_model_bypass=true` and do not load it.
2. Call `ensure_poster_embedding` with the remaining `JIT_COVERS_BUDGET_S` budget. Warm CLIP may embed synchronously; cold
   CLIP schedules a background job and returns immediately.
3. Query the average poster vector:
   - Load all seed poster vectors; if none exist, return popular items excluding the seed keys.
   - Average the vectors, L2-normalize the average.
   - Search by cosine distance, excluding exact `(tmdb_id, content_type)` seeds **and** numeric seed ids (guards against
     movie/TV id collisions).
   - No similarity cutoff; order by distance, limit/offset.
4. Results use `match_type: "cover"`, `reason: "similar cover art style"`, `source: "content-based"`.

Diagnostics include `recommend.seeds_without_poster_embedding`, `recommend.cold_model_bypass`, and
`recommend.background_scheduled`; `recommend.match_types` shows whether results were `cover` or `popularity`.

## For-you

`GET /ai/recommend/for-you?limit=&offset=` requires `X-Internal-Auth`; `limit` 1–50, `offset` ≥0.

### Inputs

- `get_user_interactions(user_id, limit=100)` — most recent 100 interactions, with weight from
  `app/services/interaction_weights.py`:
  - like 3, watchlist 2, view 1, dislike -3
  - rate ≥7 → 3 (`rate_high`), rate ≥5 → 1 (`rate_mid`), rate <5 → -3 (`rate_low`)
  - analytics actions → 0; unsupported actions raise
- `get_user_interacted_keys(user_id)` — all titles with view/like/dislike/watchlist/rate, excluded from results.
- `get_platform_stats()` — positive interactions = like/watchlist/view or rate ≥5/null; distinct active users.

### Guardrails

```text
n = count(positive_interactions)

n == 0
  -> popular items, source="popular-fallback"

n < 3 OR platform positive < 50 OR distinct users < 5
  -> profile-embedding content recommendations, source="content-based"

n >= 3 AND platform sufficient
  -> hybrid blend (below)
```

### Content profile

`recommend_by_profile_embedding`:

1. Collapse the user's interactions to one seed per title, keeping the highest weight (ties: most recent). The seed keeps
   the winning action/rating for the reason string.
2. Load each seed's stored text vector. If none exist, return popular.
3. Build a weighted centroid: `sum(max(0.1, weight) * vector) / sum(max(0.1, weight))`.
4. Exclude all seen titles and the seed rows themselves.
5. Nearest-neighbor query by cosine distance; score = `1 - distance`.
6. Each result's reason is the **closest seed's** reason: `Because you liked X`, `Because you rated X 8.5`,
   `Because X is on your watchlist`, or `Because you viewed X`.

### Hybrid blend

When `n >= 3` and the platform is sufficient:

```python
alpha_behavior = 0.7 if n >= 10 else ((n - 3) / 7.0) * 0.7
alpha_content = 1.0 - alpha_behavior
```

So alpha behavior is 0 at 3 interactions, 0.1 at 4, 0.4 at 7, and 0.7 at 10+.

- `candidate_limit = max(50, (limit + offset) * 3)`.
- CF candidates: `get_item_cooccurrences(seed_items=top 10 positive, exclude_user_id, min_support=2, limit)`.
  - Positive interactions CTE: like/watchlist/view or rate ≥5/null.
  - Score = distinct co-occurring users / total distinct positive users.
  - Grouped by candidate and seed; `support_count >= 2`; ordered by support then score.
  - Reason: `Users who enjoyed <seed title> also liked this`.
- Content candidates: profile centroid, same exclusions, `limit=candidate_limit`.
- Index both by `(tmdb_id, content_type)`; skip seen keys.
- Final score = `alpha_behavior * cf_score + alpha_content * content_score`.
- If `alpha_behavior >= 0.35`, a candidate present in both pools takes the CF reason; otherwise the content reason is kept.
- Sort by final score descending, then slice `offset:offset+limit`.
- `source = "hybrid"` if any CF candidate was added; else `"content-based"`.
- Empty blended page → popular fallback.

Pagination is offset-based over the blended list; the candidate limit is widened to account for `offset`.

## Offline interaction-weight calibration

`apps/ai/tools/weight_calibration/` is a development-only experiment that validates the seven-bucket policy without
changing production scoring. It generates synthetic users and future labels from catalog embeddings, then evaluates
production weights against learned and uniform weights on **unseen** candidates using `Recall@10` and `NDCG@10`, with a
cold-start slice for users with five or fewer profile actions.

The learned policy comes from an L2-regularized logistic regression on bucket-level profile/candidate cosine features.
Coefficients are mapped to the production scale by dividing by the largest absolute coefficient and multiplying by 3.0;
the artifact is rejected if positive buckets do not get positive weights or if `rate_low`/`dislike` are not negative.
The run records a manifest with the seed, cutoff, catalog/dataset hashes, embedding metadata, and config, and fixed seeds
must reproduce the same dataset hash and metrics.

The CLI is read-only against the catalog and writes canonical JSONL data plus a versioned artifact under the Git-ignored
`data/weight_calibration/` directory. `make weights-calibrate` runs one seed; `--seeds 42,43,44,45,46` runs a sweep with
mean and 95% confidence intervals. No `WeightPolicy` loader is wired into the recommender: production continues to use the
heuristic in `app/services/interaction_weights.py`, and a synthetic artifact is never a production input.

## Worked examples

### Cold start

User has 0 positive interactions. `popular-fallback` returns the top popularity items not already seen. Each item has
`match_type="popularity"`, `reason="Popular on CineBox"`, and a small score clamped between 0.01 and 0.20.

### Thin user

User has 2 likes. `n=2 < 3`, so `content-based`: a weighted centroid from those two liked titles, nearest neighbors
excluding them. If the platform has fewer than 50 positive interactions or 5 users, the same content path is used even for
heavier users.

### Established user

User has 12 positive interactions and the platform is sufficient. `alpha_behavior=0.7`. CF candidates from the 10 most
recent positives are blended with centroid matches. Results that appear in both pools combine 70% CF score and 30%
content score; a CF-only item has a 70%-weighted score. `source="hybrid"`.

### Seed missing from catalog

`by-description`/`by-cast` JIT-fetch the title from TMDB; covers may JIT-fetch the item and defer the CLIP embedding. If
the fetch/embedding fails, the endpoint falls back to popularity/backfill rather than returning a 500.

## Response shape

```json
{
  "results": [
    {
      "tmdb_id": 27205,
      "content_type": "movie",
      "title": "Inception",
      "poster_path": "/oYuLEt3zVCKq57qu2F8dT7NIa6f.jpg",
      "score": 0.92,
      "reason": "Because you liked The Matrix",
      "match_type": "similarity"
    }
  ],
  "source": "hybrid"
}
```

`match_type` is one of `similarity`, `popularity`, `cast`, or `cover` (the model’s literal type). `score` may be small for
popularity items because it is a normalized popularity proxy, not a cosine score.

## Related pages

- [AI Embeddings and JIT Enrichment](embeddings-and-jit.md) — vector models and poster job lifecycle.
- [AI Service Route Contracts](routes-and-contracts.md) — request validation and status codes.
- [AI Gateway, Recommendations, and Chat](../workflows/ai-recommendations-and-chat.md) — Django gateway behavior.
- [AI Data Model](../reference/data-model-ai.md) — catalog and interaction tables.
