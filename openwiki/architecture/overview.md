---
type: "Reference"
title: "System Architecture Overview"
openwiki_generated: true
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T22:11:38.356Z
sources:
  - id: openwiki-source-1379ddc0e5112dd7bc9fe8db
    resource: repo://apps/ai/app/db/sql/000_core_baseline.sql
  - id: openwiki-source-5336b6f28771ec0a92534b87
    resource: repo://backend/apps/ai_gateway/views.py
  - id: openwiki-source-95b448254fe546d1ba9c9ca4
    resource: repo://backend/apps/chat/middleware.py
  - id: openwiki-source-af4dd44f4b2b662184b16d2b
    resource: repo://backend/apps/posts/models.py
  - id: openwiki-source-97e04711b96681c627ec19a9
    resource: repo://backend/apps/users/management/commands/bootstrap_bucket_policy.py
  - id: openwiki-source-3d3471dbd35b94b2bcc4316d
    resource: repo://backend/apps/users/models.py
  - id: openwiki-source-d35d049f2c9cc3ba7bcd6dc6
    resource: repo://backend/core/asgi.py
  - id: openwiki-source-c208df2f15ff8e54b2abe72f
    resource: repo://backend/core/beat.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
  - id: openwiki-source-6be4859da2e407b024535dfa
    resource: repo://front-end/app/backend/%5B...path%5D/route.ts
  - id: openwiki-source-00b3214d059d7a24dca31843
    resource: repo://infrastructure/nginx/nginx.conf
  - id: openwiki-source-c8dace78595d256644091b32
    resource: repo://monitoring/elk/seaweedfs/setup-object-storage.sh
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---


# System Architecture Overview

CineBox is a containerized movie and TV social platform composed of three independently built application services plus a
managed data and observability layer. A browser talks only to nginx; nginx routes to the Next.js frontend or the Django
API. Django owns user and social state, calls the FastAPI AI microservice for recommendations and RAG chat, and hands
asynchronous work to Celery. The AI service owns a separate pgvector catalog and its own Redis. Prometheus/Grafana and the
ELK stack observe both.

## Context diagram

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart LR
    User["Browser / SPA"] -->|"HTTPS :443<br/>WSS /ws/"| Nginx["nginx<br/>TLS + path routing"]

    Nginx -->|"/"| FE["front-end<br/>Next.js :3000"]
    Nginx -->|"/api/, /admin/"| API["api<br/>Django + DRF :8000"]
    Nginx -->|"/ws/"| API
    Nginx -->|"/static/, /avatars/, /cinebox-media/"| S3[("SeaweedFS S3<br/>:8333")]

    FE -->|"/backend proxy"| API
    API --> BDB[("backend-db<br/>PostgreSQL 16")]
    API --> RC[("redis-cache<br/>LRU")]
    API --> RCH[("redis-channels<br/>pub/sub + presence")]
    API --> RCL[("redis-celery<br/>broker")]
    API --> S3
    API -->|"HTTP + X-Internal-Auth"| AI["ai-api<br/>FastAPI :8000"]

    Worker["worker<br/>Celery"] --> BDB
    Worker --> RCL
    Worker --> S3
    Worker -->|"interaction import"| AI
    Beat["beat<br/>Celery beat"] --> RCL

    AI --> ADB[("ai-db<br/>PostgreSQL + pgvector")]
    AI --> AR[("ai-redis<br/>rate limits")]
    AI --> Gemini["Gemini"]
    AI --> Groq["Groq fallback"]
    AI --> TMDB["TMDB API"]

    Prom["Prometheus"] -.-> API & AI & BDB & ADB & RC & RCL & AR
    Prom --> Grafana["Grafana"]
    Prom --> AM["Alertmanager"] --> Discord["Discord"]
    API & AI & Worker & Beat -.-> LS["Logstash"] --> ES[("Elasticsearch")] --> Kibana["Kibana"]
