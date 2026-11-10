---
type: architecture
title: Observability and Logging
description: Metrics, health probes, Prometheus scrape targets and alerts, Grafana dashboards, Alertmanager Discord routing, and the ELK log pipeline with retention and snapshots.
tags: [observability, prometheus, grafana, alertmanager, elk, logging, healthchecks]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T22:11:38.356Z
sources:
  - id: openwiki-source-0928d1bb442512aeb429778e
    resource: repo://apps/ai/app/api/health.py
  - id: openwiki-source-b15c642da25c2a898a2c98a6
    resource: repo://apps/ai/app/core/redaction.py
  - id: openwiki-source-e28bacbfafbe50547f6d71ad
    resource: repo://backend/apps/health/middlewares.py
  - id: openwiki-source-e71e0dfbf13125a8969c024b
    resource: repo://backend/apps/health/services.py
  - id: openwiki-source-e40a75bb94424c151919592f
    resource: repo://backend/apps/health/views.py
  - id: openwiki-source-c208df2f15ff8e54b2abe72f
    resource: repo://backend/core/beat.py
  - id: openwiki-source-8a8e6affdd5ce819d594e1ca
    resource: repo://backend/core/logging.py
  - id: openwiki-source-3641e44aef067384d4965781
    resource: repo://backend/docker-compose.yml
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
  - id: openwiki-source-1e772981bccd32968af14a19
    resource: repo://monitoring/alertmanager/alertmanager.yml
  - id: openwiki-source-11e5975254724e2026e17a90
    resource: repo://monitoring/elk/elasticsearch/elasticsearch.yml
  - id: openwiki-source-649d010b832a1fd402507ad3
    resource: repo://monitoring/elk/logstash/pipeline/logstash.conf
  - id: openwiki-source-f3e4305791c8d8309bd9f0bc
    resource: repo://monitoring/elk/setup/elasticsearch-setup.sh
  - id: openwiki-source-7270c1deff4a90867a88890f
    resource: repo://monitoring/grafana/dashboards/services-overview.json
  - id: openwiki-source-ce10d57b4d6e924f190cccd1
    resource: repo://monitoring/grafana/provisioning/dashboards/dashboards.yml
  - id: openwiki-source-b0f33c3b8e0f5b99a198133f
    resource: repo://monitoring/grafana/provisioning/datasources/prometheus.yml
  - id: openwiki-source-3b2e4b6641e9c117e92007a2
    resource: repo://monitoring/prometheus/alerts.yml
  - id: openwiki-source-62ef6c1127c2a48885b676d5
    resource: repo://monitoring/prometheus/prometheus.yml
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---

# Observability and Logging

Observability is split into metrics (Prometheus + exporters → Grafana + Alertmanager) and logs (ECS JSON → Logstash →
Elasticsearch → Kibana). Both application services expose Prometheus endpoints, both have container healthchecks, and
every runtime container writes ECS JSON or a Celery log that Logstash ingests. Alerting is routed to Discord.

## Health probes

### Django API

`backend/apps/health/views.py` exposes four public (`AllowAny`) endpoints:

| Endpoint | Checks | Status behavior |
|---|---|---|
| `GET /api/v1/health/` | None | Always `200 {"status": "healthy"}`; process-only |
| `GET /api/v1/health/live/` | None | Always `200 {"status": "live"}` |
| `GET /api/v1/health/ready/` | Database cursor, cache write/read round-trip, migration plan | `200` only when all checks are healthy; otherwise `503` |
| `GET /api/v1/health/detailed/` | Same checks with per-check detail | `200` or `503` |

The readiness migration check reports how many migrations are pending but classifies the check as healthy regardless; a
pending-migration deployment is therefore visible in the payload without failing the probe. The `api` Compose healthcheck
calls `/api/v1/health/ready/` every 30 seconds with a 20-second start period.

### FastAPI AI service

`apps/ai/app/api/health.py` exposes `GET /health/live`, `GET /health/ready`, and `GET /ai/health`:

- Liveness is process-only.
- Readiness requires a working PostgreSQL connection, the `vector` extension, and at least one row in `catalog_items`.
  Any of those failures returns `503` with a dependency map.
- Redis is non-critical: an unreachable rate-limit Redis reports `"status": "degraded"` with `200` and
  `"mode": "rate_limiting_bypassed"`.

The AI Dockerfile healthcheck calls `/health/ready`. The `ai-db` container healthcheck additionally runs
`SELECT 1 FROM catalog_items LIMIT 1` so the API does not start against an empty restored database.

### Worker and beat

