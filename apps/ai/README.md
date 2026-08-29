# CineSphere AI Service

## 1. Overview

CineSphere AI owns a local movie and TV catalog derived from TMDB and exposes intelligence features over that catalog: grounded RAG chat, four recommendation modes (description similarity, cast/crew overlap, cover-art similarity, and personalized hybrid recommendations), user interaction capture, user-data transfer, and analytics aggregations. It runs independently from the rest of CineSphere, with its own PostgreSQL database and API boundary. In the 42 subject mapping, this service supplies the backend work for the Recommendation, RAG, and LLM Major modules and the Data Export/Import Minor; the Analytics Major is complete only when the frontend delivers the required interactive dashboard.

The verified local development dataset contains approximately 6,283 deduplicated movie and TV records. Every record has a text embedding. Poster embeddings are versioned and retryable, with 134 collision-affected records still queued for regeneration.

## 2. Architecture at a glance

```text
Frontend / backend integration
             |
             v
      FastAPI AI service
       |             |
       v             v
PostgreSQL 16     Redis
 + pgvector       rate limiting
       |
       +-- catalog, text/poster vectors, interactions, conversations

Batch jobs only:
TMDB API -> catalog ingestion -> text embeddings -> poster embeddings

Chat generation:
Gemini primary -> Groq vendor fallback -> grounded catalog fallback
```

| Component | Current decision | Operational meaning |
|---|---|---|
| API | Python 3.11+ and FastAPI | The API process is independent from the rest of the application. Chat query expansion, embedding generation, vector retrieval, and provider streaming are kept off the async event loop. |
| Catalog/vector store | PostgreSQL 16 with pgvector | Structured catalog data and 384-dimensional text/512-dimensional poster vectors live in one AI-owned database. Qdrant is not used. |
| Rate limiting | Redis | Chat is limited to 10 requests per user identifier per 60 seconds. Redis failure is fail-open: requests continue, `/ai/health` reports `degraded`, and bypasses are counted in operational analytics. |
| Catalog source | TMDB | TMDB is called only by manual ingestion and poster-download jobs. Request handlers never call TMDB; serving continues from the local catalog if TMDB is unavailable. |
| Primary LLM | Google Gemini: `gemini-3.6-flash`, then `gemini-3.5-flash-lite` | Default provider for query expansion and streamed grounded answers. |
| Vendor fallback | Groq: `openai/gpt-oss-120b` | Uses an independent provider quota for resilience when Gemini is unavailable or rate-limited. The roadmap records Groq's selected allowance as 30 RPM / 1K RPD. |
| Local ML | Sentence Transformers and CLIP via `sentence-transformers`/PyTorch | Text and poster embeddings run locally with no per-item embedding API quota. Models are loaded lazily where applicable. |

`PRIMARY_LLM_PROVIDER=gemini` uses Gemini first and Groq second. Setting it to `groq` reverses that order for local testing. If neither provider can answer, chat emits retrieved catalog sources and a grounded fallback message rather than inventing titles.

## 3. Integration contract

### Backend — release blocker: verified identity

**Do not expose the user-scoped endpoints beyond local testing until the team chooses and implements one verified identity mechanism.** The decision required in the integration meeting is exactly one of:

1. The backend verifies the session and forwards a trusted user ID header on proxied AI calls; or
2. The AI service receives a token and verifies it itself through the authentication provider's JWKS endpoint.

The `user_id` fields currently accepted in request bodies and query strings are routing and storage inputs only. **They are not authentication.** A caller can currently submit another user's ID. Until the handshake is implemented, interactions, personalized recommendations, conversations/chat history, and data export/import must remain local-only. Conversation reads are already scoped by both `conversation_id` and `user_id`, but that ownership check is only meaningful after `user_id` is trusted.

The service does not need access to the backend database, shared schemas, or backend auth internals. If the trusted-header option is chosen, the AI service must only be reachable through the trusted proxy path; the frontend-direct-call assumption must be revised accordingly.

### Frontend

