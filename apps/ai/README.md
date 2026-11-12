# CineBox AI Service

## 1. Overview

CineBox AI is an independent, microservice-based AI recommendation and conversational RAG engine. It owns a curated PostgreSQL catalog with `pgvector` embeddings and provides:
- **Four Recommendation Strategies**: Semantic description similarity, cast/director graph overlap, visual poster embedding similarity, and personalized hybrid recommendations.
- **Just-In-Time (JIT) Text Vectorization**: On-demand embedding fallback for external TMDB titles not pre-ingested into the local database, with cascaded popularity backfill.
- **Grounded Conversational RAG**: Streaming multi-turn movie/TV chat with automated search expansion, candidate re-ranking, and grounded source citations.
- **User Profile Taste Analytics**: Deep multi-dimensional taste profiling (archetypes, critic divergence, genre affinity, format preferences, temporal habits, and engagement funnels).
- **Catalog Analytics & Data Transfer**: Aggregated catalog trends, operational telemetry, and multi-format GDPR data export/import.

The service runs entirely containerized on Docker, supporting two deployment scales:
- **Small Catalog Seed (Default, `make up`)**: 6,284 curated titles (~15 MB compressed seed), cold-starting in ~5 seconds for rapid local development and automated CI.
- **Full Production Catalog (`make up-full`)**: 32,671 titles (19,054 movies, 13,617 TV series) with 100% text embedding coverage and 100% poster embedding coverage (32,250 / 32,250 titles with poster paths), indexed with HNSW for sub-3ms similarity search at scale.

---

## 2. Quickstart — 30-Second Cold Start

### Option A: Standard Quickstart (Small Catalog Seed — 6.3K Titles)

To run the complete AI stack with the fast-booting small baseline catalog:

```bash
# 1. From the apps/ai directory, create your environment file
cp .env.example .env

# 2. Start all services in Docker (cold starts in ~5 seconds)
make up
```

The API will be live at `http://localhost:8000`.

### Option B: Full Production Catalog Deployment (32.6K Titles)

To start the service pre-loaded with the full 32.6K title catalog and HNSW indexes:

```bash
# 1. Download the full catalog seed asset
make seed-download

# 2. Start all services using the full seed override
make up-full
```

> **Repository Access for Seed Download**:
> While the repository is private, `make seed-download` requires GitHub authentication:
> 1. **(Recommended) GitHub CLI**: Authenticate once via `gh auth login`.
> 2. **Manual Token**: Alternatively, export a personal access token: `export GITHUB_TOKEN=your_token_here`.
>
> *(Once the repository is switched to public, `make seed-download` will work automatically with no authentication required).*

### What happens automatically on first boot:
1. **Zero-Configuration Pre-Seeding**: PostgreSQL detects that `./data/pgdata` is empty and automatically restores the catalog from `data/seed/cinebox_seed.sql.gz` (or `data/seed-full/` in full mode).
2. **Pre-Baked Model Weights**: The `ai-api` container starts with `all-MiniLM-L6-v2` weights baked directly into the image. It starts in <2 seconds with zero network downloads and no Hugging Face rate limits.
3. **Healthchecks**: Services start in dependency order (`ai-db` & `redis` healthy $\to$ `ai-api` starts).

Verify the deployment:
```bash
curl -s http://localhost:8000/health/live
curl -s http://localhost:8000/ai/health
```

---

## 3. Developer Workflows

The `Makefile` wraps common Docker and development commands:

| Command | Purpose |
| :--- | :--- |
| `make up` | Start full Docker stack with small 6.3k seed (API: 8000, DB: 5432, Redis: 6379) |
| `make up-full` | Start full Docker stack with 32.6k catalog seed override |
| `make down` | Stop all Docker containers |
| `make dev` | Hybrid mode: runs DB & Redis in Docker, and starts FastAPI on host with hot-reload |
| `make build` | Rebuild the `ai-api` Docker container image |
| `make logs` | Follow live container logs from `ai-api` |
| `make test` | Run automated test suite inside Docker (172 tests total: 144 unit tests, 28 DB integration tests) |
| `make test-local` | Run tests on host Python via `.venv` |
| `make weights-calibrate` | Run the offline synthetic interaction-weight calibration experiment |
| `make bench` | Run HNSW vector search benchmark against current catalog embeddings |
| `make dump-seed` | Re-export small baseline catalog to `data/seed/cinebox_seed.sql.gz` |
| `make dump-seed-full` | Export full 32k catalog and HNSW indexes to `data/seed-full/cinebox_seed_full.sql.gz` |
| `make seed-download` | Fetch full catalog seed asset from GitHub Releases into `data/seed-full/` |
| `make shell` | Open an interactive bash shell inside the `ai-api` container |

