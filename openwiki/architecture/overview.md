---
type: architecture
title: System Architecture Overview
description: Top-level CineBox architecture — services, data-store ownership, request/WebSocket/async/AI flows, and a map of the detailed wiki pages.
tags: [architecture, topology, services, data-stores, request-flow]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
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
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# System Architecture Overview

CineBox is a containerized movie/TV social platform with three independently built application services plus managed data
and observability. A browser talks only to nginx; nginx routes to Next.js or Django. Django owns application/social state,
calls the FastAPI AI service, and hands async work to Celery. The AI service owns a separate pgvector catalog.

## Context diagram

```mermaid
flowchart LR
    User["Browser / SPA"] -->|"HTTPS :443 / WSS /ws/"| Nginx["nginx / TLS + path routing"]
    Nginx -->|"/"| FE["front-end / Next.js :3000"]
    Nginx -->|"/api/, /admin/"| API["api / Django + DRF :8000"]
    Nginx -->|"/ws/"| API
    Nginx -->|"/static/, /avatars/, /cinebox-media/"| S3[("SeaweedFS S3 / :8333")]

    FE -->|"/backend proxy"| API
    API --> BDB[("backend-db / PostgreSQL 16")]
    API --> RC[("redis-cache / LRU")]
    API --> RCH[("redis-channels / pub/sub + presence")]
    API --> RCL[("redis-celery / broker")]
    API --> S3
    API -->|"HTTP + X-Internal-Auth"| AI["ai-api / FastAPI :8000"]

    Worker["worker / Celery"] --> BDB
    Worker --> RCL
    Worker --> S3
    Worker -->|"interaction import"| AI
    Beat["beat / Celery beat"] --> RCL

    AI --> ADB[("ai-db / PostgreSQL + pgvector")]
    AI --> AR[("ai-redis / rate limits")]
    AI --> Gemini["Gemini"]
    AI --> Groq["Groq fallback"]
    AI --> TMDB["TMDB API"]

    Prom["Prometheus"] -.-> API & AI & BDB & ADB & RC & RCL & AR
    Prom --> Grafana["Grafana"]
    Prom --> AM["Alertmanager"] --> Discord["Discord"]
    API & AI & Worker & Beat -.-> LS["Logstash"] --> ES[("Elasticsearch")] --> Kibana["Kibana"]
```

Only `nginx` publishes public ports (443, plus 8080 HTTP→HTTPS). Frontend, Prometheus, Grafana, Alertmanager, Kibana,
Elasticsearch, and S3 bind to loopback in development; the API, AI, databases, and Redis are Compose-network only. Full
service/port/volume detail: [Compose Topology and Startup](../devops/compose-topology.md).

## Services

| Service | Root | Runtime | Owns |
|---|---|---|---|
| Frontend | `front-end/` | Next.js 16 App Router, React 19, Node 22 | Pages, same-origin `/backend` proxy, image proxy, cookie session, WebSocket client |
| Backend | `backend/` | Django 6 + DRF on Daphne, Python 3.14 | Auth/accounts, profiles/social, media cache, posts/reactions/ratings, watchlists, notifications, chat, GDPR, demo data, AI gateway, Celery |
| AI | `apps/ai/` | FastAPI/Uvicorn, Python 3.11 | Vector catalog, recommendations, RAG chat, taste analytics, interaction import/export |

Detailed pages:

- [Django Backend Architecture](backend.md) → [request lifecycle](../backend/request-lifecycle.md),
  [core runtime](../backend/core-runtime.md), and 11 app leaves.
- [FastAPI AI Service Architecture](ai-service.md) → [routes](../ai/routes-and-contracts.md),
  [recommender](../ai/recommender.md), [RAG](../ai/rag-chat.md), [embeddings/JIT](../ai/embeddings-and-jit.md),
  [ingestion](../ai/ingestion-and-data.md), [analytics/data](../ai/analytics-and-data-transfer.md).
- [Next.js Frontend Architecture](frontend.md) → [routing/proxy](../frontend/routing-and-proxy.md),
  [session/clients](../frontend/session-and-api-clients.md), [home/media](../frontend/home-discover-media.md),
  [profile/watchlists](../frontend/profile-social-watchlists.md), [chat UI](../frontend/chat-messaging-ui.md).
- [Deployment and Infrastructure](infrastructure.md) → [Compose](../devops/compose-topology.md),
  [nginx/TLS](../devops/nginx-and-tls.md), [storage/seeds](../devops/storage-and-seeds.md),
  [observability/ELK](../devops/observability-and-elk.md), [CI/CD](../devops/ci-cd.md),
  [runbooks](../devops/runbooks-and-backup.md).

## Data stores

| Store | Contents | Notes |
|---|---|---|
| `backend-db` | Users/auth, Media cache, posts, reactions, ratings, watchlists, follows/blocks, notifications, activities, chat, GDPR exports, AI outbox, seed ledger, Celery results | Application system of record |
| `ai-db` | Catalog + child tables, 384-d/512-d vectors, interactions, conversations, ingest queue | Separate database; no FKs to backend-db |
| `redis-cache` | Django cache (discovery/watchlist/rating stats, throttling) | `allkeys-lru`, 512 MB, ephemeral |
| `redis-channels` | Channels fan-out + presence sets | `noeviction` + AOF |
| `redis-celery` | Celery broker | `noeviction` + AOF; results in `django-db` |
| `ai-redis` | AI chat/JIT fixed-window counters | Fail-open limiter |
| `object-storage` | `avatars/*`, `static/*` public; `gdpr-private-data/*` private; separate Elasticsearch snapshot bucket | Three S3 identities |
| `elasticsearch` | `cinebox-logstash-*` + Kibana objects | 30-day ILM; daily snapshots for 90 days |

