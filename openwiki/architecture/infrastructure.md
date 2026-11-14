---
type: architecture
title: Deployment and Infrastructure
description: Hub for the Docker Compose platform — service groups, public boundary, startup, nginx, storage, CI, and links to the detailed DevOps pages.
tags: [infrastructure, docker-compose, nginx, ci-cd, storage, deployment]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-12b489f03196617a8a5adcc4
    resource: repo://.github/workflows/backend.ci.yml
  - id: openwiki-source-164e2da859b5277df81c7d94
    resource: repo://.github/workflows/ci.yml
  - id: openwiki-source-c09d8d853bf69a8e31abc311
    resource: repo://apps/ai/Dockerfile
  - id: openwiki-source-97e04711b96681c627ec19a9
    resource: repo://backend/apps/users/management/commands/bootstrap_bucket_policy.py
  - id: openwiki-source-a1d6287d1de0de2f8acd517c
    resource: repo://backend/core/storage.py
  - id: openwiki-source-5df33118dd2eb750f93cb988
    resource: repo://backend/docker/Dockerfile
  - id: openwiki-source-115e267c60604e6c1c26de12
    resource: repo://backend/scripts/test-backend.sh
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
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Deployment and Infrastructure

The repository runs as one Docker Compose application with three independently built services (Django API, Next.js
frontend, FastAPI AI) plus PostgreSQL, Redis, SeaweedFS, Prometheus/Grafana/Alertmanager, and ELK. `nginx` is the only
public entry point; internal services communicate on the Compose network.

This page is the **hub**. Operational detail lives in:

| Area | Page |
|---|---|
| Every service, dependency, volume, healthcheck, startup order | [Compose Topology and Startup](../devops/compose-topology.md) |
| nginx locations, TLS bootstrap, SSE/WebSocket routing | [Nginx Edge and TLS](../devops/nginx-and-tls.md) |
| SeaweedFS identities/buckets, Django storage aliases, seed restore | [Object Storage and Seed Data](../devops/storage-and-seeds.md) |
| Prometheus, Grafana, Alertmanager, ELK, retention | [Observability and ELK Operations](../devops/observability-and-elk.md) |
| Workflows, jobs, scans, GHCR publication | [CI, Security Gates, and Image Publishing](../devops/ci-cd.md) |
| Failure runbooks, backup/restore, destructive resets | [Runbooks, Backup, and Recovery](../devops/runbooks-and-backup.md) |

## Service groups

| Group | Services | Role |
|---|---|---|
| Edge | `nginx`, `front-end` | TLS, path routing, Next standalone server |
| Application | `api`, `worker`, `beat`, `migrate` | Daphne ASGI, Celery worker/beat, one-shot migrate/bootstrap |
| Application data | `backend-db`, `redis-cache`, `redis-celery`, `redis-channels`, `object-storage` | PostgreSQL, cache, broker, Channels layer, SeaweedFS |
| AI | `ai-api`, `ai-db`, `ai-redis` | FastAPI, pgvector PostgreSQL, rate-limit Redis |
| Setup jobs | `seaweed-setup`, `elk-setup`, `kibana-setup` | Bucket/IAM, Elasticsearch security, Kibana import |
| Observability | `prometheus`, `grafana`, `alertmanager`, exporters | Metrics, dashboards, alert routing |
| Logging | `elasticsearch`, `logstash`, `kibana` | Centralized log storage/ingestion/search |