> The offline ingestion, embedding and HNSW targets are grouped separately at the bottom of the `Makefile` and documented in [§9 Queue-Based Ingestion](#9-queue-based-ingestion--vector-pipelines). Run `make help` for the grouped list.

### Offline interaction-weight calibration

The AI service includes an offline synthetic experiment for the seven interaction-weight buckets.
It generates users from catalog embeddings, simulates profile and future periods, and compares
production, learned and uniform weights on **unseen** candidates with `Recall@10` and `NDCG@10`.
The experiment writes canonical JSONL data and a versioned artifact under the Git-ignored
`data/weight_calibration/` directory. It is not part of the API runtime and does not change
production scoring.

```bash
# From apps/ai, with the AI database running
make weights-calibrate
# Or run a five-seed sweep with confidence intervals
PYTHONPATH=. .venv/bin/python -m tools.weight_calibration.cli --seeds 42,43,44,45,46
```

See [`tools/weight_calibration/README.md`](tools/weight_calibration/README.md) for the data
contract, coefficient mapping, sign validation and the future real-data requirements.

---

## 4. Architecture & Service Topology

CineBox supports two calling architectures: the **Current Gateway Architecture** (used by the web frontend and mobile clients) and the **Direct Microservice Architecture** (used for isolated local AI service development and testing).

### A. Current System Architecture (Frontend Integration via Django Gateway)

In the complete application stack, frontend clients (Next.js / Browser) **never** call the internal FastAPI service directly on port 8000. Instead, all client requests pass through the **Django API Gateway** at `/api/v1/ai/...`.

```text
┌───────────────────────────┐
│ Next.js Frontend Client   │
│ (http://localhost:3000)   │
└─────────────┬─────────────┘
              │ 1. HTTP + Standard User Bearer JWT (Authorization: Bearer <token>)
              ▼
┌───────────────────────────┐
│ Django API Gateway        │  • Validates frontend user JWT / Session
│ (:8000 /api/v1/ai/...)    │  • Mints short-lived internal JWT (X-Internal-Auth)
└─────────────┬─────────────┘  • Relays live SSE token stream for /chat/
              │                • Proxies recommendations, analytics & interactions
              │ 2. Internal HTTP + X-Internal-Auth (HS256)
              ▼
┌───────────────────────────┐
│ FastAPI AI Service        │  ai-api (Python 3.11, CPU SentenceTransformers)
│ (:8000 /ai/...)           │  Vector search, RAG chat, taste profile synthesis
└───────┬───────────┬───────┘
        │           │
        ▼           ▼
   ┌─────────┐ ┌─────────┐
   │  ai-db  │ │  redis  │
   └─────────┘ └─────────┘
  PostgreSQL 16   Redis 7
   + pgvector    Rate limits
```

**Key Frontend Advantages:**
- **Single Host & Auth**: Frontend talks only to the Django backend (`/api/v1/...`).
- **Zero Secrets**: Frontend never touches `AI_SERVICE_SECRET` or mints internal tokens.
- **Streaming Relay**: Chat queries stream token-by-token via Server-Sent Events (SSE) seamlessly through Django.

### B. Direct Microservice Architecture (Isolated AI Dev & Standalone Testing)

Used during isolated AI service development, unit/integration testing, and service-to-service automation:

```text
┌───────────────────────────┐
│ Developer / Test Runner   │
│ (curl / pytest / Postman) │
└─────────────┬─────────────┘
              │ Direct HTTP + X-Internal-Auth: <token>
              ▼
┌───────────────────────────┐
│ FastAPI AI Service        │  ai-api (:8000 /ai/...)
└───────┬───────────┬───────┘
        │           │
        ▼           ▼
   ┌─────────┐ ┌─────────┐
   │  ai-db  │ │  redis  │
   └─────────┘ └─────────┘
```

| Container | Image | Port | Description |
| :--- | :--- | :--- | :--- |
| `ai-api` | Built via `Dockerfile` | `8000:8000` | FastAPI application running under Uvicorn |
| `ai-db` | `pgvector/pgvector:pg16` | `5432:5432` | Catalog items, 384-d text & 512-d poster vectors, interactions, conversations |
| `redis` | `redis:alpine` | `6379:6379` | Token-bucket rate limiting for chat and operational metrics |

---

## 5. Configuration Reference

Configuration is loaded from `.env` or system environment variables:

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `DATABASE_URL` | `postgresql://postgres:postgres@ai-db:5432/cinebox_ai` | PostgreSQL connection string |
| `REDIS_URL` | `redis://redis:6379/0` | Redis connection for rate limiting |
| `AI_SERVICE_SECRET` | `cinebox-dev-secret-key-32chars-min-len` | Shared symmetric secret for internal JWT authentication |
| `PRIMARY_LLM_PROVIDER` | `gemini` | Primary LLM provider (`gemini` or `groq`) |
| `GEMINI_API_KEY` | - | Google Gemini API key for conversational RAG |
| `GROQ_API_KEY` | - | Groq API key for vendor-redundant chat fallback |
| `TMDB_API_KEY` | - | Optional TMDB key (only needed for manual catalog scraping jobs) |
| `HNSW_EF_SEARCH` | `100` | Connection-level HNSW search accuracy knob (`hnsw.ef_search`) |
| `HNSW_ITERATIVE_SCAN` | `relaxed_order` | pgvector 0.8+ iterative scan mode for post-filtered vector queries |

---

## 6. Authentication & Security Contract

### Calling Convention 1: Current Architecture (Frontend via Django Gateway)

Web and mobile clients authenticate against the Django API using standard user credentials:
- **Header**: `Authorization: Bearer <user_access_token>`
- **No Shared Secret on Frontend**: Frontend code **never** manages `AI_SERVICE_SECRET`.
- **Automatic Identity Translation**: The Django gateway extracts `request.user.id`, verifies permissions, mints an internal HS256 JWT, injects `X-Internal-Auth`, and forwards the call.
- **Unauthenticated Handling**: Protected endpoints return `401 Unauthorized` (`{"detail": "Authentication required for this AI endpoint"}`) when called without a valid user token. Public endpoints do not require an authorization header.

### Calling Convention 2: Direct Architecture (Internal AI Microservice)

Direct calls to the containerized FastAPI service (`http://localhost:8000/ai/...`) require the internal JWT header:
- **Header**: `X-Internal-Auth: <internal_jwt>`
- **Algorithm**: HS256 signed with `AI_SERVICE_SECRET`.
- **Claims**:
  - `sub`: User UUID or string identifier (e.g. `"550e8400-e29b-41d4-a716-446655440000"`).
  - `iss`: `"cinebox-backend"`.
  - `exp`: UNIX expiration timestamp (e.g. +60 seconds).
- **Public vs Protected Routes**:
  - **Protected** (`401 Unauthorized` without token): `/ai/analytics/users/me`, `/ai/recommend/for-you`, `/ai/chat`, `/ai/interactions`, `/ai/data/export`, `/ai/data/import`.
  - **Public** (no auth required): `/ai/recommend/by-description`, `/ai/recommend/by-cast`, `/ai/recommend/by-covers`, `/ai/analytics/catalog`, `/ai/analytics/catalog/export`, `/ai/analytics/operations`, `/ai/analytics/overview`, `/ai/health`, `/health/live`.

---

## 7. Endpoint Quick Reference (Side-by-Side Comparison)

| Category | Endpoint Name | Method | Gateway Route (Current Frontend Architecture) | Direct Route (Isolated AI Microservice) | Auth Required |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **User Analytics** | Personal Taste Profile | `GET` | `/api/v1/ai/analytics/users/me/` | `/ai/analytics/users/me` | Bearer (User) / Internal JWT |
| **Conversational RAG**| Streaming Chat (SSE) | `POST` | `/api/v1/ai/chat/` | `/ai/chat` | Bearer (User) / Internal JWT |
| **Recommendations** | Personalized For-You | `GET` | `/api/v1/ai/recommend/for-you/` | `/ai/recommend/for-you` | Bearer (User) / Internal JWT |
| | By Description Similarity | `POST` | `/api/v1/ai/recommend/by-description/` | `/ai/recommend/by-description` | Public |
| | By Cast & Crew Overlap | `POST` | `/api/v1/ai/recommend/by-cast/` | `/ai/recommend/by-cast` | Public |
| | By Cover Art Vectors | `POST` | `/api/v1/ai/recommend/by-covers/` | `/ai/recommend/by-covers` | Public |
| **Catalog Analytics** | Catalog Trends & Stats | `GET` | `/api/v1/ai/analytics/catalog/` | `/ai/analytics/catalog` | Public |
| | Export Catalog CSV/JSON | `GET` | `/api/v1/ai/analytics/catalog/export/` | `/ai/analytics/catalog/export` | Public |
| | Operational Telemetry | `GET` | `/api/v1/ai/analytics/operations/` | `/ai/analytics/operations` | Public |
| | Dashboard Overview | `GET` | `/api/v1/ai/analytics/overview/` | `/ai/analytics/overview` | Public |
| **Interactions** | Ingest Activity Signal | `POST` | `/api/v1/ai/interactions/` | `/ai/interactions` | Bearer (User) / Internal JWT |
| **Data Transfer** | Export User History | `GET` | `/api/v1/ai/data/export/` | `/ai/data/export` | Bearer (User) / Internal JWT |
| | Import User History | `POST` | `/api/v1/ai/data/import/` | `/ai/data/import` | Bearer (User) / Internal JWT |
| **Health** | System & Dependency Health| `GET` | `/api/v1/ai/health/` | `/ai/health` | Public |
| | Container Liveness Probe | `GET` | — | `/health/live` | Public |

---

## 8. Dual API Integration Guide

### 8.1 User Profile Taste Analytics

Synthesizes multi-dimensional taste profile metrics for the authenticated user: rule-based persona archetype, critic divergence against catalog consensus, top genre affinities, rating distribution histogram, release decade breakdown, format preference donut (movie vs TV), temporal viewing habits, and engagement funnel metrics.

#### Current Architecture (Frontend via Django Gateway)
- **URL**: `GET /api/v1/ai/analytics/users/me/`
- **Headers**: `Authorization: Bearer <user_access_token>`

```bash
curl -X GET 'http://localhost:8000/api/v1/ai/analytics/users/me/' \
  -H 'Authorization: Bearer YOUR_FRONTEND_USER_TOKEN'
```

**Frontend JavaScript / TypeScript Example:**
```typescript
export async function fetchUserTasteProfile(userAccessToken: string) {
  const res = await fetch('/api/v1/ai/analytics/users/me/', {
    headers: {
      'Authorization': `Bearer ${userAccessToken}`,
      'Accept': 'application/json',
    },
  });
  if (!res.ok) throw new Error(`Analytics request failed: ${res.status}`);
  return await res.json();
}
```

#### Direct Architecture (Internal AI Microservice)
- **URL**: `GET http://127.0.0.1:8000/ai/analytics/users/me`
- **Headers**: `X-Internal-Auth: <internal_hmac_jwt>`

```bash
curl -X GET 'http://127.0.0.1:8000/ai/analytics/users/me' \
  -H "X-Internal-Auth: $(python3 -c 'import jwt, time; print(jwt.encode({\"sub\":\"demo_user\",\"iss\":\"cinebox-backend\",\"exp\":int(time.time())+60}, \"cinebox-dev-secret-key-32chars-min-len\", algorithm=\"HS256\"))')"
```

#### Expected Response JSON
```json
{
  "user_id": "550e8400-e29b-41d4-a716-446655440000",
  "taste_persona": "Sci-Fi Visionary",
  "top_genre": "Science Fiction",
  "critic_profile": {
    "rated_titles_count": 8,
    "user_average": 9.25,
    "catalog_average": 7.42,
    "divergence_delta": 1.83,
    "critic_persona": "Generous Enthusiast"
  },
  "content_type_breakdown": {
    "total_items": 16,
    "movie": { "count": 14, "percentage": 87.5 },
    "tv": { "count": 2, "percentage": 12.5 },
    "preferred_type": "movie"
  },
  "temporal_patterns": {
    "total_events": 16,
    "peak_time_of_day": "Night Owl",
    "peak_day_of_week": "Friday",
    "time_of_day_breakdown": {
      "morning": { "count": 1, "percentage": 6.2 },
      "afternoon": { "count": 2, "percentage": 12.5 },
      "evening": { "count": 3, "percentage": 18.8 },
      "night": { "count": 10, "percentage": 62.5 }
    },
    "day_of_week_breakdown": {
      "Friday": 9,
      "Saturday": 7
    }
  },
  "engagement_metrics": {
    "discovery_ratio": 4.5,
    "watchlist_retention_rate": 100.0,
    "sentiment_approval_rate": 93.3,
    "rating_completion_rate": 66.7
  },
  "activity_summary": {
    "total_events": 16,
    "unique_titles": 12,
    "total_views": 12,
    "total_likes": 14,
    "total_dislikes": 1,
    "total_ratings": 8,
    "total_watchlist": 6,
    "total_searches": 2,
    "total_watchlist_removed": 0,
    "average_rating": 9.25,
    "action_breakdown": {
      "view": 12,
      "like": 14,
      "rate": 8,
      "watchlist": 6,
      "search_query": 2
    }
  },
  "genre_affinity": [
    { "genre_id": 878, "genre_name": "Science Fiction", "affinity_score": 42.0, "share_percentage": 58.3 },
    { "genre_id": 12, "genre_name": "Adventure", "affinity_score": 18.5, "share_percentage": 25.7 }
  ],
  "rating_distribution": [
    { "rating_bucket": 10, "count": 5, "percentage": 62.5 },
    { "rating_bucket": 8, "count": 3, "percentage": 37.5 }
  ],
  "decade_breakdown": [
    { "decade": "2010s", "count": 10, "percentage": 71.4 },
    { "decade": "1990s", "count": 4, "percentage": 28.6 }
  ],
  "generated_at": "2026-09-15T02:00:00.000000+00:00"
}
```

#### Frontend Dashboard Field Mapping
| Response Field | Frontend Component / Visualization | Interpretation & Rules |
| :--- | :--- | :--- |
| `taste_persona` | Persona Header Badge | High-level archetype (*Sci-Fi Visionary*, *Dramatic Cinephile*, *Curious Newcomer*). |
| `critic_profile.divergence_delta` | Critic Meter ($\Delta$) | $\Delta = \text{user\_avg} - \text{catalog\_avg}$. Positive = ratings higher than consensus; negative = tougher critic. |
| `critic_profile.critic_persona` | Critic Persona Badge | *Generous Enthusiast* ($\ge +1.0$), *Optimistic Viewer* ($+0.3$ to $+1.0$), *Selective Critic* ($-1.0$ to $-0.3$), *Tough Critic* ($< -1.0$), *Balanced Reviewer*, or *Unrated Explorer*. |
| `content_type_breakdown` | Format Donut Chart | Movie vs TV ratio and `preferred_type` (`movie`, `tv`, `balanced`, or `null`). |
| `temporal_patterns` | Viewing Habits Bar Chart | Highlights `peak_time_of_day` (*Morning*, *Afternoon*, *Prime-Time*, or *Night Owl*). |
| `engagement_metrics` | Funnel KPI Cards | `discovery_ratio` (views per search), `watchlist_retention_rate` (%), `sentiment_approval_rate` (%), `rating_completion_rate` (%). |
| `genre_affinity` | Genre Affinity Bar Chart | Ranked array of genres with share percentages summing to 100%. |
| `rating_distribution` | Ratings Histogram | Granular 0–10 score buckets. |
| `decade_breakdown` | Cinema Era Timeline | Release decade distribution (e.g. `2010s`, `1990s`). |

> **Cold-Start Safe**: For users with 0 events, all distributions return empty arrays `[]`, `preferred_type` is `null`, and personas gracefully default to `"Curious Newcomer"` and `"Unrated Explorer"` with zero errors.

---

### 8.2 Conversational RAG Chat

Streams a grounded conversational movie/TV recommendation answer token-by-token using Server-Sent Events (SSE). Automatically extracts keywords, reformulates multi-turn context (last 4 turns), performs vector similarity retrieval, re-ranks 15 candidates, and streams citation sources alongside model response tokens.

#### Current Architecture (Frontend via Django Gateway)
- **URL**: `POST /api/v1/ai/chat/`
- **Headers**:
  - `Content-Type: application/json`
  - `Authorization: Bearer <user_access_token>`
- **Body**:
  ```json
  {
    "message": "Recommend mind-bending science fiction about dreams",
    "conversation_id": "optional-uuid-to-continue-conversation"
  }
  ```
*(Note: In the current gateway architecture, `user_id` is automatically populated from your authentication token).*

```bash
curl -N -X POST 'http://localhost:8000/api/v1/ai/chat/' \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer YOUR_FRONTEND_USER_TOKEN' \
  -d '{"message":"Recommend mind-bending science fiction about dreams"}'
```

#### Direct Architecture (Internal AI Microservice)
- **URL**: `POST http://127.0.0.1:8000/ai/chat`
- **Headers**:
  - `Content-Type: application/json`
  - `X-Internal-Auth: <internal_hmac_jwt>`
- **Body**: Requires explicit `user_id`:
  ```json
  {
    "user_id": "550e8400-e29b-41d4-a716-446655440000",
    "message": "Recommend mind-bending science fiction about dreams",
    "conversation_id": null
  }
  ```

```bash
curl -N -X POST 'http://127.0.0.1:8000/ai/chat' \
  -H 'Content-Type: application/json' \
  -H "X-Internal-Auth: $(python3 -c 'import jwt, time; print(jwt.encode({\"sub\":\"demo_user\",\"iss\":\"cinebox-backend\",\"exp\":int(time.time())+60}, \"cinebox-dev-secret-key-32chars-min-len\", algorithm=\"HS256\"))')" \
  -d '{"user_id":"demo_user","message":"Recommend mind-bending science fiction about dreams"}'
```

#### SSE Stream Protocol
```text
event: conversation_id
data: {"conversation_id":"7a9a51f8-3634-4a56-a73a-b3e5227a9826"}

event: sources
data: [{"tmdb_id":4977,"content_type":"movie","title":"Paprika"},{"tmdb_id":27205,"content_type":"movie","title":"Inception"}]

event: message
data: {"token":"Paprika "}

event: message
data: {"token":"and Inception explore "}

event: message
data: {"token":"layered realities of subconscious dreams..."}
```

---

### 8.3 Recommendations

#### 8.3.1 Personalized Hybrid Recommendations ("For You")

Returns popular fallback, content-based, or hybrid recommendations dynamically synthesized from the user's interaction history.

- **Current Gateway Route**: `GET /api/v1/ai/recommend/for-you/?limit=10&offset=0` (Auth: Bearer JWT)
- **Direct Microservice Route**: `GET /ai/recommend/for-you?user_id=<uuid>&limit=10&offset=0` (Auth: `X-Internal-Auth`)

```bash
# Current Architecture (Frontend)
curl 'http://localhost:8000/api/v1/ai/recommend/for-you/?limit=10' \
  -H 'Authorization: Bearer YOUR_FRONTEND_USER_TOKEN'

# Direct Architecture
curl 'http://127.0.0.1:8000/ai/recommend/for-you?user_id=550e8400-e29b-41d4-a716-446655440000&limit=10' \
  -H "X-Internal-Auth: <token>"
```

**Response JSON:**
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
*`source` can be `popular-fallback`, `content-based`, or `hybrid`.*
*`reason` describes the interaction that seeded the recommendation: `Because you liked X`, `Because you rated X 8.5`, `Because X is on your watchlist`, or `Because you viewed X`.*

#### 8.3.2 Similar by Description (Semantic Text Similarity)

Finds catalog items semantically similar to a seed item's overview and genres using text embeddings. Excludes the seed item.
- **Current Gateway Route**: `POST /api/v1/ai/recommend/by-description/` (Public)
- **Direct Microservice Route**: `POST /ai/recommend/by-description` (Public)

```bash
# Current Architecture (Frontend)
curl -X POST 'http://localhost:8000/api/v1/ai/recommend/by-description/?limit=5' \
  -H 'Content-Type: application/json' \
  -d '{"tmdb_id":27205,"content_type":"movie"}'

# Direct Architecture
curl -X POST 'http://127.0.0.1:8000/ai/recommend/by-description?limit=5' \
  -H 'Content-Type: application/json' \
  -d '{"tmdb_id":27205,"content_type":"movie"}'
```

**Response JSON:**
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

#### 8.3.3 Similar by Cast and Director

Ranks titles sharing directors and primary cast members with the seed title. Directors carry higher ranking weight.
- **Current Gateway Route**: `POST /api/v1/ai/recommend/by-cast/` (Public)
- **Direct Microservice Route**: `POST /ai/recommend/by-cast` (Public)

```bash
# Current Architecture (Frontend)
curl -X POST 'http://localhost:8000/api/v1/ai/recommend/by-cast/?limit=5' \
  -H 'Content-Type: application/json' \
  -d '{"tmdb_id":27205,"content_type":"movie"}'

# Direct Architecture
curl -X POST 'http://127.0.0.1:8000/ai/recommend/by-cast?limit=5' \
  -H 'Content-Type: application/json' \
  -d '{"tmdb_id":27205,"content_type":"movie"}'
```

**Response JSON:**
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

#### 8.3.4 Visual Cover Art Style Similarity

Takes **1 to 3** distinct catalog anchor titles (for single-item visual lookalikes or 2–3 item aesthetic mood boards), computes their centroid 512-d CLIP poster vector in pgvector, and finds closest visually styled catalog covers. Excludes the seed items.
- **Current Gateway Route**: `POST /api/v1/ai/recommend/by-covers/` (Public)
- **Direct Microservice Route**: `POST /ai/recommend/by-covers` (Public)

```bash
# Current Architecture (Frontend)
curl -X POST 'http://localhost:8000/api/v1/ai/recommend/by-covers/?limit=5' \
  -H 'Content-Type: application/json' \
  -d '{
    "items": [
      {"tmdb_id":27205,"content_type":"movie"},
      {"tmdb_id":603,"content_type":"movie"},
      {"tmdb_id":157336,"content_type":"movie"}
    ]
  }'

# Direct Architecture
curl -X POST 'http://127.0.0.1:8000/ai/recommend/by-covers?limit=5' \
  -H 'Content-Type: application/json' \
  -d '{"items":[{"tmdb_id":27205,"content_type":"movie"},{"tmdb_id":603,"content_type":"movie"},{"tmdb_id":157336,"content_type":"movie"}]}'
```

#### 8.3.5 Just-In-Time (JIT) On-Demand Ingestion & Fallbacks

For titles missing from our catalog (or partially ingested without credits/posters), CineBox uses on-the-fly resolution:

1. **Cast & Crew (`/by-cast`) Synchronous JIT**:
   - Single TMDB query using `append_to_response=credits,keywords` via persistent HTTP client.
   - Text document formulation & 384-d semantic embedding generation.
   - Idempotent `insert_jit_full_item` with `COALESCE` updates and non-destructive child row insertion (`catalog_item_people`, `genres`, `keywords`).
   - If TMDB is unavailable, falls back gracefully to genre-popular or popularity backfills.

2. **Visual Covers (`/by-covers`) Time-Boxed JIT & CLIP Protection**:
   - **Cold Start Protection**: Loading the `clip-ViT-B-32` vision model consumes ~600 MB of RAM and ~3.0s cold-start latency. In the synchronous request path, the vision model is **never loaded if cold**.
   - **Deferred Background Tasks**: If CLIP is cold or an item's poster is missing, the request returns the existing centroid or popularity fallback immediately, while scheduling poster download and visual embedding generation via FastAPI `BackgroundTasks`. The background worker uses an independent database connection lifecycle and in-flight deduplication.
   - **Warm Latency Budget**: When the vision model is warm, synchronous poster download is bounded by `jit_poster_download_timeout_s` (0.8s) within an overall request budget of `jit_covers_budget_s` (1.5s).

3. **JIT Configuration Knobs**:

| Environment Variable | Default | Purpose & Trade-offs |
| :--- | :---: | :--- |
| `JIT_POSTER_DOWNLOAD_TIMEOUT_S` | `0.8` | Timeout (seconds) for synchronous poster downloads when vision model is warm. |
| `JIT_COVERS_BUDGET_S` | `1.5` | Strict overall time budget (seconds) allocated for JIT cover resolution before falling back. |
| `JIT_WARMUP_VISION_MODEL_ON_STARTUP` | `false` | When `false`, saves ~600 MB RAM at boot; when `true`, preloads CLIP during startup to avoid first-request deferred jobs. |
| `JIT_RATE_LIMIT_PER_MINUTE` | `30` | Per-client IP rate limit enforced across JIT recommendation endpoints via Redis fixed window. |

---

### 8.4 Catalog & Operational Analytics

Used to render platform-wide analytics, data distributions, and operational dashboards. All catalog analytics endpoints are public.

#### 8.4.1 Catalog Analytics Summary & Trends
- **Current Gateway Route**: `GET /api/v1/ai/analytics/catalog/?content_type=movie&start_year=2000&end_year=2024&min_votes=50`
- **Direct Microservice Route**: `GET /ai/analytics/catalog?content_type=movie&start_year=2000&end_year=2024&min_votes=50`

```bash
curl 'http://localhost:8000/api/v1/ai/analytics/catalog/?content_type=movie&min_votes=50'
```

**Response JSON:**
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
    { "genre_id": 28, "genre_name": "Action", "count": 514, "avg_rating": 6.83 }
  ],
  "release_year_trends": [
    { "year": 2021, "count": 120, "avg_rating": 7.15, "avg_popularity": 18.2 }
  ],
  "popularity_leaders": [
    {
      "tmdb_id": 634649,
      "content_type": "movie",
      "title": "Spider-Man: No Way Home",
      "popularity": 596.31,
      "vote_average": 7.94,
      "poster_path": "/1g0dhYtq4irTY1GPXvft6k4YLjm.jpg"
    }
  ]
}
```

#### 8.4.2 Export Catalog Dataset (CSV / JSON)
- **Current Gateway Route**: `GET /api/v1/ai/analytics/catalog/export/?format=csv`
- **Direct Microservice Route**: `GET /ai/analytics/catalog/export?format=csv`

```bash
curl -OJ 'http://localhost:8000/api/v1/ai/analytics/catalog/export/?format=csv&content_type=movie'
```

#### 8.4.3 Operational Telemetry
- **Current Gateway Route**: `GET /api/v1/ai/analytics/operations/`
- **Direct Microservice Route**: `GET /ai/analytics/operations`

```bash
curl 'http://localhost:8000/api/v1/ai/analytics/operations/'
```

**Response JSON:**
```json
{
  "telemetry": {
    "total_requests": 500,
    "status_codes": { "200": 490, "422": 8, "500": 2 },
    "route_counts": { "/ai/chat": 300, "/ai/recommend/for-you": 200 },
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
    "action_breakdown": { "like": 180, "dislike": 20, "watchlist": 90, "view": 50, "rate": 10 }
  },
  "timestamp": "2026-09-15T02:00:00+00:00"
}
```

#### 8.4.4 High-Level Overview
Combines catalog summary and operational health into a single payload for initial dashboard page loads.
- **Current Gateway Route**: `GET /api/v1/ai/analytics/overview/`
- **Direct Microservice Route**: `GET /ai/analytics/overview`

```bash
curl 'http://localhost:8000/api/v1/ai/analytics/overview/'
```

---

### 8.5 Interactions & Activity Signals

CineBox records user behavior signals to power personalized recommendations and taste analytics.

> **Frontend Best Practice**: In the CineBox full-stack architecture, frontend components interact with normal Django entity endpoints (e.g. creating/editing reviews, toggling watchlist items, searching media, liking comments). Django automatically records these into its **Activity Outbox** table and asynchronously delivers them to the AI service. Direct interaction posting via the AI gateway is also supported for explicit custom events.

- **Current Gateway Route**: `POST /api/v1/ai/interactions/` (Auth: Bearer JWT)
- **Direct Microservice Route**: `POST /ai/interactions` (Auth: `X-Internal-Auth`)

```bash
# Current Architecture (Frontend)
curl -X POST 'http://localhost:8000/api/v1/ai/interactions/' \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer YOUR_FRONTEND_USER_TOKEN' \
  -d '{
    "tmdb_id": 27205,
    "content_type": "movie",
    "action": "rate",
    "rating_value": 9.0
  }'