Cross-service identity uses a Django UUID string plus `(tmdb_id, content_type)`; the Django `Media.id` is
`<tmdb_id>_<media_type>`. There is no database-level join. See
[Backend Data Model](../reference/data-model-backend.md) and [AI Data Model](../reference/data-model-ai.md).

## Request path

```mermaid
sequenceDiagram
    participant B as Browser
    participant N as nginx
    participant F as Next.js
    participant D as Django API
    participant DB as backend-db
    B->>N: GET https://host/discover
    N->>F: proxy /
    F-->>B: HTML + RSC
    B->>N: GET /backend/api/v1/media/discover/movies/
    N->>F: proxy /backend/...
    F->>D: GET /api/v1/media/discover/movies/ (BACKEND_ORIGIN)
    D->>DB: ORM/cache
    D-->>F: StandardJSONRenderer envelope
    F-->>B: proxied JSON + rewritten cookies
```

The same-origin design keeps JWT HttpOnly cookies and CSRF on one origin. The proxy handles cookie paths, OAuth redirects,
single-flight refresh, welcome probes, and SSE. Details:
[Frontend Routing and Proxy](../frontend/routing-and-proxy.md) and
[Backend Request Lifecycle](../backend/request-lifecycle.md).

## WebSocket path

```mermaid
sequenceDiagram
    participant B as Browser
    participant N as nginx
    participant D as Django Channels
    participant R as redis-channels
    participant DB as backend-db
    B->>N: WSS /ws/chat/42/ (access-token cookie)
    N->>D: upgrade
    D->>DB: validate JWT, participant, block state
    D->>R: group_add chat_42
    R-->>D: fan-out
    D-->>B: message frames
```

`core/asgi.py` routes WebSockets through `AllowedHostsOriginValidator` and `JWTAuthMiddleware`; auth failures close 4401.
Presence uses `/ws/presence/` and Redis sets. Full protocol: [Chat Backend](../backend/chat.md).

## Async work

Celery beat enqueues the outbox drain every 10 s, GDPR export purge every 300 s, and read-notification purge daily at
03:00. The worker writes to `backend-db`, uploads private archives to SeaweedFS, and posts interaction batches to the AI
service. Full lifecycle: [AI Gateway Backend](../backend/ai-gateway.md).

## AI streaming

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
    A-->>D: SSE conversation_id, sources, message
    D-->>F: relay SSE (no buffering)
    F-->>B: SSE stream
```

Nginx disables proxy buffering on `/api/v1/ai/`; the Next proxy preserves `text/event-stream`. Details:
[RAG Chat](../ai/rag-chat.md) and [AI Gateway](../backend/ai-gateway.md).

## Cross-cutting updates

- Request ID, CSRF-cookie, access-log, and slow-request middleware now live in `backend/core/middlewares.py` (moved out
  of the health app). Health requests are excluded from access and slow-request logging.
- Backend readiness/detailed probes check the database, `redis_cache`, `redis_celery`, `redis_channels`, and the AI
  `/ai/health` endpoint. A degraded AI response keeps the API ready; an unavailable dependency returns 503.
- Notification events are `follow`, `upvote`, `downvote`, `reply`, `post_updated`, `post_deleted`, and
  `export_link_emailed`. Vote direction switches, post edits, and post deletions notify participants; mentions no longer
  create alerts.
- The shared Compose anchors add deployment defaults for OAuth/session/CSRF cookies, AI chat retrieval, JIT timeouts, and
  AI logging. The backend readiness probe uses a 20 s request timeout inside a 25 s healthcheck timeout.

## Security boundary

- HttpOnly JWT access/refresh cookies + CSRF for unsafe methods.
- OAuth callbacks establish a Django session exchanged for JWT cookies.
- AI trusts only the 60-second HS256 internal JWT.
- SeaweedFS has separate bootstrap/application/Elasticsearch identities; anonymous reads only on avatars/static.
- GDPR archives are private; only presigned URLs or an authenticated download.
- Only nginx is public; `/metrics` is scraped internally and not routed by the edge.

Full matrix: [Security and Authentication Model](security.md).

## Repository layout

| Path | Purpose |
|---|---|
| `front-end/` | Next.js app + tests |
| `backend/` | Django project/apps/migrations/docs |
| `apps/ai/` | FastAPI service, schema/migrations, scripts/notebooks/seeds/tests |
| `infrastructure/nginx/` | nginx image/config/TLS bootstrap |
| `monitoring/` | Prometheus/Grafana/Alertmanager/ELK configs |
| `docker-compose*.yml`, `makefile` | Runtime and commands |
| `.github/workflows/` | CI/backend CI |
| `openwiki/` | This generated documentation |

## Related pages

- [Django Backend Architecture](backend.md)
- [FastAPI AI Service Architecture](ai-service.md)
- [Next.js Frontend Architecture](frontend.md)
- [Deployment and Infrastructure](infrastructure.md)
- [Observability and Logging](observability.md)
- [Security and Authentication Model](security.md)
- [Quickstart](../quickstart.md)
