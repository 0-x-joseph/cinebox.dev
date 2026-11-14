---
type: reference
title: Compose Topology and Startup
description: Complete Docker Compose service inventory, dependencies, healthchecks, port bindings, volumes, environment anchors, startup ordering, and root-vs-backend-local differences.
tags: [devops, docker-compose, startup, healthchecks, volumes, ports]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-3641e44aef067384d4965781
    resource: repo://backend/docker-compose.yml
  - id: openwiki-source-54c42b3fc23534d2132942d3
    resource: repo://docker-compose.ai-full.yml
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
  - id: openwiki-source-2c3f3e04e6559b07f187ac33
    resource: repo://makefile
  - id: openwiki-source-1e772981bccd32968af14a19
    resource: repo://monitoring/alertmanager/alertmanager.yml
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Compose Topology and Startup

The root `docker-compose.yml` defines the full CineBox stack. `docker-compose.ai-full.yml` is the full-catalog override.
`backend/docker-compose.yml`, `apps/ai/docker-compose.yml`, and `apps/ai/docker-compose.full.yml` are separate
development/standalone variants, not the root orchestrator.

## Service groups

| Group | Services |
|---|---|
| Application | `migrate`, `api`, `worker`, `beat` |
| Edge | `nginx`, `front-end` |
| Backend data | `backend-db`, `redis-cache`, `redis-celery`, `redis-channels`, `object-storage`, `seaweed-setup` |
| AI | `ai-db`, `ai-redis`, `ai-api` |
| Observability | `prometheus`, `grafana`, `backend-postgres-exporter`, `ai-postgres-exporter`, `redis-cache-exporter`, `redis-celery-exporter`, `ai-redis-exporter`, `alertmanager` |
| Logging | `elasticsearch`, `elk-setup`, `kibana`, `kibana-setup`, `logstash` |

## Dependency graph

```mermaid
flowchart TB
    DB[("backend-db")] --> MIG["migrate"]
    SEA["seaweed-setup"] --> MIG
    MIG --> API["api"]
    MIG --> WORKER["worker"]
    MIG --> BEAT["beat"]
    RC[("redis-cache")] --> API
    RCH[("redis-channels")] --> API
    RCL[("redis-celery")] --> API
    RCL --> WORKER
    RCL --> BEAT
    API --> NGINX["nginx"]
    FE["front-end"] --> NGINX
    ADB[("ai-db")] --> AI["ai-api"]
    AR[("ai-redis")] --> AI
    SEA --> ES["elasticsearch"]
    ES --> ELKS["elk-setup"]
    ELKS --> KIB["kibana"]
    KIB --> KIBS["kibana-setup"]
    ELKS --> LS["logstash"]
    SEA --> OBS["object-storage"]
```

## Startup order

1. `backend-db` becomes healthy (`pg_isready`).
2. `object-storage` becomes healthy (master HTTP + S3 gateway accepts 200/400/403).
3. `seaweed-setup` completes (buckets + identities).
4. `migrate` runs migrations and `bootstrap_bucket_policy`, then exits successfully.
5. `api` runs `collectstatic` and starts Daphne, waits for `migrate`, and waits for all three Redis services healthy.
6. `worker`/`beat` start after `migrate` and `redis-celery`.
7. `nginx` waits for `api` and `front-end` health.
8. AI side: `ai-db`/`ai-redis` health → `ai-api`.
9. Observability: exporters wait for their DB/Redis; Grafana waits for Prometheus.
10. ELK: `seaweed-setup` → `elasticsearch` → `elk-setup` → Kibana/Logstash; `kibana-setup` waits for Kibana started.

## Service details

### `migrate`

- Backend image, one-shot.
- Command: `python manage.py migrate --noinput && python manage.py bootstrap_bucket_policy`.
- Environment: backend anchor, but overrides `AWS_ACCESS_KEY_ID`/`SECRET` with the **bootstrap** S3 keys.
- Depends on `backend-db` healthy, `seaweed-setup` completed.
- Does **not** run `seed_demo` in root Compose.

### `api`

- Backend image; `collectstatic --noinput` then
  `daphne -v 0 -b 0.0.0.0 -p 8000 core.asgi:application`.
- Volumes `staticfiles:/app/staticfiles`, `backend_logs:/app/logs`.
- Depends on `migrate` completed and `redis-cache`/`redis-channels`/`redis-celery` healthy.
- Healthcheck: `urlopen('http://127.0.0.1:8000/api/v1/health/ready/', timeout=20)`, every 30 s, 25 s timeout, start
  20 s, 3 retries. The longer budget covers database, three Redis, and AI dependency probes.