# Direct Architecture
curl -X POST 'http://127.0.0.1:8000/ai/interactions' \
  -H 'Content-Type: application/json' \
  -H "X-Internal-Auth: <token>" \
  -d '{"user_id":"550e8400-e29b-41d4-a716-446655440000","tmdb_id":27205,"content_type":"movie","action":"rate","rating_value":9.0}'
```

#### Action Vocabulary & Weighting Matrix
| Action Name | Weight / Scoring | Requires `rating_value` | Impact on Recommendations |
| :--- | :---: | :---: | :--- |
| `like` | `+3.0` | No | Boosts genre and text profile affinity |
| `watchlist` | `+2.0` | No | Moderate interest boost |
| `view` | `+1.0` | No | Base consumption signal |
| `rate` | `+3.0` ($\ge 7$), `+1.0` ($5-6.9$), `-3.0` ($< 5$) | **Yes** (0.0 to 10.0) | Granular user sentiment |
| `dislike` | `-3.0` | No | Penalty to similar items |
| `search_query` | `0.0` (Isolated) | No | Pure analytics (discovery ratio), excluded from recs |
| `removed_watchlist` | `0.0` (Isolated) | No | Pure analytics (watchlist retention) |
| `liked_review` / `downvote_comment` | `0.0` (Isolated) | No | Pure social sentiment analytics |
| `edit_review` / `delete_review` | `0.0` (Isolated) | No | Review lifecycle tracking |

---

### 8.6 GDPR User Data Transfer

Permits users to export or restore their personal AI interactions and conversational history.

#### 8.6.1 Export User History
- **Current Gateway Route**: `GET /api/v1/ai/data/export/?data_type=all&format=json` (Auth: Bearer JWT)
- **Direct Microservice Route**: `GET /ai/data/export?user_id=<uuid>&data_type=all&format=json` (Auth: `X-Internal-Auth`)

```bash
# Current Architecture (Frontend)
curl -OJ 'http://localhost:8000/api/v1/ai/data/export/?data_type=all&format=json' \
  -H 'Authorization: Bearer YOUR_FRONTEND_USER_TOKEN'