```mermaid
flowchart TB
    Browser["Browser"] -->|"HTTPS :443 / HTTP :8080→443"| Nginx["nginx"]
    Nginx -->|"/"| FE["front-end :3000"]
    Nginx -->|"/api/, /admin/, /ws/"| API["api :8000 / Daphne"]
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

## Startup

`migrate` is a one-shot backend-image job: `python manage.py migrate --noinput && python manage.py bootstrap_bucket_policy`.
It waits for `backend-db` health and `seaweed-setup` completion, using the bootstrap S3 identity. `api` depends on
`migrate` completion and all three Redis services being healthy; its command runs `collectstatic` then Daphne. `worker`
and `beat` share the image and depend on `migrate`/`redis-celery`. `nginx` waits for `api` and `front-end` health.
The backend readiness probe allows a 20-second request inside a 25-second Compose healthcheck timeout because readiness
now probes the database, three Redis instances, and the AI service.

The shared Compose anchors add deployment defaults for `ACCOUNT_DEFAULT_HTTP_PROTOCOL`, `SOCIAL_LOGIN_REDIRECT_URL`,
`JWT_AUTH_SECURE`, `SESSION_COOKIE_PATH`, and `CSRF_TRUSTED_ORIGINS`, plus AI chat retrieval, JIT model-load/in-flight
timeouts, `LOG_LEVEL`, and `AI_LOG_FILE`. See [Configuration Reference](../reference/configuration.md) for the full
variable matrix.

The root `migrate` command does **not** call `seed_demo`, despite `SEED_DEMO_*` being present in the shared environment
anchor. The older `backend/docker-compose.yml` variant does. See [Demo Data and Catalog Seeding](../workflows/demo-data-and-seeding.md).

AI is independent: `ai-api` waits for `ai-db`/`ai-redis` health. The standard AI database mounts `./data/pgdata` and
`./apps/ai/data/seed`; full mode mounts `./data/pgdata-full` and `./apps/ai/data/seed-full` via
`docker-compose.ai-full.yml`.

## Nginx boundary

`infrastructure/nginx/nginx.conf` redirects HTTP to HTTPS, serves TLS 1.2/1.3 with a self-signed localhost certificate
generated by `entrypoint.sh`, and routes:

| Location | Upstream |
|---|---|
| `/static/`, `/avatars/` | SeaweedFS with public prefixes |
| `/ws/` | Django API, upgrade + 3600 s timeouts |
| `/api/v1/ai/` | Django API with buffering and caching disabled (SSE) |
| `/api/`, `/admin/` | Django API |
| `/cinebox-media/` | SeaweedFS gateway |
| `/` | Next.js |

Nginx overwrites `X-Forwarded-Proto`/`Host`, which is why Django trusts those headers. Full details:
[Nginx Edge and TLS](../devops/nginx-and-tls.md).

## Storage

SeaweedFS runs two buckets and three identities:

- `cinebox-media`: `cinebox-bootstrap` (admin/bootstrap), `cinebox-app` (Django/AI read/write).
- `cinebox-elasticsearch-snapshots`: `elasticsearch-snapshots` only.

The bucket policy grants anonymous `s3:GetObject` only on `avatars/*` and `static/*`. `gdpr-private-data/*` is private and
served by presigned URLs or the authenticated download view. Django’s three aliases map to those prefixes. Full details:
[Object Storage and Seed Data](../devops/storage-and-seeds.md).

## Image builds

| Image | Build highlights |
|---|---|
| Backend (`api`, worker/beat/migrate) | `python:3.14-slim`, Poetry, non-root UID 10001, private Celery runtime dir, Daphne |
| Frontend | `node:22-bookworm-slim`, multi-stage, Next standalone, non-root `node` |
| AI | `python:3.11-slim`, CPU Torch, pre-baked MiniLM + CLIP, `HF_HUB_OFFLINE=1`, non-root `appuser`, Uvicorn |
| Nginx | `nginx:1.27-alpine` + OpenSSL entrypoint |

`docs/devops/container-builds.md` covers the image/runtime-role distinctions in more detail: one backend image supplies
migrations, Daphne, Celery worker, and Beat; the frontend runtime carries only the standalone build; the AI image bakes
in CPU-only Torch and embedding weights; and nginx generates a self-signed certificate only when none is persisted.

## CI summary

Two application workflows are present in the current tree:

- `ci.yml` (PR/push to `main`): gitleaks secret scan, reusable backend CI, AI Ruff, AI Bandit + pip-audit, frontend
  lint/build, Compose health/test job, and Trivy-scanned GHCR publication on `main`.
- `backend.ci.yml` (reusable/dispatch/nightly 06:00): Ruff lint/format, Bandit + poetry audit, and an isolated test job
  that runs `TEST_CHECKS=1 TEST_COVERAGE=1 bash scripts/test-backend.sh --parallel 8`, combines parallel coverage, and
  uploads the coverage artifact. The script starts disposable PostgreSQL 16 and Redis 7 containers on random loopback
  ports rather than using workflow service containers.

A separately generated `openwiki-update.yml` workflow is **not present** in this working tree; the previous wiki claim
referring to it is stale. Full job details: [CI, Security Gates, and Image Publishing](../devops/ci-cd.md).

## Root make targets

`make up` (standard stack), `up-full` (full AI seed), `seed-download`, `catalog-status`, `down`, `restart`, `build`, `ps`,
`logs`, `migrate`, `test`, `clean`, and confirmation-gated `reset-data`. `reset-data` deletes all named volumes.

## Related pages

- [Compose Topology and Startup](../devops/compose-topology.md)
- [Nginx Edge and TLS](../devops/nginx-and-tls.md)
- [Object Storage and Seed Data](../devops/storage-and-seeds.md)
- [Observability and ELK Operations](../devops/observability-and-elk.md)
- [CI, Security Gates, and Image Publishing](../devops/ci-cd.md)
- [Runbooks, Backup, and Recovery](../devops/runbooks-and-backup.md)
