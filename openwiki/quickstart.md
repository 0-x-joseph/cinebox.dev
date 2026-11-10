---
type: quickstart
title: Quickstart
description: Entry point to the CineBox monorepo — what runs, how to boot it with Docker Compose, how to verify it, and where each subsystem is documented.
tags: [quickstart, overview, docker-compose, local-development]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T22:11:38.356Z
sources:
  - id: openwiki-source-374c6a250af3012fde5a920c
    resource: repo://apps/ai/Makefile
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-54c42b3fc23534d2132942d3
    resource: repo://docker-compose.ai-full.yml
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
  - id: openwiki-source-7f38ac314ca8826ad4d1b878
    resource: repo://front-end/package.json
  - id: openwiki-source-2c3f3e04e6559b07f187ac33
    resource: repo://makefile
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---

# Quickstart

CineBox is a containerized movie/TV social platform with three independently built services:

- `front-end/` — Next.js 16 App Router + React 19 web client.
- `backend/` — Django 6 + DRF API, Celery worker/beat, Channels WebSockets.
- `apps/ai/` — FastAPI recommendation, RAG chat, and pgvector catalog service.

The stack also runs PostgreSQL, three Redis instances, SeaweedFS S3 storage, Prometheus/Grafana/Alertmanager, and the ELK
logging stack. Only `nginx` is publicly exposed.

## Prerequisites

- Docker Engine + Docker Compose plugin.
- At least 8 GB RAM available to Docker.
- A TMDB API key.
- An AI provider key (`GEMINI_API_KEY` or `GROQ_API_KEY`) if you want real chat/recommendation generation.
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
requires understanding the seed restore rules (see [Demo Data and Catalog Seeding](workflows/demo-data-and-seeding.md)).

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

# Backend only, hermetic (SQLite, locmem cache, in-memory channels)
cd backend && poetry install --with dev && poetry run python manage.py test

# AI only, inside Docker (bootstraps cinebox_ai_test)
cd apps/ai && make test

# Frontend
cd front-end && npm ci && npm run check && npm run test:unit
cd front-end && npm run test:e2e:mocked
```

Full test/CI mapping and known gaps are in [Testing and Quality Gates](reference/testing.md).

## Where to go next

| If you want to… | Read | Authoritative source |
|---|---|---|
| Understand the whole system | [System Architecture Overview](architecture/overview.md) | `docker-compose.yml`, `backend/ARCHITECTURE.md` |
| Work on Django | [Django Backend Architecture](architecture/backend.md) | `backend/core/`, `backend/apps/` |
| Work on Next.js | [Next.js Frontend Architecture](architecture/frontend.md) | `front-end/app/`, `front-end/lib/` |
| Work on the AI service | [FastAPI AI Service Architecture](architecture/ai-service.md) | `apps/ai/app/`, `apps/ai/tests/` |
| Change deployment/nginx/CI | [Deployment and Infrastructure](architecture/infrastructure.md) | `docker-compose.yml`, `infrastructure/nginx/`, `.github/workflows/` |
| Configure the stack | [Configuration Reference](reference/configuration.md) | `.env.example`, `backend/core/settings.py`, `apps/ai/app/core/config.py` |
| Fix auth/login/session issues | [Authentication and Account Lifecycle](workflows/authentication.md) | `backend/apps/authentication/`, `front-end/lib/auth-session.ts` |
| Work on profiles/follow/block | [Accounts, Profiles, and Social Graph](workflows/accounts-and-profiles.md) | `backend/apps/users/`, `backend/apps/social/` |
| Work on media/discovery/watchlists/ratings | [Media Catalog, Discovery, Ratings, and Watchlists](workflows/media-catalog-and-watchlists.md) | `backend/apps/media/`, `backend/apps/watchlists/`, `backend/apps/preferences/` |
| Work on posts/votes/discussions | [Social Feed and Discussions](workflows/social-feed-and-discussions.md) | `backend/apps/posts/`, `backend/apps/reactions/` |
| Work on user messaging/presence | [Chat and Presence](workflows/chat-and-presence.md) | `backend/apps/chat/`, `front-end/lib/messaging-*` |
| Work on notifications/activity | [Notifications and Activity Log](workflows/notifications-and-activity.md) | `backend/apps/notifications/`, `backend/apps/activity/` |
| Work on AI gateway/recommendations/chat | [AI Gateway, Recommendations, and Chat](workflows/ai-recommendations-and-chat.md) | `backend/apps/ai_gateway/`, `apps/ai/app/api/` |
| Work on GDPR exports/privacy | [Privacy and GDPR Data Exports](workflows/privacy-and-data-exports.md) | `backend/apps/gdpr/`, `front-end/lib/gdpr-api.ts` |
| Seed demo data/catalog | [Demo Data and Catalog Seeding](workflows/demo-data-and-seeding.md) | `backend/apps/demo_data/`, `apps/ai/Makefile` |
| Inspect models/tables | [Data Model Reference](reference/data-model.md) | `backend/apps/*/models.py`, `apps/ai/app/db/sql/` |
| Find an endpoint | [API Endpoint Reference](reference/api-endpoints.md) | `backend/core/urls.py`, app URLconfs, AI route modules |
| Operate/troubleshoot | [Operations and Troubleshooting](reference/operations.md) | `makefile`, Compose, health endpoints |
| Understand metrics/logs/alerts | [Observability and Logging](architecture/observability.md) | `monitoring/` |
| Run tests/CI checks | [Testing and Quality Gates](reference/testing.md) | `.github/workflows/`, test suites |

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
- `make reset-data` and `docker compose down -v` delete named volumes: databases, object storage, Grafana/Prometheus,
  Elasticsearch, Redis, and logs. There is no undo.
- The root `migrate` job does not run `seed_demo`; run it explicitly if you want demo users/content.
- `make catalog-status` hardcodes the `cinesphere_ai` database name; check `POSTGRES_DB` first.
- The default Compose stack uses a self-signed TLS certificate for localhost.

## Related pages

- [System Architecture Overview](architecture/overview.md)
- [Configuration Reference](reference/configuration.md)
- [Operations and Troubleshooting](reference/operations.md)
- [Testing and Quality Gates](reference/testing.md)