```

#### 8.6.2 Import User History
- **Current Gateway Route**: `POST /api/v1/ai/data/import/?format=json` (Auth: Bearer JWT)
- **Direct Microservice Route**: `POST /ai/data/import?format=json` (Auth: `X-Internal-Auth`)

```bash
curl -X POST 'http://localhost:8000/api/v1/ai/data/import/?format=json' \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer YOUR_FRONTEND_USER_TOKEN' \
  -d '{
    "interactions": [
      { "tmdb_id": 27205, "content_type": "movie", "action": "rate", "rating_value": 9.5 }
    ]
  }'
```

---

### 8.7 System Health & Orchestration Probes

#### Service Health
- **Current Gateway Route**: `GET /api/v1/ai/health/` (Public)
- **Direct Microservice Route**: `GET /ai/health` (Public)

```bash
curl -s http://localhost:8000/api/v1/ai/health/
```

**Response JSON:**
```json
{
  "status": "healthy",
  "dependencies": {
    "database": "ok",
    "redis": "ok"
  },
  "mode": "normal",
  "environment": "development"
}
```
- HTTP 200: all systems operational.
- HTTP 503: database or pgvector extension unavailable.
- HTTP 200 (`status: "degraded"`): Redis offline, rate limiting gracefully bypassed.

#### Orchestrator Liveness Probe
- **Direct Microservice Route**: `GET /health/live` (Public)

Returns `{"status": "ok"}`. Used by Kubernetes / Docker Compose healthchecks.

---

## 9. Queue-Based Ingestion & Vector Pipelines

CineBox features high-throughput ingestion and embedding pipelines designed to scale the catalog from 6K to 30K+ titles reliably.

```text
┌────────────────────────┐      ┌────────────────────────┐      ┌────────────────────────┐
│  TMDB Daily Exports    │ ───> │ Ingest Queue Table     │ ───> │ Ingest Pipeline Worker │
│  (Filtered & Ranked)   │      │ (pg: ingest_queue)     │      │ (append_to_response)   │
└────────────────────────┘      └────────────────────────┘      └───────────┬────────────┘
                                                                            │
                                                                            ▼