- No host port; nginx reaches `api:8000`.

### `worker`

- Same image, `celery -A core worker -l info --concurrency=4 --logfile=/app/logs/worker.log`.
- Volume `worker_logs:/app/logs`.
- Depends on `migrate` and `redis-celery` healthy.
- Healthcheck `celery -A core inspect ping` every 30 s (10 s timeout, 3 retries).

### `beat`

- Same image, `celery -A core beat -l info --logfile=/app/logs/beat.log`.
- Volume `beat_logs:/app/logs`.
- Depends on `migrate` and `redis-celery` healthy.
- Root Compose **disables** the healthcheck. The separate `backend/docker-compose.yml` uses
  `HeartbeatScheduler` + `python -m core.beat` instead.

### `nginx`

- Built from `infrastructure/nginx`.
- Ports `8080:80` and `443:443`.
- Volumes `certs:/etc/nginx/certs`, `staticfiles:/var/www/static:ro`.
- Waits for `api` and `front-end` healthy.

### `front-end`

- Built from `front-end/Dockerfile`.
- `BACKEND_ORIGIN` from `${FRONTEND_BACKEND_ORIGIN:-http://api:8000}`.
- Port `127.0.0.1:${FRONTEND_PORT:-3000}:3000`.
- `init: true`; healthcheck `fetch('http://127.0.0.1:3000/')` every 30 s.

### Data services

| Service | Image | Notes |
|---|---|---|
| `backend-db` | `postgres:16-alpine` | `pgdata` volume; `pg_isready` health |
| `redis-cache` | `redis:7-alpine` | `allkeys-lru`, 512 MB; no volume |
| `redis-celery` | `redis:7-alpine` | `noeviction`, 256 MB, AOF; `redis-celery-data` |
| `redis-channels` | `redis:7-alpine` | `noeviction`, 256 MB, AOF; `redis-channel-data` |
| `object-storage` | `chrislusf/seaweedfs:4.47` | `server -dir=/data -s3 -iam=true`; `127.0.0.1:8333`; `object_storage_data` |
| `seaweed-setup` | SeaweedFS image | one-shot shell script; bootstrap/app/Elasticsearch identities |

### AI services

| Service | Notes |
|---|---|
| `ai-db` | `pgvector/pgvector:pg16`; `shared_buffers=512MB`, `maintenance_work_mem=1GB`, `hnsw.ef_search=100`; binds `./data/pgdata` + `./apps/ai/data/seed`; healthcheck `pg_isready` |
| `ai-redis` | `redis:alpine`; healthcheck ping |
| `ai-api` | Builds `apps/ai`; AI env anchor; `ai_logs:/app/data/logs`; waits for ai-db/ai-redis healthy; no host port |

`docker-compose.ai-full.yml` overrides only `ai-db` volumes to `./data/pgdata-full` and `./apps/ai/data/seed-full`.
`apps/ai/docker-compose.full.yml` is the standalone AI variant and uses `./data/pgdata` + `./data/seed-full`.

### Environment anchors

`x-backend-env` now also supplies `ACCOUNT_DEFAULT_HTTP_PROTOCOL=https`, `SOCIAL_LOGIN_REDIRECT_URL`, `JWT_AUTH_SECURE`,
`SESSION_COOKIE_PATH=/`, and `CSRF_TRUSTED_ORIGINS` with `http://localhost:3000,https://cinebox.dev` defaults.

`x-ai-env` passes the chat retrieval knobs (`CHAT_TOP_K=30`, `CHAT_MIN_SIMILARITY=0.40`, `CHAT_MIN_POOL=10`,
`CHAT_MAX_CITATIONS=5`), JIT limits (`JIT_MODEL_LOAD_TIMEOUT_S=120`, `JIT_INFLIGHT_TTL_S=300`), and logging
(`LOG_LEVEL=INFO`, `AI_LOG_FILE=data/logs/ai.log`). `PRIMARY_LLM_PROVIDER` defaults to `gemini` in Compose; the shipped
`.env.example` sets it to `groq`, so the effective provider order depends on the selected env file.

### Runtime roles and images

`docs/devops/container-builds.md` distinguishes the image from its runtime roles: the backend image is used by migrations,
Daphne, Celery worker, and Beat; the frontend carries only the Next standalone server; the AI image bakes in CPU-only Torch
and embedding weights; and nginx adds OpenSSL/entrypoint TLS bootstrap. A container is a running image, named volumes are
Docker-managed (`down -v` removes them), and AI PostgreSQL bind mounts survive that command. Healthchecks report state but
do not restart a container by themselves.

