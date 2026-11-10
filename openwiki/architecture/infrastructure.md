---
type: architecture
title: Deployment and Infrastructure
description: Docker Compose service inventory, nginx routing, SeaweedFS bucket and identity bootstrap, image builds, make targets, and GitHub Actions CI/security workflows for the CineBox platform.
tags: [infrastructure, docker-compose, nginx, seaweedfs, ci-cd, deployment]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T22:11:38.356Z
sources:
  - id: openwiki-source-12b489f03196617a8a5adcc4
    resource: repo://.github/workflows/backend.ci.yml
  - id: openwiki-source-164e2da859b5277df81c7d94
    resource: repo://.github/workflows/ci.yml
  - id: openwiki-source-6d4b4e707b8d60b6ccfa3425
    resource: repo://.github/workflows/openwiki-update.yml
  - id: openwiki-source-c09d8d853bf69a8e31abc311
    resource: repo://apps/ai/Dockerfile
  - id: openwiki-source-97e04711b96681c627ec19a9
    resource: repo://backend/apps/users/management/commands/bootstrap_bucket_policy.py
  - id: openwiki-source-a1d6287d1de0de2f8acd517c
    resource: repo://backend/core/storage.py
  - id: openwiki-source-5df33118dd2eb750f93cb988
    resource: repo://backend/docker/Dockerfile
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
  - id: openwiki-source-ac0e0fca2e028f53c50116b5
    resource: repo://front-end/Dockerfile
  - id: openwiki-source-013cdca54feb2b95f7b5520b
    resource: repo://infrastructure/nginx/entrypoint.sh
  - id: openwiki-source-00b3214d059d7a24dca31843
    resource: repo://infrastructure/nginx/nginx.conf
  - id: openwiki-source-2c3f3e04e6559b07f187ac33
    resource: repo://makefile
  - id: openwiki-source-c8dace78595d256644091b32
    resource: repo://monitoring/elk/seaweedfs/setup-object-storage.sh
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---

# Deployment and Infrastructure

The repository runs as one Docker Compose application with three independently built services (Django API, Next.js
frontend, FastAPI AI) plus managed PostgreSQL, Redis, object storage, monitoring, and logging sidecars. `nginx` is the
only public entry point; internal services communicate over the Compose network. The root `makefile` wraps the common
lifecycle commands.

## Service inventory

| Group | Services | Role |
|---|---|---|
| Edge | `nginx`, `front-end` | TLS termination, path routing, Next.js standalone server |
| Application | `api`, `worker`, `beat`, `migrate` | Daphne ASGI, Celery worker, Celery beat, one-shot migrate/bootstrap job |
| Application data | `backend-db`, `redis-cache`, `redis-celery`, `redis-channels`, `object-storage` | PostgreSQL 16, cache, broker, Channels layer, SeaweedFS S3 |
| AI | `ai-api`, `ai-db`, `ai-redis` | FastAPI service, pgvector PostgreSQL, rate-limit Redis |
| Setup jobs | `seaweed-setup`, `elk-setup`, `kibana-setup` | Bucket/IAM bootstrap, Elasticsearch security setup, Kibana import |
| Observability | `prometheus`, `grafana`, `alertmanager`, `backend-postgres-exporter`, `ai-postgres-exporter`, `redis-cache-exporter`, `redis-celery-exporter`, `ai-redis-exporter` | Metrics scraping, dashboards, alert routing |
| Logging | `elasticsearch`, `logstash`, `kibana` | Centralized log storage, ingestion, search |

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart TB
    Browser["Browser"] -->|"HTTPS :443 / HTTP :8080→443"| Nginx["nginx"]
    Nginx -->|"/"| FE["front-end :3000"]
    Nginx -->|"/api/, /admin/"| API["api :8000<br/>Daphne"]
    Nginx -->|"/ws/"| API
    Nginx -->|"/static/, /avatars/, /cinebox-media/"| S3["object-storage :8333"]
    API --> BDB[("backend-db")]
    API --> RC[("redis-cache")]
    API --> RCH[("redis-channels")]
    API --> RCL[("redis-celery")]
    API --> S3
    Worker["worker"] --> RCL
    Worker --> BDB
    Beat["beat"] --> RCL
    API -->|"AI_SERVICE_URL"| AI["ai-api :8000"]
    AI --> ADB[("ai-db + pgvector")]
    AI --> AR[("ai-redis")]
    Prom["prometheus"] --> API & AI & exporters
    Logstash --> ES[("elasticsearch")]
    Logstash -->|"log volumes"| API & AI & Worker & Beat