The complete callable surface and filled examples are in [All API endpoints](#4-all-api-endpoints). Three integration requirements are essential:

- Call `POST /ai/interactions` for **every** `like`, `dislike`, `watchlist`, `view`, and `rate` action. Without these events, the service has no first-party behavior data and personalization cannot learn. A `rate` event requires a `rating_value` from 0 to 10; other actions must send `rating_value: null` or omit it.
- `POST /ai/recommend/by-covers` does **not** upload or accept an image. It accepts exactly three distinct `(tmdb_id, content_type)` records already present in the AI catalog. Those titles are taste anchors; the service averages their existing CLIP poster vectors and returns visually similar catalog titles.
- The Analytics Major is a cross-team deliverable, not complete from the AI API alone. The service supplies raw aggregations and operational data through `/ai/analytics/catalog`, `/ai/analytics/operations`, and `/ai/analytics/overview`. The frontend owns interactive charts, filters, live refresh behavior, and the rendered dashboard experience required to claim the module.

All recommendation list endpoints support `limit` (default 10, range 1–50) and `offset` (default 0). A catalog identity is always the composite pair `(tmdb_id, content_type)` because movie and TV IDs can overlap.

### DevOps

The runtime has three services:

| Service | How it runs today | Required dependency |
|---|---|---|
| AI API | Host Python process via `make dev` or Uvicorn on `127.0.0.1:8000` | PostgreSQL is critical; Redis is non-critical but required for enforced rate limiting. |
| `ai-db` | `pgvector/pgvector:pg16` through `docker-compose.yml`, host port `5432` | Persistent volume `./data/pgdata`; database `cinesphere_ai`; local compose credentials are `postgres`/`postgres`. |
| `redis` | `redis:alpine` through `docker-compose.yml`, host port `6379` | Used for chat rate limiting and its operational status. |

The current compose file starts PostgreSQL and Redis only. The AI application and ML tooling are not currently containerized. This was a deliberate local-development decision because PyTorch makes application image builds prohibitively slow; `make dev` starts the two containers and then runs the API from `.venv` with hot reload. Production packaging of the API process is therefore a DevOps integration task, without moving the AI database into another team's datastore.

Configuration is loaded from `apps/ai/.env`:

| Variable | Consumer | Requirement |
|---|---|---|
| `DATABASE_URL` | API and all three batch jobs | Required for all useful operation. The example points to local `ai-db`. |
| `REDIS_URL` | API | Required to enforce rate limits. If unavailable, the API deliberately fails open and reports degraded health. |
| `GEMINI_API_KEY` | Chat | Required to use the primary Gemini path. |
| `GROQ_API_KEY` | Chat | Required to provide the independent Groq fallback path. |
| `PRIMARY_LLM_PROVIDER` | Chat | `gemini` by default; use `groq` to reverse provider order during development/testing. |
| `TMDB_API_KEY` | Ingestion job only | Required by `cinesphere-ingest`; not used by request handlers. |

Catalog ingestion and both embedding generators are manual one-time/periodic jobs. They are not startup hooks, deployment steps, or CI jobs. At the current 6,283-row scale they perform real network/CPU work and must be scheduled intentionally. Section 15 of the roadmap records the completed scale-up, full text-embedding pass, and poster smoke test, but does **not** record trustworthy wall-clock durations; no runtime estimate is claimed here. Capture elapsed times during the next full refresh before establishing deployment windows.

A fresh environment creates the database schema when the API starts, but it does not seed the catalog or copy the developer's local database/poster cache. The AI team must run or provision the manual data pipeline before recommendation, retrieval, and catalog analytics endpoints can return populated results.

## 4. All API endpoints

The examples below use `http://127.0.0.1:8000`. Values in recommendation and analytics responses depend on the current catalog and interaction history.

### Recommendations

#### Personalized hybrid recommendations

`GET /ai/recommend/for-you?user_id=550e8400-e29b-41d4-a716-446655440000&limit=10&offset=0`

Returns popular fallback, content-based, or hybrid results according to user history and platform-wide interaction sufficiency.

```bash
curl 'http://127.0.0.1:8000/ai/recommend/for-you?user_id=550e8400-e29b-41d4-a716-446655440000&limit=10&offset=0'
```

```json
{
  "results": [
    {
      "tmdb_id": 27205,
      "content_type": "movie",
      "title": "Inception",
      "score": 0.92,
      "reason": "Because you liked The Matrix"
    }
  ],
  "source": "hybrid"
}
```

`source` can reflect the active strategy, including `popular-fallback`, `content-based`, or `hybrid`.

#### Description similarity

`POST /ai/recommend/by-description?limit=10&offset=0`

Finds nearest catalog titles using the seed title's text embedding and excludes the seed.

```bash
curl -X POST 'http://127.0.0.1:8000/ai/recommend/by-description?limit=2&offset=0' \
  -H 'Content-Type: application/json' \
  -d '{"tmdb_id":27205,"content_type":"movie"}'
```

```json
{
  "results": [
    {
      "tmdb_id": 109431,
      "content_type": "movie",
      "title": "Identity Thief",
      "score": 0.481,
      "reason": "Similarity: 48%"
    }
  ],
  "source": "content-based"
}
```

#### Cast and director overlap

`POST /ai/recommend/by-cast?limit=10&offset=0`

Ranks titles sharing cast or directors with the seed; a shared director has more weight than a shared cast member.

```bash
curl -X POST 'http://127.0.0.1:8000/ai/recommend/by-cast?limit=2&offset=0' \
  -H 'Content-Type: application/json' \
  -d '{"tmdb_id":27205,"content_type":"movie"}'
```

```json
{
  "results": [
    {
      "tmdb_id": 49026,
      "content_type": "movie",
      "title": "The Dark Knight Rises",
      "score": 0.6,
      "reason": "Shares: Christopher Nolan, Joseph Gordon-Levitt, Tom Hardy"
    }
  ],
  "source": "content-based"
}
```

#### Cover-art similarity from three taste anchors

`POST /ai/recommend/by-covers?limit=10&offset=0`

Accepts exactly three distinct existing catalog identities, averages their stored poster embeddings, excludes all three seeds, and returns nearest cover-art vectors. This endpoint accepts JSON identifiers—not multipart data and not an uploaded image.

```bash
curl -X POST 'http://127.0.0.1:8000/ai/recommend/by-covers?limit=2&offset=0' \
  -H 'Content-Type: application/json' \
  -d '{
    "items": [
      {"tmdb_id":27205,"content_type":"movie"},
      {"tmdb_id":603,"content_type":"movie"},
      {"tmdb_id":157336,"content_type":"movie"}
    ]
  }'
```

```json
{
  "results": [
    {
      "tmdb_id": 64635,
      "content_type": "movie",
      "title": "Total Recall",
      "score": 0.843,
      "reason": "similar cover art style"
    }
  ],
  "source": "content-based"
}
```

### Chat

#### Grounded multi-turn RAG chat

`POST /ai/chat`

Expands the current question using up to four recent conversation turns, retrieves 15 text-vector candidates, and streams a grounded answer with the catalog identities actually cited by the model. Omit `conversation_id` for a new conversation; reuse the returned ID for follow-up turns. The endpoint is limited to 10 calls per user identifier per 60 seconds when Redis is available.

```bash
curl -N -X POST 'http://127.0.0.1:8000/ai/chat' \
  -H 'Content-Type: application/json' \
  -d '{
    "user_id":"550e8400-e29b-41d4-a716-446655440000",
    "message":"Recommend mind-bending science fiction about dreams"
  }'
```

```text
event: conversation_id
data: {"conversation_id":"7a9a51f8-3634-4a56-a73a-b3e5227a9826"}

event: sources
data: [{"tmdb_id":4977,"content_type":"movie","title":"Paprika"},{"tmdb_id":27205,"content_type":"movie","title":"Inception"}]

event: message
data: {"token":"Paprika and Inception both explore layered dream realities..."}
```

The frozen contract defines `sources`, `message`, and `error` events. The current implementation also emits `conversation_id` first so the client can continue the same conversation. Message events are incremental tokens/chunks, so clients must append them until the stream closes. An error event has `data: {"error":"..."}`.

### Interactions

#### Record a behavior signal

`POST /ai/interactions` → HTTP 201

Stores the first-party signal consumed by personalized recommendations. Valid actions are `view`, `like`, `dislike`, `watchlist`, and `rate`.

```bash
curl -X POST 'http://127.0.0.1:8000/ai/interactions' \
  -H 'Content-Type: application/json' \
  -d '{
    "user_id":"550e8400-e29b-41d4-a716-446655440000",
    "tmdb_id":27205,
    "content_type":"movie",
    "action":"rate",
    "rating_value":8.5
  }'
```

```json
{
  "status": "success",
  "interaction_id": 8421
}
```

Action weights are `like: +3`, `watchlist: +2`, `view: +1`, and `dislike: -3`. Ratings use the frozen 0–10 contract: `>= 7` maps to `+3`, `5–<7` to `+1`, and `< 5` to `-3`. `rating_value` is required only for `rate` and rejected for every other action.

### Data export/import

These endpoints transfer user-owned interactions and conversation messages only. The TMDB catalog is explicitly excluded.

#### Export user data

`GET /ai/data/export?user_id=550e8400-e29b-41d4-a716-446655440000&data_type=all&format=json`

`data_type` is `all`, `interactions`, or `conversations`. `format` is `json`, `csv`, or `xml`. The response is a downloadable `application/json`, `text/csv`, or `application/xml` document. Each category is limited to 1,000 exported records by the current service implementation.

```bash
curl -OJ 'http://127.0.0.1:8000/ai/data/export?user_id=550e8400-e29b-41d4-a716-446655440000&data_type=all&format=json'
```

```json
{
  "user_id": "550e8400-e29b-41d4-a716-446655440000",
  "exported_at": "2026-08-29T09:30:00+00:00",
  "interactions": [
    {
      "user_id": "550e8400-e29b-41d4-a716-446655440000",
      "tmdb_id": 27205,
      "content_type": "movie",
      "action": "rate",
      "rating_value": 8.5,
      "created_at": "2026-08-29 09:20:00"
    }
  ],
  "conversations": [
    {
      "id": 51,
      "conversation_id": "7a9a51f8-3634-4a56-a73a-b3e5227a9826",
      "user_id": "550e8400-e29b-41d4-a716-446655440000",
      "role": "user",
      "content": "Recommend mind-bending science fiction about dreams",
      "created_at": "2026-08-29 09:25:00"
    }
  ]
}
```

#### Import user data

`POST /ai/data/import?format=json`

Accepts a raw JSON, CSV, or XML body and validates identifiers, content types, actions, rating semantics, conversation UUIDs, roles, and timestamps before bulk insertion.

```bash
curl -X POST 'http://127.0.0.1:8000/ai/data/import?format=json' \
  -H 'Content-Type: application/json' \
  --data-binary '{
    "user_id":"550e8400-e29b-41d4-a716-446655440000",
    "interactions":[
      {"tmdb_id":603,"content_type":"movie","action":"like","rating_value":null}
    ],
    "conversations":[
      {
        "conversation_id":"7a9a51f8-3634-4a56-a73a-b3e5227a9826",
        "role":"user",
        "content":"Show me science fiction films"
      }
    ]
  }'
```

```json
{
  "status": "success",
  "imported_interactions": 1,
  "imported_conversations": 1
}
```

### Analytics

The analytics endpoints provide data and aggregations for the frontend-owned dashboard. Operational telemetry is an in-process ring buffer and therefore resets when the API process restarts.

#### Catalog analytics

`GET /ai/analytics/catalog?content_type=movie&start_year=2000&end_year=2024&min_votes=50`

Returns batch analytics over the locally ingested TMDB dataset: summary counts, genre distribution, release-year trends, popularity leaders, and applied filter metadata.

```bash
curl 'http://127.0.0.1:8000/ai/analytics/catalog?content_type=movie&start_year=2000&end_year=2024&min_votes=50'
```

```json
{
  "summary": {
    "total_items": 1491,
    "movie_count": 1491,
    "tv_count": 0,
    "avg_vote_average": 7.0,
    "avg_popularity": 14.94
  },
  "genre_distribution": [
    {"genre_id":28,"genre_name":"Action","count":514,"avg_rating":6.83}
  ],
  "release_year_trends": [
    {"year":2000,"count":27,"avg_rating":7.11,"avg_popularity":13.64}
  ],
  "popularity_leaders": [
    {
      "tmdb_id":634649,
      "content_type":"movie",
      "title":"Spider-Man: No Way Home",
      "popularity":596.31,
      "vote_average":7.94,
      "vote_count":22686,
      "release_date":"2021-12-15"
    }
  ],
  "metadata": {
    "data_source":"tmdb_catalog_batch",
    "filters":{"content_type":"movie","start_year":2000,"end_year":2024,"min_votes":50}
  }
}
```

The current implementation also returns `poster_path` on each popularity leader. That field is additive but is not part of Section 6's frozen response contract; frontend code should not make it mandatory without a deliberate contract update.

#### Export catalog analytics

`GET /ai/analytics/catalog/export?format=csv`

Accepts `format=json|csv` and the same optional `content_type`, `start_year`, `end_year`, and `min_votes` filters as the catalog endpoint. Returns a downloadable `catalog_analytics.json` or `catalog_analytics.csv`.

```bash
curl -OJ 'http://127.0.0.1:8000/ai/analytics/catalog/export?format=csv&content_type=movie&min_votes=50'
```

```text
--- CATALOG SUMMARY ---
Metric,Value
total_items,1491
...
--- GENRE DISTRIBUTION ---
Genre ID,Genre Name,Item Count,Average Rating
28,Action,514,6.83
```

#### Operational analytics

`GET /ai/analytics/operations`

Returns live request telemetry, Redis/rate-limit state, interaction activity, the most recent 30 request events, and a UTC timestamp.

```bash
curl 'http://127.0.0.1:8000/ai/analytics/operations'
```

```json
{
  "telemetry": {
    "total_requests": 500,
    "status_codes": {"200":490,"422":8,"500":2},
    "route_counts": {"/ai/chat":300,"/ai/recommend/for-you":200},
    "average_latency_ms": 32.5,
    "error_rate": 0.02
  },
  "rate_limiting": {
    "status": "active",
    "redis_connected": true,
    "bypassed_requests_count": 0
  },
  "interactions": {
    "total_interactions": 350,
    "distinct_active_users": 42,
    "action_breakdown": {"like":180,"dislike":20,"watchlist":90,"view":50,"rate":10}
  },
  "recent_events": [],
  "timestamp": "2026-08-29T09:30:00+00:00"
}
```

#### Analytics overview

`GET /ai/analytics/overview`

Combines the catalog summary and operational summary for an initial dashboard load.

```bash
curl 'http://127.0.0.1:8000/ai/analytics/overview'
```

```json
{
  "catalog_summary": {
    "total_items": 6283,
    "movie_count": 3273,
    "tv_count": 3010,
    "avg_vote_average": 6.36,
    "avg_popularity": 22.31
  },
  "operational_summary": {
    "total_requests": 500,
    "status_codes": {"200":490,"422":8,"500":2},
    "route_counts": {"/ai/chat":300,"/ai/recommend/for-you":200},
    "average_latency_ms": 32.5,
    "error_rate": 0.02
  },
  "rate_limiting": {
    "status":"active",
    "redis_connected":true,
    "bypassed_requests_count":0
  },
  "interaction_summary": {
    "total_interactions":350,
    "distinct_active_users":42,
    "action_breakdown":{"like":180,"dislike":20,"watchlist":90,"view":50,"rate":10}
  },
  "generated_at":"2026-08-29T09:30:00+00:00"
}
```

## 5. Internal scripts and pipelines

Run all commands from `ft_transcendence/apps/ai` with the virtual environment installed and `ai-db` available.

| Pipeline | Command | What it does | When to run | Recorded scale/runtime evidence |
|---|---|---|---|---|
| Catalog ingestion | `cinesphere-ingest --pages 20 --persist` | Pulls movie and TV list, trending, and genre-discovery pages; fetches title details, credits, and keywords; normalizes and upserts by `(tmdb_id, content_type)`. Use repeatable `--content-type` and `--source` flags to narrow a run, and `--page` to restart at a later page. | Initial population and deliberate catalog refreshes. Requires `TMDB_API_KEY`. | Section 15 records a persisted 20-source × 20-page scale-up that led toward the current 6,283-row catalog. No wall-clock duration was recorded. |
| Text embeddings | `cinesphere-embed --batch-size 50` | Deterministically builds text documents from title, release date, overview, genres, top cast, director, and keywords; generates 384-dimensional Sentence Transformer vectors; updates only missing/outdated versions. | After ingestion adds/changes rows, or after the text embedding version/model changes. | All 6,283 current rows are recorded as embedded on CPU. No full-pass duration was recorded. |
| Poster embeddings | `cinesphere-embed-posters` | Downloads each available TMDB `w500` poster to `data/posters/{content_type}_{tmdb_id}.jpg`, lazily loads CLIP, generates a 512-dimensional vector, and records version/attempt/error state. Failed images are retryable after the repository retry interval. | After ingestion, after a poster-model version change, or to retry pending records. Run without `--limit` to finish the migration follow-up. | Section 15 records a successful real one-item download/CLIP smoke test. It does not record a full-run duration; 134 collision-affected vectors remain pending. |

Useful bounded smoke commands are:

```bash
cinesphere-ingest --content-type movie --source movie_popular --pages 1 --limit 5
cinesphere-embed --batch-size 10 --limit 10
cinesphere-embed-posters --limit 1
```

The ingestion smoke command above does not persist unless `--persist` is added. Do not put these jobs in API startup, CI, or the normal deployment pipeline.

## 6. Local development setup

### Prerequisites

- Python 3.11 or newer
- Docker with Compose v2
- A TMDB API key for ingestion
- Gemini and Groq API keys for the complete two-provider chat path

### Install and configure

From `ft_transcendence/apps/ai`:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
cp .env.example .env
```

Set the local values in `.env`:

```dotenv
TMDB_API_KEY=your_tmdb_v3_auth_key_here
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/cinesphere_ai
REDIS_URL=redis://localhost:6379/0
GEMINI_API_KEY=your_gemini_api_key_here
GROQ_API_KEY=your_groq_api_key_here
PRIMARY_LLM_PROVIDER=gemini
```

`.env` and local database/poster artifacts are local-only and must not be committed.

### Start the service

The standard local command starts PostgreSQL and Redis with Compose, then starts Uvicorn with reload:

```bash
make dev
```

Equivalent explicit commands:

```bash
docker compose up -d
PYTHONPATH=. .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Stop the infrastructure containers with:

```bash
make down
```

### Verify health

```bash
curl -i http://127.0.0.1:8000/ai/health
```

Healthy response:

```json
{
  "status": "healthy",
  "dependencies": {"database":"ok","redis":"ok"},
  "mode": "normal",
  "environment": "development"
}
```

- PostgreSQL or missing pgvector is critical and returns HTTP 503.
- Redis failure returns HTTP 200 with `status: "degraded"` and `mode: "rate_limiting_bypassed"`.
- `GET /health/live` is a process-only liveness probe and returns `{"status":"ok"}`.

Run the automated suite with:

```bash
make test
```

The current `data-ai` baseline is 90 passing unit/integration tests. Cross-service authentication and frontend integration tests remain pending until the identity mechanism is agreed.

## 7. Known limitations / open items

1. **Verified identity is a release blocker.** The backend auth handshake—trusted forwarded header versus AI-side token/JWKS verification—is not agreed or implemented. `/ai/interactions`, `/ai/recommend/for-you`, chat/conversations, and user data export/import must not be exposed beyond local testing until this is resolved.
2. **134 poster embeddings remain queued.** Run `cinesphere-embed-posters` without `--limit` to regenerate the collision-affected vectors under composite movie/TV cache names. The retry/version state is already implemented; this is a data completion task.
3. **Catalog coverage is intentionally bounded.** Ingestion is popularity/discovery biased. Query expansion and composite citations improve retrieval inside the catalog, but no retrieval method can return a title absent from the approximately 6,283-row local dataset.

The AI service does not own the backend identity implementation, frontend chart/UI implementation, or final application-process containerization. Those are explicit integration dependencies; the AI-owned APIs, catalog storage, retrieval/recommendation logic, batch scripts, and analytics aggregations are implemented.
