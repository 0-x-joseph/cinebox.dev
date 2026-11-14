# Quickstart

CineBox is a containerized movie/TV social platform with three independently built services:

- `front-end/` — Next.js 16 App Router + React 19 web client.
- `backend/` — Django 6 + DRF API, Celery worker/beat, Channels WebSockets.
- `apps/ai/` — FastAPI recommendation, RAG chat, and pgvector catalog service.

The stack also runs PostgreSQL, four Redis instances (cache, Celery, Channels, and AI), SeaweedFS S3 storage, Prometheus/Grafana/Alertmanager, and the ELK
logging stack. Only `nginx` is publicly exposed.

## Prerequisites

- Docker Engine + Docker Compose plugin.
- At least 8 GB RAM available to Docker.
- A TMDB API key.
- An AI provider key (`GEMINI_API_KEY` or `GROQ_API_KEY`) if you want live LLM chat generation; embedding-based recommendations do not require an LLM provider key.
- Optional: GitHub CLI (`gh`) for the private full AI catalog seed.

Ports used locally: 443 and 8080 (nginx), 3000 (frontend), 3002 (Grafana), 5601 (Kibana), 8333 (SeaweedFS), 9090
(Prometheus), 9093 (Alertmanager), 9200 (Elasticsearch).

## Boot the standard stack

```bash
cp .env.example .env
# Fill every required value in .env. Never commit .env or .secrets/.
make up
```

`make up` runs `docker compose up -d --build`. The one-shot `migrate` job runs migrations and applies the SeaweedFS bucket
policy; `api` starts only after that and the three Redis services are healthy. The default AI database restores the small
catalog seed (~6.3k titles) into an empty `data/pgdata`.

Open `https://localhost` (accept the self-signed development certificate) or the local frontend at
`http://localhost:3000`.

### Full AI catalog

```bash
make seed-download   # GitHub release asset + SHA-256 verification
make up-full         # uses docker-compose.ai-full.yml and data/pgdata-full
```

The full catalog is ~32.6k titles. Root full mode uses a separate data directory; switching modes on an existing volume
requires understanding the seed restore rules (see [Demo Data and Catalog Seeding](../../openwiki/workflows/demo-data-and-seeding.md)).

## Verify

```bash
make ps

docker compose exec -T api \
  python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/api/v1/health/ready/', timeout=5).status == 200"

docker compose exec -T ai-api \
  python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/health/ready', timeout=5).status == 200"

docker compose exec -T worker celery -A core inspect ping
```

Service URLs:

| Service | URL |
|---|---|
| CineBox app | `https://localhost` |
| Frontend dev port | `http://localhost:3000` |
| Grafana | `http://localhost:3002` |
| Prometheus | `http://localhost:9090` |
| Alertmanager | `http://localhost:9093` |
| Kibana | `http://localhost:5601` |
| Elasticsearch | `http://localhost:9200` (local only) |
| SeaweedFS S3 | `http://127.0.0.1:8333` (local only) |

## Run tests

```bash
# Inside the running stack (backend + AI)
make test

# Backend only (SQLite when DB_HOST is empty; locmem cache, in-memory channels)
cd backend && poetry install --with dev && poetry run python manage.py test

# AI only, inside Docker (bootstraps cinebox_ai_test)
cd apps/ai && make test

# Frontend
cd front-end && npm ci && npm run check && npm run test:unit
cd front-end && npm run test:e2e:mocked
```

Full test/CI mapping and known gaps are in [Testing and Quality Gates](../../openwiki/reference/testing.md).

## Where to go next

