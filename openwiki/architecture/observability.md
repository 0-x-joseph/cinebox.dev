---
type: architecture
title: Observability and Logging
description: Hub for health probes, Prometheus metrics and alerts, Grafana, Alertmanager, ECS logs, and the ELK pipeline, with links to detailed operation pages.
tags: [observability, prometheus, grafana, alertmanager, elk, logging]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-0928d1bb442512aeb429778e
    resource: repo://apps/ai/app/api/health.py
  - id: openwiki-source-b15c642da25c2a898a2c98a6
    resource: repo://apps/ai/app/core/redaction.py
  - id: openwiki-source-e71e0dfbf13125a8969c024b
    resource: repo://backend/apps/health/services.py
  - id: openwiki-source-e40a75bb94424c151919592f
    resource: repo://backend/apps/health/views.py
  - id: openwiki-source-c208df2f15ff8e54b2abe72f
    resource: repo://backend/core/beat.py
  - id: openwiki-source-8a8e6affdd5ce819d594e1ca
    resource: repo://backend/core/logging.py
  - id: openwiki-source-608014c17b77ec6bbac0cd9e
    resource: repo://backend/core/middlewares.py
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
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Observability and Logging

Metrics flow from both services and exporters into Prometheus, then Grafana and Alertmanager. Logs flow from ECS JSON
(or Celery log files) through Logstash into Elasticsearch and Kibana. Detailed configuration and troubleshooting live in:

| Area | Page |
|---|---|
| Every scrape target, alert, panel, Logstash filter, ILM/SLM policy | [Observability and ELK Operations](../devops/observability-and-elk.md) |
| Health-to-symptom runbooks and recovery | [Runbooks, Backup, and Recovery](../devops/runbooks-and-backup.md) |
| Service topology and healthchecks | [Compose Topology and Startup](../devops/compose-topology.md) |

## Health probes

### Django

| Endpoint | Checks | Behavior |
|---|---|---|
| `GET /api/v1/health/` | None | 200 healthy message |
| `GET /api/v1/health/live/` | None | 200 `{"status":"live"}` |
| `GET /api/v1/health/ready/` | Database, three Redis instances, AI service | 200 `ready`/`not_ready` map; 503 when any dependency is not ready |
| `GET /api/v1/health/detailed/` | Same dependencies with per-check status/detail | 200 when ready, 503 otherwise |

Dependency checks are implemented by `HealthService.check_all`:

- Database: a dedicated connection copies the default settings, applies a 2-second connect timeout and a 1-second
  statement timeout on PostgreSQL, runs `SELECT 1`, and expects `(1,)`.
- Redis: separate `PING` checks for `redis_cache`, `redis_celery`, and `redis_channels`, with 2-second connect and
  1-second socket timeouts and retries disabled.
- AI: `GET {AI_SERVICE_URL}/ai/health` with the same timeouts and redirects disabled. A `200` with `healthy` is healthy;
  `200` with `degraded` remains available but marks the report degraded; any other status/payload is unhealthy.

`CheckStatus` is `healthy`, `unhealthy`, or `degraded`; readiness is true only when every check is `healthy` or
`degraded`. All four endpoints are public, use `authentication_classes([])`, and are wrapped in `never_cache`. Probe
failure details are deliberately generic, so internal hosts and credentials are not exposed. The `api` container
healthcheck calls `/health/ready/` every 30 s with a 20-second request timeout inside a 25-second Compose timeout.

### AI

`GET /health/live` is process-only. `GET /health/ready` and `GET /ai/health` require PostgreSQL, the `vector` extension,
and a non-empty `catalog_items`; any failure returns 503. Redis is non-critical: an unreachable rate-limit Redis returns
200 with `"status":"degraded"` and `"mode":"rate_limiting_bypassed"`.

### Worker and beat

The root Compose worker healthcheck pings the specific container:
`celery -A core inspect ping --destination="celery@$HOSTNAME"`. The root Compose beat healthcheck is disabled;
`backend/docker-compose.yml` runs `python -m core.beat`, which checks the PID, a <90-second scheduler heartbeat, and broker
connectivity. `HeartbeatScheduler` touches the heartbeat only after a successful tick.

## Prometheus

`monitoring/prometheus/prometheus.yml` scrapes every 15 seconds:

| Job | Target |
|---|---|
| `prometheus` | `localhost:9090` |
| `backend` | `api:8000/metrics` |
| `ai` | `ai-api:8000/metrics` |
| `backend-postgres` | `backend-postgres-exporter:9187` |
| `ai-postgres` | `ai-postgres-exporter:9187` |
| `redis-cache`, `redis-celery`, `ai-redis` | each `redis-exporter:9121` |

Django contributes `django_http_*` counters/histograms/latency buckets; the AI service contributes
`ai_http_requests_total` and `ai_http_request_duration_seconds`; exporters contribute `pg_*`, `redis_*`, and process
metrics. The AI middleware skips self-scrapes of `/metrics`; unmatched routes are labeled `unmatched`.

## Alerts

`monitoring/prometheus/alerts.yml`:

| Alert | Expression | For | Severity |
|---|---|---|---|
| `BackendDown` | `up{job="backend"} == 0` | 2m | critical |
| `AIServiceDown` | `up{job="ai"} == 0` | 2m | critical |
| `PostgreSQLDown` | `pg_up == 0` | 2m | critical |
| `RedisDown` | `redis_up == 0` | 2m | warning |
| `BackendHigh5xxRate` | Django 5xx / total > 0.05 | 5m | warning |
| `AIHigh5xxRate` | AI 5xx / total > 0.05 | 5m | warning |

Alertmanager groups by `alertname` and `job` (30 s group wait, 5 m interval, 4 h repeat) and sends to Discord using the
webhook file `.secrets/discord_webhook_url` mounted at `/run/secrets/discord_webhook_url`.

## Grafana

Grafana is provisioned from files:

- Default Prometheus datasource at `http://prometheus:9090` (uid `PBFA97CFB590B2093`), non-editable.
- Dashboards loaded from `/var/lib/grafana/dashboards` into the `monitoring` folder every 10 s.
- `CineBox Services Overview` contains 17 panels: availability (`up`, `pg_up`, `redis_up`), backend/AI request rate,
  backend/AI 5xx percentages, backend p95 by view, AI p95 by route, process memory/CPU, PostgreSQL connections/utilization/
  deadlocks, Redis hit ratio/memory/utilization/hits-misses/evictions.

Grafana is on `127.0.0.1:3002`, anonymous access and signup disabled. Full panel table:
[Observability and ELK Operations](../devops/observability-and-elk.md).

## Log pipeline

```mermaid
flowchart LR
    API["api / stdout + /app/logs/app.log"] --> Logstash
    AI["ai-api / stdout + data/logs/ai.log"] --> Logstash
    Worker["worker (/app/logs/worker.log)"] --> Logstash
    Beat["beat (/app/logs/beat.log)"] --> Logstash
    TCP["TCP :5000 JSON"] --> Logstash["logstash"]
    Logstash -->|"cinebox-logstash-YYYY.MM.dd"| ES[(Elasticsearch)]
    ES -->|"ILM 30d delete"| Delete["deleted"]
    ES -->|"daily 02:00 SLM"| Snap["SeaweedFS snapshot bucket"]
    Kibana --> ES
```

Django and AI emit ECS JSON to stdout and rotating files. Worker/beat log plain Celery text, which Logstash groks and
tags with `service.name` `backend-worker`/`backend-beat` and `event.dataset` `backend.celery.worker`/`.beat`. A TCP JSON
input is available on port 5000. Output indices are daily `cinebox-logstash-%{+YYYY.MM.dd}`.

Elasticsearch setup creates a 30-day delete ILM policy, an index template with 1 shard/0 replicas, a SeaweedFS S3 snapshot
repository, and a daily 02:00 snapshot policy with 90-day expiry, min 7 and max 90 snapshots. Kibana imports
`cinebox.ndjson` after readiness.

Both services redact credential-like query parameters (`token`, `api_key`, `password`, `secret`, `code`, `state`, …).
Backend `core/middlewares.py` excludes health requests from access and slow-request logging via `is_health_request`;
Prometheus middleware still counts them. AI health probes are suppressed from disk logs but still counted in telemetry
and metrics.

## Log queries

```text
service.name: "backend" and event.dataset: "backend.application"
service.name: "ai" and event.dataset: "ai.application"
user.id: "<uuid>"
event.outcome: "failure"
event.type: "access"
```

## Related pages

- [Observability and ELK Operations](../devops/observability-and-elk.md)
- [Runbooks, Backup, and Recovery](../devops/runbooks-and-backup.md)
- [Django Backend Architecture](backend.md)
- [FastAPI AI Service Architecture](ai-service.md)