- `worker` uses `celery -A core inspect ping --destination="celery@$HOSTNAME"` so it verifies the specific worker
  container, not any worker that happens to answer on the broker.
- The root Compose file sets `healthcheck: disable: true` for `beat`. The backend-local `backend/docker-compose.yml` runs
  `python -m core.beat` instead, which checks the PID file, requires a scheduler heartbeat younger than 90 seconds, and
  pings the broker. `core/beat.py::HeartbeatScheduler` touches the heartbeat only after each successful scheduler tick.

## Prometheus

`monitoring/prometheus/prometheus.yml` scrapes every 15 seconds with a 15-second rule evaluation interval.

| Job | Target | Metrics source |
|---|---|---|
| `prometheus` | `localhost:9090` | Prometheus itself |
| `backend` | `api:8000/metrics` | `django-prometheus` middleware and DB/cache instrumentation |
| `ai` | `ai-api:8000/metrics` | `PrometheusMetricsMiddleware` in `apps/ai/app/core/prometheus.py` |
| `backend-postgres` | `backend-postgres-exporter:9187` | `postgres_exporter` |
| `ai-postgres` | `ai-postgres-exporter:9187` | `postgres_exporter` |
| `redis-cache` | `redis-cache-exporter:9121` | `redis_exporter` |
| `redis-celery` | `redis-celery-exporter:9121` | `redis_exporter` |
| `ai-redis` | `ai-redis-exporter:9121` | `redis_exporter` |

The AI middleware records `ai_http_requests_total{method,route,status_code}` and
`ai_http_request_duration_seconds{method,route}`, skipping self-scrapes of `/metrics`. Unmatched routes are labeled
`unmatched`. Django contributes the standard `django_http_*` counters, histograms, and latency buckets used by the
dashboards. Exporters contribute `pg_up`, `pg_stat_database_*`, `pg_settings_max_connections`, `redis_up`,
`redis_keyspace_*`, `redis_memory_*`, `redis_evicted_keys_total`, and process metrics.

### Alert rules

`monitoring/prometheus/alerts.yml` defines two groups:

| Alert | Expression | For | Severity |
|---|---|---|---|
| `BackendDown` | `up{job="backend"} == 0` | 2m | critical |
| `AIServiceDown` | `up{job="ai"} == 0` | 2m | critical |
| `PostgreSQLDown` | `pg_up == 0` | 2m | critical |
| `RedisDown` | `redis_up == 0` | 2m | warning |
| `BackendHigh5xxRate` | Django 5xx / total > 0.05 | 5m | warning |
| `AIHigh5xxRate` | `ai_http_requests_total{status_code=~"5.."}` / total > 0.05 | 5m | warning |

Alertmanager groups by `alertname` and `job` with a 30-second group wait, 5-minute group interval, 4-hour repeat
interval, and sends resolved notifications. The only receiver is `discord`, which reads the webhook from the Docker secret
`.secrets/discord_webhook_url` mounted at `/run/secrets/discord_webhook_url`.

## Grafana

Grafana is provisioned entirely from files:

- `monitoring/grafana/provisioning/datasources/prometheus.yml` defines the default Prometheus datasource at
  `http://prometheus:9090` (uid `PBFA97CFB590B2093`), non-editable.
- `monitoring/grafana/provisioning/dashboards/dashboards.yml` loads JSON dashboards from `/var/lib/grafana/dashboards`
  into the `monitoring` folder every 10 seconds and allows deletion.
- `monitoring/grafana/dashboards/services-overview.json` is the `CineBox Services Overview` dashboard. It uses the newer
  Grafana schema (`apiVersion`, `kind: Dashboard`, `spec.elements`) and contains 17 panels:

| Area | Panels |
|---|---|
| Availability | Application and database availability (`up`, `pg_up`, `redis_up`) |
| Traffic | Backend request rate, AI request rate |
| Errors | Backend 5xx percentage, AI 5xx percentage |
| Latency | Backend p95 by view, AI p95 by route |
| Process resources | Resident memory (MiB), CPU usage (cores) |
| PostgreSQL | Connections, connection utilization, deadlocks in the last 5 minutes |
| Redis | Cache hit ratio, memory usage, memory utilization, hits/misses per second, evictions in the last 5 minutes |

Grafana is exposed on `127.0.0.1:3002` and requires the credentials in `GF_SECURITY_ADMIN_USER` /
`GF_SECURITY_ADMIN_PASSWORD`; anonymous access and sign-up are disabled.