| If you want to… | Read | Authoritative source |
|---|---|---|
| Understand the whole system | [System Architecture Overview](../../openwiki/architecture/overview.md) | `docker-compose.yml`, `backend/ARCHITECTURE.md` |
| Trace a request/envelope/error | [Backend Request Lifecycle](../../openwiki/backend/request-lifecycle.md) | `backend/core/renderers.py`, middleware |
| Change Django runtime/Celery/cache/storage | [Backend Core Runtime](../../openwiki/backend/core-runtime.md) | `backend/core/` |
| Work on Django domain apps | [Django Backend Architecture](../../openwiki/architecture/backend.md) → app leaves | `backend/apps/` |
| Work on auth/users | [Users and Authentication App Internals](../../openwiki/backend/users-and-auth.md) | `backend/apps/authentication/`, `backend/apps/users/` |
| Work on media/search | [Media Catalog Backend](../../openwiki/backend/media.md) | `backend/apps/media/` |
| Work on social/posts/ratings/watchlists | [Social](../../openwiki/backend/social.md), [Posts and Reactions](../../openwiki/backend/posts-and-reactions.md), [Preferences and Watchlists](../../openwiki/backend/preferences-and-watchlists.md) | `backend/apps/{social,posts,reactions,preferences,watchlists}/` |
| Work on notifications/chat | [Notifications and Activity](../../openwiki/backend/notifications-and-activity.md), [Chat Backend](../../openwiki/backend/chat.md) | `backend/apps/{notifications,activity,chat}/` |
| Work on the AI gateway/outbox | [AI Gateway Backend](../../openwiki/backend/ai-gateway.md) | `backend/apps/ai_gateway/` |
| Work on GDPR/demo data | [GDPR and Demo Data Backend](../../openwiki/backend/gdpr-and-demo-data.md) | `backend/apps/{gdpr,demo_data}/` |
| Work on the AI service | [FastAPI AI Service Architecture](../../openwiki/architecture/ai-service.md) | `apps/ai/app/`, `apps/ai/tests/` |
| Find an AI route/contract | [AI Service Route Contracts](../../openwiki/ai/routes-and-contracts.md) | `apps/ai/app/api/` |
| Change recommendations | [AI Recommendation Strategies](../../openwiki/ai/recommender.md) | `apps/ai/app/services/recommender.py`, repositories |
| Change RAG chat | [AI RAG Chat Pipeline](../../openwiki/ai/rag-chat.md) | `apps/ai/app/services/llm.py`, `api/routes/chat.py` |
| Change embeddings/JIT | [AI Embeddings and JIT Enrichment](../../openwiki/ai/embeddings-and-jit.md) | `embedder.py`, `jit_catalog.py`, `poster.py` |
| Change AI ingestion/seeds | [AI Ingestion, Schema, and Seeds](../../openwiki/ai/ingestion-and-data.md) | `apps/ai/app/pipelines/`, `scripts/`, `Makefile` |
| Change AI analytics/exports | [AI Analytics and Data Transfer](../../openwiki/ai/analytics-and-data-transfer.md) | `services/analytics.py`, `data_transfer.py` |
| Work on Next.js | [Next.js Frontend Architecture](../../openwiki/architecture/frontend.md) | `front-end/app/`, `front-end/lib/` |
| Change routes/proxy/images | [Frontend Routing and Proxy](../../openwiki/frontend/routing-and-proxy.md) | `front-end/app/backend/`, `media-image/`, `next.config.ts` |
| Change session/API clients | [Frontend Session and API Clients](../../openwiki/frontend/session-and-api-clients.md) | `front-end/lib/` |
| Change home/discover/media UI | [Frontend Home, Discover, and Media](../../openwiki/frontend/home-discover-media.md) | `front-end/components/{home,discover,media}/` |
| Change profile/watchlists UI | [Frontend Profile, Social, and Watchlists](../../openwiki/frontend/profile-social-watchlists.md) | `front-end/components/{profile,watchlist}/` |
| Change chat/messaging UI | [Frontend Chat and Messaging UI](../../openwiki/frontend/chat-messaging-ui.md) | `front-end/components/{chat,messaging}/` |
| Change deployment/nginx/CI | [Deployment and Infrastructure](../../openwiki/architecture/infrastructure.md) | `docker-compose.yml`, `infrastructure/nginx/`, `.github/workflows/` |
| Inspect Compose services/startup | [Compose Topology and Startup](compose-topology.md) | `docker-compose*.yml`, `makefile` |
| Change nginx/TLS | [Nginx Edge and TLS](nginx-and-tls.md) | `infrastructure/nginx/` |
| Change storage/seeds | [Object Storage and Seed Data](storage-and-seeds.md) | `monitoring/elk/seaweedfs/`, `apps/ai/scripts/download_seed.py` |
| Change metrics/logs/alerts | [Observability and ELK Operations](observability-and-elk.md) | `monitoring/` |
| Change CI/images/scans | [CI, Security Gates, and Image Publishing](ci-cd.md) | `.github/workflows/` |
| Operate/back up/recover | [Runbooks, Backup, and Recovery](runbooks-and-backup.md) | `makefile`, Compose, health endpoints |
| Inspect models/tables | [Data Model Reference](../../openwiki/reference/data-model.md) → [backend](../../openwiki/reference/data-model-backend.md) / [AI](../../openwiki/reference/data-model-ai.md) | `backend/apps/*/models.py`, `apps/ai/app/db/sql/` |
| Find an endpoint | [API Endpoint Reference](../../openwiki/reference/api-endpoints.md) → auth/users/media, social/content, chat/AI/GDPR | `backend/core/urls.py`, app URLconfs, AI route modules |
| Configure the stack | [Configuration Reference](../../openwiki/reference/configuration.md) | `.env.example`, `backend/core/settings.py`, `apps/ai/app/core/config.py` |
| Work on user journeys | [Workflows](../../openwiki/workflows/index.md) | End-to-end feature behavior |
| Run tests/CI checks | [Testing and Quality Gates](../../openwiki/reference/testing.md) | `.github/workflows/`, test suites |

## Repository map

| Path | What it is |
|---|---|
| `front-end/` | Next.js app, API proxy, components, unit/Playwright tests |
| `backend/` | Django project, domain apps, migrations, Postman/security docs |
| `apps/ai/` | FastAPI service, SQL schema/migrations, scripts, notebooks, seeds, tests |
| `infrastructure/nginx/` | nginx image and TLS bootstrap |
| `monitoring/` | Prometheus, Grafana, Alertmanager, Elasticsearch/Logstash/Kibana configs |
| `docker-compose.yml` | Standard stack; `docker-compose.ai-full.yml` for full catalog |
| `makefile` | Root lifecycle commands |
| `.env.example` | Required/optional platform variables (placeholders only) |
| `.secrets/` | Local Docker secret files (never commit values) |
| `openwiki/` | This generated wiki |
| `openwiki-old/` | Previous wiki snapshot kept in the working tree; not the current source of truth |

## Important cautions

- `.env`, `.secrets/`, OAuth/SMTP/S3 credentials, and AI provider keys are local-only. Never commit them or paste real
  values into documentation.
- `make reset-data` and `docker compose down -v` delete named volumes: the backend database, object storage, Grafana/Prometheus,
  Elasticsearch, Redis, and logs. There is no undo.
- The root `migrate` job does not run `seed_demo`; run it explicitly if you want demo users/content.
- `make catalog-status` hardcodes the `cinesphere_ai` database name; check `POSTGRES_DB` first.
- The default Compose stack uses a self-signed TLS certificate for localhost.

## Related pages

- [System Architecture Overview](../../openwiki/architecture/overview.md)
- [Configuration Reference](../../openwiki/reference/configuration.md)
- [Operations and Troubleshooting](../../openwiki/reference/operations.md)
- [Testing and Quality Gates](../../openwiki/reference/testing.md)