```

Only `nginx` publishes public ports (443, plus 8080 for the HTTP→HTTPS redirect). The frontend, Prometheus, Grafana,
Alertmanager, Kibana, Elasticsearch, and the S3 gateway bind to loopback in development; the API, AI, databases, and Redis
are reachable only on the Compose network. See [Deployment and Infrastructure](infrastructure.md) for exact ports,
volumes, and startup ordering.

## The three application services

| Service | Root | Runtime | Owns |
|---|---|---|---|
| Frontend | `front-end/` | Next.js 16 App Router, React 19, Node 22 | All browser-rendered pages, the same-origin `/backend` API proxy, TMDB image proxy, cookie-session handling, WebSocket client |
| Backend | `backend/` | Django 6 + DRF on Daphne, Python 3.14 | Accounts/auth, profiles, social graph, media cache and TMDB integration, posts/reactions/ratings, watchlists, notifications, chat, GDPR exports, demo data, AI gateway, Celery tasks |
| AI service | `apps/ai/` | FastAPI on Uvicorn, Python 3.11 | Vector catalog, text and poster embeddings, recommendations, RAG chat, taste analytics, interaction import, AI-side data export |

Each service is documented separately:

- [Next.js Frontend Architecture](frontend.md)
- [Django Backend Architecture](backend.md)
- [FastAPI AI Service Architecture](ai-service.md)

## Data stores and ownership

| Store | Contents | Notes |
|---|---|---|
| `backend-db` (PostgreSQL 16) | Users and auth, `Media` cache, posts, reactions, ratings, watchlists, follows/blocks, notifications, activities, chat conversations/messages, GDPR export requests, AI interaction outbox, demo seed ledger, Django sessions and Celery results | The system of record for all application and social state |
| `ai-db` (PostgreSQL 16 + pgvector) | `catalog_items` and child genre/person/keyword rows, 384-d text vectors, 512-d poster vectors, interactions, conversations, `ingest_queue` | Separate database; no foreign keys to `backend-db`. Identity is carried by `user_id` strings and `(tmdb_id, content_type)` |
| `redis-cache` | Django cache entries (discovery and watchlist statistics, throttling helpers) | `allkeys-lru`, 512 MB, ephemeral |
| `redis-channels` | Channels group fan-out and presence state | `noeviction` with AOF, because evicting group state drops messages |
| `redis-celery` | Celery task broker | `noeviction` with AOF; results go to `django-db`, not Redis |
| `ai-redis` | AI chat/JIT rate-limit counters and telemetry | Fixed-window counters; limiter fails open if unavailable |
| `object-storage` (SeaweedFS) | `avatars/*` and `static/*` public; `gdpr-private-data/*` private; separate `cinebox-elasticsearch-snapshots` bucket | S3-compatible gateway, three separate identities |
| `elasticsearch` | Daily `cinebox-logstash-*` indices and Kibana saved objects | 30-day ILM delete; daily snapshots to SeaweedFS for 90 days |

## Request paths

### Normal page and API request

```mermaid
sequenceDiagram
    participant B as Browser
    participant N as nginx
    participant F as Next.js
    participant D as Django API
    participant DB as backend-db
    B->>N: GET https://host/discover
    N->>F: proxy /
    F-->>B: HTML + RSC payload
    B->>N: GET /backend/api/v1/media/discover/movies/
    N->>F: proxy /backend/...
    F->>D: GET /api/v1/media/discover/movies/ (BACKEND_ORIGIN)
    D->>DB: ORM queries / cache
    DB-->>D: rows
    D-->>F: StandardJSONRenderer envelope
    F-->>B: proxied JSON, cookies path-rewritten
```

The browser never sends a cross-origin request, so JWT HttpOnly cookies and Django's CSRF cookie stay on one origin. The
Next.js route handler rewrites `Set-Cookie` paths to `/backend/...`; the frontend client performs a single-flight refresh
through that proxy and streams SSE without buffering. The details are in
[Next.js Frontend Architecture](frontend.md#the-backend-proxy) and [Security and Authentication Model](security.md).

### WebSocket path

```mermaid
sequenceDiagram
    participant B as Browser
    participant N as nginx
    participant D as Django Channels
    participant R as redis-channels
    participant DB as backend-db
    B->>N: WSS /ws/chat/42/ (access-token cookie)
    N->>D: upgrade (access-token cookie)
    D->>DB: validate JWT, participant, block state
    D->>R: group_add chat_42
    R-->>D: fan-out events
    D-->>B: message frames
```

`core/asgi.py` routes WebSockets through `AllowedHostsOriginValidator` and `JWTAuthMiddleware`; failed authentication closes
with code `4401`. Presence uses `/ws/presence/` and Redis TTLs. See [Chat and Presence](../workflows/chat-and-presence.md).

### Asynchronous work

Celery beat enqueues three periodic tasks on `redis-celery`: the AI outbox drain every 10 seconds, expired GDPR export
purge every 300 seconds, and read-notification purge daily at 03:00. The worker consumes them, writes to `backend-db`,
uploads private archives to SeaweedFS, and posts interaction batches to the AI service. The AI delivery lifecycle is
documented in [AI Gateway, Recommendations, and Chat](../workflows/ai-recommendations-and-chat.md).

### AI chat streaming

```mermaid
sequenceDiagram
    participant B as Browser
    participant F as Next.js proxy
    participant D as Django ai_gateway
    participant A as ai-api
    participant V as pgvector
    B->>F: POST /backend/api/v1/ai/chat/
    F->>D: POST /api/v1/ai/chat/
    D->>D: verify user, mint 60s internal JWT
    D->>A: POST /ai/chat + X-Internal-Auth
    A->>V: expand + embed + similarity search
    A-->>D: SSE conversation_id, sources, message tokens
    D-->>F: relay SSE (no buffering)
    F-->>B: SSE stream
```

The Django gateway is the only caller in production; the browser never sees `AI_SERVICE_SECRET`. Nginx disables proxy
buffering on `/api/v1/ai/`, and the Next.js proxy preserves `text/event-stream`. See
[AI Gateway, Recommendations, and Chat](../workflows/ai-recommendations-and-chat.md) and
[FastAPI AI Service Architecture](ai-service.md#conversational-rag-pipeline).

## Security boundary at a glance

- User identity uses HttpOnly JWT access/refresh cookies plus CSRF for unsafe methods; OAuth callbacks establish a Django
  session that is exchanged for JWT cookies.
- The AI service trusts only an HS256 internal JWT (`X-Internal-Auth`) minted per request by Django with a short TTL.
- SeaweedFS has separate bootstrap, application, and Elasticsearch identities. Anonymous reads are limited to `avatars/*`
  and `static/*`.
- GDPR exports live under a private prefix and are served only through presigned URLs or an authenticated endpoint.
- Only nginx is publicly reachable; `/metrics` is scraped internally and is not routed through the public edge.

The full permission matrix is in [Security and Authentication Model](security.md).

## Repository layout

| Path | Purpose |
|---|---|
| `front-end/` | Next.js application and Playwright/unit tests |
| `backend/` | Django project, domain apps, migrations, security assessment docs, Postman collection |
| `apps/ai/` | FastAPI service, SQL schema/migrations, ingestion scripts, notebooks, seeds, tests |
| `infrastructure/nginx/` | nginx image, config, TLS bootstrap |
| `monitoring/` | Prometheus, Grafana, Alertmanager, ELK configs |
| `docker-compose.yml`, `docker-compose.ai-full.yml` | Production-like and full-catalog Compose definitions |
| `makefile` | Root lifecycle commands |
| `.github/workflows/` | CI, backend CI, OpenWiki update |
| `openwiki/` | This generated documentation |

## Related pages

- [Deployment and Infrastructure](infrastructure.md) — Compose services, nginx, CI/CD.
- [Observability and Logging](observability.md) — metrics, alerts, ELK.
- [Backend Architecture](backend.md) — Django internals.
- [Frontend Architecture](frontend.md) — Next.js internals.
- [AI Service Architecture](ai-service.md) — FastAPI internals.
- [Data Model Reference](../reference/data-model.md) — all persisted models and cross-service keys.