┌────────────────────────┐      ┌────────────────────────┐      ┌────────────────────────┐
│   HNSW Index Rebuild   │ <─── │ Poster CLIP Embedder   │ <─── │ Text Dense Embedder    │
│  (ef_construction=128) │      │ (512-d visual vectors) │      │ (384-d semantic norm)  │
└────────────────────────┘      └────────────────────────┘      └────────────────────────┘
```

| Pipeline Component | CLI Command | Description |
| :--- | :--- | :--- |
| **ID Queue Builder** | `python scripts/build_id_queue.py` | Streams TMDB daily movie/TV export archives, discards adult/existing titles, ranks by popularity, and populates `ingest_queue`. No API key required. |
| **Queue Ingestion Worker**| `python scripts/run_ingest.py --queue` | Semaphore-bounded worker (concurrency 12) consuming `ingest_queue` with single-request `append_to_response=credits,keywords`, cast truncation (top 15), quality gates (overview $\ge 20$ chars), and graceful SIGINT cleanup. |
| **Text Embedding Pipeline**| `python scripts/run_embeddings.py` | Generates normalized 384-dimensional semantic vectors (`all-MiniLM-L6-v2`) in batches with bulk relation pre-loading and throughput metrics. |
| **Poster Embedding Pipeline**| `python scripts/run_poster_embeddings.py` | Concurrently downloads `w342` posters and generates 512-dimensional normalized visual vectors via `CLIP ViT-B-32`. |
| **HNSW Index Rebuild** | `migrations/004_rebuild_hnsw_after_bulk.sql` | Recreates HNSW indexes post-bulk load with `m = 16, ef_construction = 128` and parallel maintenance memory. |

### Offline Pipeline Targets

The offline catalog-build commands live at the bottom of the `Makefile` under **Offline catalog build**; they are separate from the online `up`/`dev` targets.

| Target | Underlying command | Purpose |
| :--- | :--- | :--- |
| `make db-up` | `docker compose up -d ai-db redis` | Start only the database and Redis and wait for health |
| `make db-down` | `docker compose stop ai-db redis` | Stop only the database and Redis |
| `make db-init` | `scripts/init_db.py` | Create catalog and `ingest_queue` schemas |
| `make db-shell` | `psql` in `ai-db` | Inspect the AI database |
| `make queue-build` | `scripts/build_id_queue.py` | Build `ingest_queue` from TMDB daily exports |
| `make queue-status` | `psql` count by status | Show pending/in-progress/done/failed queue counts |
| `make ingest` | `scripts/run_ingest.py --queue` | Drain the queue through the TMDB ingestion worker |
| `make embed-text` | `scripts/run_embeddings.py` | Generate 384-d text embeddings |
| `make embed-posters` | `scripts/run_poster_embeddings.py` | Download posters and generate 512-d CLIP embeddings |
| `make embed-all` | text + poster targets | Run both embedding pipelines in order |
| `make hnsw-drop` | `migrations/003_drop_hnsw_for_bulk_load.sql` | Drop HNSW indexes before bulk ingestion |
| `make hnsw-rebuild` | `migrations/004_rebuild_hnsw_after_bulk.sql` | Rebuild HNSW indexes after embedding |
| `make catalog-stats` | `psql` catalog queries | Show item counts, vector coverage and HNSW indexes |
| `make pipeline-status` | queue + catalog queries | Show queue and embedding status together |
| `make crawl` | `scripts/run_ingest.py --persist` | Legacy non-queue source crawl |
| `make offline-build` | ordered sequence below | Full offline rebuild; requires `CONFIRM=1` |
| `make offline-smoke-test` | small end-to-end sequence | 10-title pipeline in a separate database |
| `make freeze-seed` | stats + `dump-seed` | Export the small seed after a build |
| `make freeze-full` | stats + `dump-seed-full` | Export the full seed after a build |

Recommended full rebuild:

```bash
make offline-build CONFIRM=1 QUEUE_MOVIES=16000 QUEUE_TV=12000
```

It runs `db-up -> db-init -> hnsw-drop -> queue-build -> ingest -> embed-all -> hnsw-rebuild -> catalog-stats`.

### Offline Smoke Test

For a reproducible demonstration without touching the main catalog:

```bash
make offline-smoke-test
```

The target starts the database, **drops and recreates only `cinebox_ai_test_pipeline`**, then runs queue build (10 movies / 5 TV), ingestion (10 items), text and poster embeddings (10 each), HNSW rebuild, and final status. The main `cinebox_ai` catalog is untouched.

The smoke database is kept after the run for inspection:

```bash
make pipeline-status DB_NAME=cinebox_ai_test_pipeline
```

The next smoke run resets it again. The first queue build downloads the TMDB daily export files, so allow a little time on a cold run. Override the sample size with `SMOKE_QUEUE_MOVIES`, `SMOKE_QUEUE_TV`, `SMOKE_INGEST_LIMIT`, `SMOKE_EMBED_LIMIT`, `SMOKE_POSTER_LIMIT`, or the database name with `SMOKE_DB`.

Useful partial runs:

```bash
make queue-build QUEUE_DATE=10_01_2026 QUEUE_DRY_RUN=1
make ingest INGEST_LIMIT=500
make embed-text EMBED_LIMIT=1000
make embed-posters POSTER_LIMIT=500 POSTER_CONCURRENCY=8
make pipeline-status
```

---

## 10. HNSW Vector Search Architecture & Benchmarks (32.6K Catalog)

The catalog uses PostgreSQL `pgvector` HNSW indexes with cosine distance (`vector_cosine_ops`) for high-dimensional vector search.

### Index Configurations
- **Text Vectors (`idx_catalog_text_hnsw`)**: 384 dimensions, `m = 16`, `ef_construction = 128`.
- **Poster Vectors (`idx_catalog_poster_hnsw`)**: 512 dimensions, `m = 16`, `ef_construction = 128`.
- **Runtime Search Tuning**: Connections default to `hnsw.ef_search = 100` and `hnsw.iterative_scan = 'relaxed_order'` (pgvector 0.8+).

### Empirical Performance Summary (32,671 Catalog Items)

| Search Modality | Exact Scan (p50) | HNSW p50 (`ef_search=100`) | HNSW Speedup | Recall@10 | Index Size |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Text Embedding** (384-d) | 88.25 ms | **2.01 ms** | **43.9x** | 0.994 | 64 MB |
| **Poster Embedding** (512-d) | 96.87 ms | **1.88 ms** | **51.5x** | 0.998 | 84 MB |
| **Filtered Search** (`movie`) | 56.95 ms | **2.30 ms** | **24.8x** | 0.987 | — |

*Benchmark command: `make bench` or `python scripts/bench_hnsw.py --queries 200 --k 10`.*

---

## 11. Automated Testing
 
 Run the automated test suite inside Docker:
 
 ```bash
 make test
 ```
 
 Or locally in your virtual environment:
 
 ```bash
 make test-local
 ```
 
The full test suite contains **178 tests** across unit and integration layers:
- **Standard Execution (`make test`)**: Automatically bootstraps the test database (`cinebox_ai_test`), verifies extensions and schemas, and runs all unit and DB integration tests inside Docker:
  ```bash
  make test
  ```
  *Result*: **178 passed, 0 failed, 0 skipped** (100% pass rate in ~8.0s). Destructive integration tests enforce a safety guard via `validate_test_database()` refusing execution unless the database name ends in `_test`.
- **Host Execution (`make test-local`)**: Runs the suite on the host Python virtual environment (skips live DB fixtures if PostgreSQL is not active on host).
 
 The test suite thoroughly covers recommendation endpoints, JIT on-demand vectorization, cascaded backfills, conversational RAG, JWT authentication middleware, rate limiting, HNSW connection configurations, queue error handling, and data import/export.

---

## 12. Production Structured Logging & Observability

CineBox AI emits production-grade ECS JSON on both streams, using the same `ecs-logging` serializer as the backend service:
1. **Console Stream (`stdout`)**: One ECS JSON document per record, for container log collection and live inspection (`docker compose logs -f ai-api` / `make logs`).
2. **Rotating File Handler (`data/logs/ai.log`)**: The same ECS JSON, designed for log shippers (Fluentbit, Logstash, Datadog) with automatic log rotation (10 MB max file size, 5 backup archives).

### Configuration

Structured logging is initialized on FastAPI application startup via `setup_logging()` and can be configured through environment variables:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LOG_LEVEL` | `INFO` | Global log severity threshold (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `AI_LOG_FILE` | `data/logs/ai.log` | Destination path for the rotating JSON log file. |
| `ENVIRONMENT` | `development` | Value of `service.environment` on every record. |

### Telemetry Middleware & Probe Suppression

Every incoming request is processed by `TelemetryMiddleware`, capturing high-resolution timing, response status, verified user attribution, and correlation request IDs.

- **Probe Noise Suppression**: High-frequency container health probes (`/health/live`, `/ai/health`, `/health`) are automatically suppressed from disk and console logs to prevent log volume bloat and disk thrashing, while remaining accurately recorded in internal in-memory telemetry metrics.
- **Severity by outcome**: HTTP 5xx is logged at `ERROR` (`AI Request Failed`), HTTP 4xx at `WARNING` (`AI Request Rejected`), and a successful request at `INFO` (`AI Request Completed`). Requests slower than `1 s` additionally emit a separate `Slow AI Request` warning with `event.duration` and `http.response.status_code`, leaving one access event per request.
- **Credential redaction**: query-string values for `token`, `api_key`, `password`, `secret`, `code`, `state`, … are replaced with `REDACTED` before any URL is logged (`app/core/redaction.py`, same parameter list as the backend).

### ECS Field Contract

The document uses the backend's Elastic Common Schema, so one Kibana query spans both services. ECS groups are nested objects (`log`, `service`, `event`, `http`, `url`, `user`, `client`, `user_agent`, `network`, `process`, `host`); `ecs.version` remains a top-level dotted key, matching the backend serializer.

| Field | Source | Notes |
| :--- | :--- | :--- |
| `@timestamp` | formatter | ISO-8601, millisecond precision, UTC `Z`; first key in the document |
| `ecs.version` | formatter | `1.6.0` |
| `log.level`, `log.logger`, `log.origin` | formatter | lowercase level (e.g. `info`), logger namespace, source file/line |
| `service.name`, `service.environment` | formatter | `ai`, deployment environment |
| `host.name`, `process.pid`, `process.name`, `process.thread.*` | formatter | container hostname and process metadata |
| `event.dataset` | formatter | `ai.application` |
| `http.request.id` | middleware | from `X-Request-ID`, else a generated UUID; request-scoped only |
| `http.request.method`, `url.path` | middleware | propagated to **every** record of the request |
| `client.ip`, `user_agent.original` | middleware | first `X-Forwarded-For` hop, else peer address |
| `user.id` | middleware | **verified** internal JWT only — never a query parameter or body value |
| `http.response.status_code` | middleware | |
| `event.duration` | middleware | nanoseconds (integer) |
| `event.kind`, `event.category`, `event.type`, `event.outcome` | middleware | `event`, `["web"]`, `["access"]`, `success` \| `failure` |
| `url.original`, `url.query`, `url.scheme` | middleware | query string is credential-redacted |
| `http.version`, `network.protocol` | middleware | e.g. `1.1`, `http` |
| `http.response.body.bytes` | middleware | omitted for streaming responses such as chat SSE |
| `error.type`, `error.message`, `error.stack_trace` | middleware | present when a request raises |

**Request context propagation:** route, client and identity fields are bound to a `ContextVar` for the duration of a request, so a line emitted from a service, repository or third-party library carries the same `http.request.id`, `url.path` and `client.ip` as the access event — not just the middleware's own line.

### Sample Structured JSON Log Entry

```json
{
  "@timestamp": "2026-10-16T01:39:51.297Z",
  "ecs.version": "1.6.0",
  "log": {
    "level": "info",
    "logger": "cinebox.telemetry",
    "origin": { "file": { "line": 248, "name": "telemetry.py" } }
  },
  "message": "AI Request Completed",
  "service": { "name": "ai", "environment": "development" },
  "host": { "name": "ai-api" },
  "process": {
    "pid": 1,
    "name": "MainProcess",
    "thread": { "id": 123456, "name": "MainThread" }
  },
  "event": {
    "dataset": "ai.application",
    "kind": "event",
    "category": ["web"],
    "type": ["access"],
    "outcome": "success",
    "duration": 63180000
  },
  "http": {
    "request": {
      "id": "d5ce99cc-e915-4301-8060-1a23b9b1fbba",
      "method": "GET"
    },
    "response": { "status_code": 200, "body": { "bytes": 1234 } },
    "version": "1.1"
  },
  "url": {
    "path": "/ai/recommend/for-you",
    "original": "http://ai-api:8000/ai/recommend/for-you?user_id=4d7788a0-c635-4864-9515-458ac7b2a7ff",
    "query": "user_id=4d7788a0-c635-4864-9515-458ac7b2a7ff",
    "scheme": "http"
  },
  "network": { "protocol": "http" },
  "client": { "ip": "172.18.0.1" },
  "user_agent": { "original": "Mozilla/5.0 ..." },
  "user": { "id": "4d7788a0-c635-4864-9515-458ac7b2a7ff" }
}
```

The serializer writes one compact, key-sorted line per record; the document above is expanded for readability.

### Querying the logs

Logstash already ingests `data/logs/ai.log` (`codec => json`) into the shared `cinebox-logstash-*` index. Nested ECS groups are addressed with dotted paths, so these work in Kibana Discover as-is:

```text
service.name: "ai" and event.dataset: "ai.application"     # everything from this service
user.id: "4d7788a0-c635-4864-9515-458ac7b2a7ff"            # one user, both services
event.outcome: "failure" and service.name: "ai"            # failures only
service.name: "ai" and event.type: "access"                # access events (sort by event.duration desc)
```

### Domain Event Catalogue

Beyond access events, the service emits domain events that make behaviour auditable without reading prompts or database rows.

| Event (`message`) | Logger | Fields | Fires when |
| :--- | :--- | :--- | :--- |
| `Chat retrieval resolved` | `cinebox.api.chat` | `chat.conversation_id`, `chat.history_turns`, `chat.message.length`, `chat.expansion.length`, `chat.expansion.preview`, `chat.citations.cap`, `retrieval.k`, `retrieval.min_pool`, `retrieval.floor_used`, `retrieval.pool_before`, `retrieval.pool_after`, `retrieval.media_intent`, `retrieval.fallback_used` | once per chat turn, before streaming |
| `Chat response completed` | `cinebox.api.chat` | `chat.citations.count`, `chat.citations.ids`, `chat.response.length` | after the SSE stream ends |
| `Recommendation served` | `cinebox.api.recommendations` | `recommend.method`, `recommend.seed`, `recommend.seeds`, `recommend.results`, `recommend.match_types` — plus `recommend.seeds_without_poster_embedding`, `recommend.cold_model_bypass`, `recommend.background_scheduled` for covers | once per recommendation request |
| `RAG response streamed` | `cinebox.llm` | `llm.provider`, `llm.model`, `llm.fallback_chain`, `llm.failed_over`, `llm.time_to_first_token_ms`, `llm.total_ms` | when a provider delivers tokens |
| `JIT item ingested` | `cinebox.jit` | `jit.item`, `jit.item_exists`, `jit.backfilled_people`, `jit.tmdb_fetch_ms`, `jit.embed_ms` | on JIT catalog insertion |
| `JIT poster embedding deferred to background` | `cinebox.jit` | `jit.item`, `jit.clip_loaded`, `jit.deferred_to_background`, `jit.background_scheduled` | cold CLIP encountered in the request path |
| `JIT poster embedding stored` / `JIT background poster embedding finished` | `cinebox.jit` | `jit.item`, `jit.poster_download_ms`, `jit.embed_ms`, `jit.stored`, `jit.background_completed_ms` | warm synchronous embed / background worker completion |
| `Slow connection pool checkout` | `cinebox.db` | `db.pool.wait_ms`, `db.pool.size` | pool checkout takes ≥ 50 ms |
| Redis fail-open warnings | `cinebox.rate_limiter` | `rate_limit.bypassed`, `rate_limit.scope` (`user` \| `ip`), `rate_limit.subject`, `error.type` | Redis unreachable |

**Worked example — "did cover recommendations fall back to popularity?"** — answerable from logs alone:

```text
message: "Recommendation served" and recommend.method: "covers"

# then read the fields of the matching line:
#   recommend.match_types: {"cover": 10}        -> real cover matches
#   recommend.match_types: {"popularity": 10}   -> fell back
#   recommend.cold_model_bypass: true           -> CLIP was cold, seed deferred to background
#   recommend.seeds_without_poster_embedding: 1 -> the seed had no vector to search with
```

---

### JIT enrichment — operational notes

- **Unknown films are resolved on demand.** All three recommenders (`by-description`, `by-cast`, `by-covers`) resolve a film the catalog has never seen *before* searching, so a title the frontend knows about gets real results on the first request instead of a popular backfill. Each resolution costs one TMDB call (`jit.tmdb_fetch_ms` in the logs) and writes the full row, credits and keywords included.
- **The vision model ships in the image.** Both encoders are baked in and `HF_HUB_OFFLINE=1` is set, so a missing model fails immediately instead of reaching the model host. A cold model is still never loaded in the request path: the first cover request for an unembedded seed returns popular titles while the seed is embedded in the background — measured at **~1 s** from the image cache, against **~43 s** when the model had to be downloaded.
- **Background jobs are bounded.** The model load is capped by `JIT_MODEL_LOAD_TIMEOUT_S`, and a poster job older than `JIT_INFLIGHT_TTL_S` is reclaimed, so a stalled or dead worker cannot block that item forever.
- **To remove the first-request window entirely**, set `JIT_WARMUP_VISION_MODEL_ON_STARTUP=true`: the vision model loads at boot. This delays startup and holds roughly 600 MB resident, so it is off by default.

---

## 13. Data Attribution & Compliance

<p align="left">
  <img src="https://www.themoviedb.org/assets/2/v4/logos/v2/blue_square_2-d537df22f057b1ff45b1e0e9f4c32ecf37d4342c1b5e54d7d02372c83e2c2f73.svg" width="90" alt="TMDB Logo" />
</p>

This product uses the TMDB API but is not endorsed or certified by TMDB. Catalog metadata, cast details, plot overviews, and poster images are provided courtesy of [The Movie Database (TMDB)](https://www.themoviedb.org/).