```

## Startup ordering

`migrate` is a one-shot job built from the backend image. It runs `python manage.py migrate --noinput` followed by
`python manage.py bootstrap_bucket_policy`, using the bootstrap S3 identity. It waits for `backend-db` to be healthy and
for `seaweed-setup` to complete. `api` then depends on `migrate` completing and on all three Redis services being healthy;
its command first runs `collectstatic` and then starts Daphne. `worker` and `beat` share the same image and depend on
`migrate` and `redis-celery`. `nginx` waits for both `api` and `front-end` healthchecks.

The root Compose `migrate` command does **not** call `seed_demo`, although `SEED_DEMO_*` variables are present in the
shared environment anchor. (The older `backend/docker-compose.yml` variant does call it; that file is not the root
orchestrator.) See [Demo Data and Catalog Seeding](../workflows/demo-data-and-seeding.md) for the seeding entry points.

The AI stack is independent: `ai-api` waits for `ai-db` and `ai-redis` health, and the AI database restores its seed only
when its data directory is empty. `ai-db` mounts `./data/pgdata` and `./apps/ai/data/seed` by default; the full-catalog
override (`docker-compose.ai-full.yml`) mounts `./data/pgdata-full` and `./apps/ai/data/seed-full` instead.

## Nginx routing

`infrastructure/nginx/nginx.conf` listens on port 80 and redirects every request to HTTPS, then serves TLS 1.2/1.3 on 443
using `certs/tls.crt` and `certs/tls.key`. `entrypoint.sh` generates a self-signed localhost certificate when the files
are missing, so a fresh checkout works without a certificate step (a browser exception is expected).

| Location | Upstream | Notes |
|---|---|---|
| `/static/` | `object-storage:8333` → `/cinebox-media/static/` | Collected Django/Swagger assets, 7-day cache |
| `/avatars/` | `object-storage:8333` → `/cinebox-media/avatars/` | Public avatars, 30-day cache |
| `/ws/` | `api:8000` | WebSocket upgrade, `proxy_read_timeout`/`send_timeout` 3600 s, forwards `Sec-WebSocket-Protocol` |
| `/api/v1/ai/` | `api:8000` | **`proxy_buffering off` and `proxy_cache off`** so SSE chat tokens reach the browser immediately; 3600 s read/send timeouts |
| `/api/` | `api:8000` | REST API |
| `/admin/` | `api:8000` | Django admin and dj-control-room |
| `/cinebox-media/` | `object-storage:8333` | Direct bucket path used by media URLs and presigned downloads |
| `/` | `front-end:3000` | Next.js pages and its route handlers |

`client_max_body_size` is 10 MB, and HSTS is added to all responses. The Docker resolver (`127.0.0.11`) is used at request
time so API/frontend restarts do not require an nginx reload. Nginx overwrites `X-Forwarded-Proto`/`Host`, which is why
Django can safely trust those headers (`SECURE_PROXY_SSL_HEADER`, `USE_X_FORWARDED_HOST`).

## SeaweedFS and object storage

`object-storage` runs SeaweedFS `4.47` with `-s3 -iam=true` and exposes the S3 gateway only on `127.0.0.1:8333`. The
`seaweed-setup` job waits for it, then:

1. Creates the `cinebox-media` and `cinebox-elasticsearch-snapshots` buckets.
2. Creates three identities with distinct keys:
   - `cinebox-bootstrap` — admin/read/write/list/tagging on `cinebox-media`, used only by `migrate` to apply policy.
   - `cinebox-app` — read/write/list/tagging on `cinebox-media`, used by Django and the AI service.
   - `elasticsearch-snapshots` — read/write/list/tagging on the snapshot bucket only.
3. Prints no credentials; the setup script only reports bucket and identity configuration.

Django then applies a bucket policy in `bootstrap_bucket_policy` that grants anonymous `s3:GetObject` only on
`avatars/*` and `static/*`. `gdpr-private-data/*` is deliberately excluded and is read through presigned URLs or the
authenticated download endpoint. The same separation is reflected in Django's three storage aliases (see
[Django Backend Architecture](backend.md#storage-and-static-assets)).

## Image builds

| Image | Dockerfile | Build highlights |
|---|---|---|
| Backend (`api`, shared by worker/beat/migrate) | `backend/docker/Dockerfile` | `python:3.14-slim`, Poetry 2.4.1, non-root UID/GID 10001, private `/app/run/celery` runtime dir, Daphne entrypoint |
| Frontend | `front-end/Dockerfile` | Multi-stage `node:22-bookworm-slim`, `npm ci`, Next standalone output, non-root `node`, `node server.js` on 3000 |
| AI | `apps/ai/Dockerfile` | Multi-stage `python:3.11-slim`, CPU-only PyTorch, pre-baked `all-MiniLM-L6-v2` and `clip-ViT-B-32` weights, `HF_HUB_OFFLINE=1`, non-root `appuser`, Uvicorn on 8000 |
| Nginx | `infrastructure/nginx/Dockerfile` | `nginx:1.27-alpine` plus OpenSSL for the dev certificate entrypoint |

`.github/workflows/ci.yml` publishes four GHCR images (`cinebox-api`, `cinebox-ai`, `cinebox-frontend`, `cinebox-nginx`)
tagged with the commit SHA, but only after the compose test job passes and only on `main` pushes or manual dispatch.

## Make targets

| Command | Effect |
|---|---|
| `make up` | `docker compose up -d --build` (standard stack, small AI seed) |
| `make up-full` | Downloads/checks the full AI seed, then Compose with `docker-compose.ai-full.yml` |
| `make seed-download` | Delegates to `apps/ai` seed download/checksum script |
| `make catalog-status` | `SELECT count(*) FROM catalog_items` in `ai-db` |
| `make down` | `docker compose down` (volumes preserved) |
| `make restart` | Restart all containers |
| `make build` | Rebuild all images |
| `make ps` / `make logs` | Status / follow logs |
| `make migrate` | Run the one-shot migrate job manually |
| `make test` | Run backend tests in `api`, then AI tests in `ai-api` |
| `make clean` | Down with orphan removal |
| `make reset-data` | **Destructive:** requires typing `DELETE`, then `docker compose down -v --remove-orphans` |

## CI and security workflows

Three workflows live in `.github/workflows/`:

### `ci.yml` — Cinebox CI

Triggers on pull requests to `main` and pushes to `main`; concurrency cancels superseded runs.

| Job | What it runs |
|---|---|
| `secret-scan` | Full-history checkout + `gitleaks/gitleaks-action` |
| `backend-ci` | Reuses `backend.ci.yml` with `checks: all` |
| `ai-lint` | Python 3.11 + Ruff on `apps/ai` |
| `ai-security` | Bandit on `apps/ai` (tests excluded) + `pip-audit` after installing the package and CPU Torch |
| `frontend-quality` | Node 22, `npm ci`, `npm run lint`, `npm run build` |
| `compose-test` | Writes a CI `.env` and Discord secret file, validates `docker compose config`, builds `api` + `ai-api`, waits for both, checks `/api/v1/health/ready/` and `/health/ready`, runs backend and AI tests inside the containers, dumps logs on failure, then `docker compose down -v` |
| `publish-images` | On `main` push/dispatch after `compose-test`: builds each image, scans it with Trivy (`CRITICAL`, OS + library, `ignore-unfixed: true`, `exit-code: 1`), pushes to GHCR, and cleans images/build cache between builds to avoid runner disk exhaustion |

### `backend.ci.yml` — Backend CI

Reusable (`workflow_call`) and manually dispatchable, plus a nightly schedule at 06:00. Every job uses Python 3.14 and
Poetry 2.5.1.

| Job | Trigger | Steps |
|---|---|---|
| `backend-lint` | non-schedule; `all`/`lint` | `poetry check --lock`, `ruff check .`, `ruff format --check .` |
| `backend-security` | schedule; `all`/`security` | Bandit (`-ll`) and `poetry audit --json`, artifacts uploaded for 14 days |
| `backend-tests` | non-schedule; `all`/`tests` | PostgreSQL 16 service, `manage.py check`, `makemigrations --check --dry-run`, `migrate --noinput`, `coverage run manage.py test`, coverage XML artifact |

### `openwiki-update.yml` — OpenWiki Update

Runs daily at 08:00 and on `workflow_dispatch`. It checks out full history, installs Node 22 and OpenWiki 0.7.2 (with
Mermaid/jsdom), runs `openwiki code --update --print` using an OpenRouter model, removes transient `.run.json`, and opens
or updates a `openwiki/update` pull request containing `openwiki/`, `AGENTS.md`, `CLAUDE.md` (if present), and the
workflow itself. A failed generation still produces a PR with pages completed before the failure.

The workflow uses pinned action SHAs for checkout/setup/Pull Request actions; application images and dependencies are
scanned separately as described above.

## Configuration inputs

Compose interpolates `.env` from the repository root. Required values without defaults include `SECRET_KEY`, `DB_*`,
`TMDB_API_KEY`, `AI_SERVICE_SECRET`, `POSTGRES_*`, the three S3 identity key pairs, Grafana credentials, Elasticsearch/
Kibana passwords and encryption keys, and the Discord webhook secret file. The root `.env.example` documents the full
surface; [Configuration Reference](../reference/configuration.md) reconciles it with `backend/core/settings.py` and the
per-service `.env.example` files.

## Related pages

- [System Architecture Overview](overview.md) — request, job, and AI flows across these services.
- [Observability and Logging](observability.md) — scrape targets, alerts, and ELK pipeline.
- [Operations and Troubleshooting](../reference/operations.md) — runbooks for day-2 operation.
- [Configuration Reference](../reference/configuration.md) — variable-by-variable reconciliation.