### Observability

| Service | Image | Port |
|---|---|---|
| `prometheus` | `prom/prometheus:v3.5.0` | `127.0.0.1:9090` |
| `grafana` | `grafana/grafana:13.2.2` | `127.0.0.1:3002→3000` |
| `alertmanager` | `prom/alertmanager:v0.28.0` | `127.0.0.1:9093` |
| `backend-postgres-exporter` | `prometheuscommunity/postgres-exporter:v0.20.1` | internal |
| `ai-postgres-exporter` | same | internal |
| `redis-cache-exporter` | `oliver006/redis_exporter:v1.88.0` | internal |
| `redis-celery-exporter` | same | internal |
| `ai-redis-exporter` | same | internal |

`alertmanager` mounts `./.secrets/discord_webhook_url` as Docker secret `discord_webhook_url`.

### Logging

| Service | Image | Port |
|---|---|---|
| `elasticsearch` | `elasticsearch:9.1.4` | `127.0.0.1:9200`; single node, security enabled, HTTP SSL off |
| `elk-setup` | `curlimages/curl:8.12.1` | one-shot |
| `kibana` | `kibana:9.1.4` | `127.0.0.1:5601` |
| `kibana-setup` | curl | one-shot import |
| `logstash` | `logstash:9.1.4` | `127.0.0.1:5000`; log volumes mounted read-only |

`logstash` mounts `backend_logs`, `ai_logs`, `worker_logs`, `beat_logs`, plus `logstash_data`. Elasticsearch waits for
`seaweed-setup`; Logstash/Kibana wait for `elk-setup`.

## Port bindings

Only nginx is public: `8080:80`, `443:443`. Local-only loopback:

| Host port | Service |
|---|---|
| 3000 | frontend |
| 3002 | Grafana |
| 5000 | Logstash TCP |
| 5601 | Kibana |
| 8333 | SeaweedFS S3 |
| 9090 | Prometheus |
| 9093 | Alertmanager |
| 9200 | Elasticsearch |

`api`, `ai-api`, databases, and Redis have no host port in root Compose.

## Volumes

| Volume | Owner |
|---|---|
| `pgdata` | backend PostgreSQL |
| `redis-celery-data` | Celery broker AOF |
| `redis-channel-data` | Channels layer AOF |
| `certs` | nginx TLS certs |
| `staticfiles` | Django collectstatic → nginx/S3 |
| `object_storage_data` | SeaweedFS |
| `prometheus_data` | Prometheus |
| `grafana_data` | Grafana |
| `alertmanager_data` | Alertmanager |
| `elasticsearch_data` | Elasticsearch |
| `backend_logs` | API logs |
| `ai_logs` | AI logs |
| `worker_logs` | Worker logs |
| `beat_logs` | Beat logs |
| `logstash_data` | Logstash |

AI data (`./data/pgdata`, `./data/pgdata-full`) are **bind mounts**, not named volumes. `docker compose down -v` does not
delete them; `make reset-data`/`down -v` removes named volumes but the AI Postgres bind mounts must be removed separately.

## Root vs backend-local

`backend/docker-compose.yml` is an older backend-only development variant:

- Services named `db`, `seaweedfs`, `migrate`, `api`, `worker`, `beat`, `redis-*` rather than `backend-db`,
  `object-storage`.
- Its migrate command conditionally runs `seed_demo` after migrations/policy.
- Its beat uses `HeartbeatScheduler` and `python -m core.beat`; root beat does not.
- It publishes backend DB/SeaweedFS ports for host access; root does not.

Do not mix `.env` values or service names between the two.

## Failure and reset warnings

- `docker compose down -v` deletes named volumes (DBs, object storage, Elasticsearch, Grafana/Prometheus, Redis); the AI
  bind mounts survive.
- `make reset-data` requires typing `DELETE` and runs `down -v --remove-orphans`; it is destructive and does not remove
  `data/pgdata*` bind mounts.
- A full AI seed restore only happens into an empty data directory.
- `migrate` failing blocks `api`, `worker`, and `beat`; `seaweed-setup` failing blocks migrate and Elasticsearch.

## Related pages

- [Deployment and Infrastructure](../architecture/infrastructure.md)
- [Nginx Edge and TLS](nginx-and-tls.md)
- [Object Storage and Seed Data](storage-and-seeds.md)
- [Runbooks, Backup, and Recovery](runbooks-and-backup.md)