## Log pipeline

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart LR
    API["api<br/>stdout + /app/logs/app.log"] --> Logstash
    AI["ai-api<br/>stdout + data/logs/ai.log"] --> Logstash
    Worker["worker<br/>/app/logs/worker.log"] --> Logstash
    Beat["beat<br/>/app/logs/beat.log"] --> Logstash
    TCP["TCP :5000 JSON input"] --> Logstash["logstash<br/>pipeline"]
    Logstash -->|"index cinebox-logstash-YYYY.MM.dd"| ES[("elasticsearch")]
    ES -->|"ILM 30-day delete"| Delete["deleted"]
    ES -->|"daily SLM 02:00"| Snap["SeaweedFS<br/>cinebox-elasticsearch-snapshots"]
    Kibana["kibana"] --> ES
```

### Shipping

Named log volumes are mounted into `logstash`:

- `backend_logs` → `/logs/backend` (`app.log*`)
- `ai_logs` → `/logs/ai` (`ai.log*`)
- `worker_logs` → `/logs/worker` (`app.log*`)
- `beat_logs` → `/logs/beat` (`app.log*`)

The Django and AI services emit one ECS JSON document per line through `ecs-logging`; both also write the same JSON to a
rotating file (10 MB, five backups). Worker and beat logs are Celery's plain-text log format. Logstash applies a grok
pattern to parse `[timestamp: LEVEL/process] message`, lowercases `log.level`, and stamps `service.name` as
`backend-worker` or `backend-beat` with datasets `backend.celery.worker` / `backend.celery.beat`. All records also receive
`source: logstash`. A TCP JSON input on port 5000 is available for additional shippers.

The Elasticsearch output writes to the daily index `cinebox-logstash-%{+YYYY.MM.dd}` using the `elastic` superuser and
`ELASTIC_PASSWORD`.

### Retention and snapshots

`monitoring/elk/setup/elasticsearch-setup.sh` configures:

| Setting | Value |
|---|---|
| Kibana service account | `kibana_system` password set from `KIBANA_SYSTEM_PASSWORD` |
| ILM policy | `cinebox-logs-30d`: hot phase empty, delete at 30 days |
| Index template | `cinebox-logstash*`, 1 shard, 0 replicas, ILM policy attached |
| Snapshot repository | `cinebox-snapshots`, type `s3`, bucket `cinebox-elasticsearch-snapshots`, client `seaweed`, base path `elasticsearch-archives` |
| SLM policy | `cinebox-daily-log-archive`, daily at `02:00`, indices `cinebox-logstash*`, no global state, expire after 90 days, min 7 / max 90 snapshots |

`monitoring/elk/elasticsearch/s3-entrypoint.sh` configures the SeaweedFS S3 client endpoint and path-style access before
starting Elasticsearch. `kibana-setup` imports `monitoring/elk/kibana/cinebox.ndjson` saved objects with overwrite after
Kibana reports ready.

### Log queries

Because both services use the same ECS field contract, one Kibana query spans them:

```text
service.name: "backend" and event.dataset: "backend.application"
service.name: "ai" and event.dataset: "ai.application"
user.id: "<uuid>"                     # both services, verified identity only
event.outcome: "failure"              # failures
event.type: "access"                  # access events
```

The backend masks credential query parameters before logging (`access_token`, `api_key`, `code`, `password`, `secret`,
`state`, `token`, …). The AI service applies the same redaction through `app/core/redaction.py`. Health probes are excluded
from backend access logs and AI disk logs but still increment metrics.

## Troubleshooting entry points

| Symptom | First check |
|---|---|
| `BackendDown` / `AIServiceDown` | `docker compose ps`, container logs, then `/api/v1/health/ready/` or `/health/ready` |
| `PostgreSQLDown` / `RedisDown` | Exporter logs, `pg_isready`, `redis-cli ping` |
| 5xx alert | Grafana p95/view panel, then ECS failure records with `event.outcome: failure` |
| AI slow responses | AI p95 by route panel; chat retrieval log fields (`retrieval.floor_used`, `chat.citations.*`) |
| Missing logs | Logstash container status, named-volume mounts, Elasticsearch disk/watermark state |
| Beat tasks not running | `core/beat.py` check results, heartbeat age, broker connectivity |

See [Operations and Troubleshooting](../reference/operations.md) for the full command-level runbook.

## Related pages

- [Deployment and Infrastructure](infrastructure.md) — service definitions, volumes, and ports.
- [Django Backend Architecture](backend.md#logging-and-observability) — backend ECS logging and middleware.
- [FastAPI AI Service Architecture](ai-service.md) — AI metrics, logging, and rate-limit telemetry.
- [Operations and Troubleshooting](../reference/operations.md) — remediation steps.
