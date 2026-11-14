---
type: reference
title: Observability and ELK Operations
description: Operational detail for Prometheus targets/alerts, Grafana provisioning and panels, Alertmanager/Discord, ECS log fields, Logstash transforms, Elasticsearch ILM/SLM, Kibana setup, and health signals.
tags: [devops, observability, prometheus, grafana, alertmanager, elk, elasticsearch, kibana]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-0928d1bb442512aeb429778e
    resource: repo://apps/ai/app/api/health.py
  - id: openwiki-source-94430a0486611d75c190e66e
    resource: repo://apps/ai/app/core/telemetry.py
  - id: openwiki-source-e71e0dfbf13125a8969c024b
    resource: repo://backend/apps/health/services.py
  - id: openwiki-source-e40a75bb94424c151919592f
    resource: repo://backend/apps/health/views.py
  - id: openwiki-source-8a8e6affdd5ce819d594e1ca
    resource: repo://backend/core/logging.py
  - id: openwiki-source-608014c17b77ec6bbac0cd9e
    resource: repo://backend/core/middlewares.py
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

# Observability and ELK Operations

Metrics are scraped by Prometheus from both applications and five exporters, visualized in a provisioned Grafana
dashboard, and alerted through Alertmanager to Discord. Logs are ECS JSON (or Celery text) shipped by Logstash into daily
Elasticsearch indices with ILM retention and SeaweedFS snapshots. Health endpoints provide the container-level signals.

## Prometheus scrape targets

`monitoring/prometheus/prometheus.yml` uses a 15-second scrape and evaluation interval.

| Job | Target | Metrics |
|---|---|---|
| `prometheus` | `localhost:9090` | Self |
| `backend` | `api:8000/metrics` | `django_prometheus` HTTP/DB/cache metrics |
| `ai` | `ai-api:8000/metrics` | `ai_http_requests_total`, `ai_http_request_duration_seconds`, process metrics |
| `backend-postgres` | `backend-postgres-exporter:9187` | `pg_*` |
| `ai-postgres` | `ai-postgres-exporter:9187` | `pg_*` |
| `redis-cache` | `redis-cache-exporter:9121` | `redis_*` |
| `redis-celery` | `redis-celery-exporter:9121` | `redis_*` |
| `ai-redis` | `ai-redis-exporter:9121` | `redis_*` |

The Django metrics include `django_http_requests_total_by_method_total`,
`django_http_responses_total_by_status_view_method_total`, and
`django_http_requests_latency_seconds_by_view_method_bucket`. The AI middleware records
`ai_http_requests_total{method,route,status_code}` and `ai_http_request_duration_seconds{method,route}`, skips
`/metrics` self-scrapes, and labels unmatched routes `unmatched`. Exporters provide `pg_up`,
`pg_stat_database_numbackends`, `pg_settings_max_connections`, `pg_stat_database_deadlocks`, `redis_up`,
`redis_keyspace_hits/misses`, `redis_memory_*`, `redis_evicted_keys_total`, and process metrics.

## Alert rules

`monitoring/prometheus/alerts.yml`:

| Alert | Expression | For | Severity |
|---|---|---|---|
| `BackendDown` | `up{job="backend"} == 0` | 2m | critical |
| `AIServiceDown` | `up{job="ai"} == 0` | 2m | critical |
| `PostgreSQLDown` | `pg_up == 0` | 2m | critical |
| `RedisDown` | `redis_up == 0` | 2m | warning |
| `BackendHigh5xxRate` | `sum(rate(django_http_responses_total_by_status_view_method_total{status=~"5.."}[5m])) / sum(rate(...[5m])) > 0.05` | 5m | warning |
| `AIHigh5xxRate` | `sum(rate(ai_http_requests_total{status_code=~"5.."}[5m])) / sum(rate(ai_http_requests_total[5m])) > 0.05` | 5m | warning |

Alertmanager:

```yaml
route:
  receiver: discord
  group_by: [alertname, job]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 4h
receivers:
  - name: discord
    discord_configs:
      - webhook_url_file: /run/secrets/discord_webhook_url
        send_resolved: true
```

Compose mounts `.secrets/discord_webhook_url` as the Docker secret. Alertmanager is on `127.0.0.1:9093`.

## Grafana

Provisioning:

- `monitoring/grafana/provisioning/datasources/prometheus.yml`: default Prometheus at `http://prometheus:9090`, uid
  `PBFA97CFB590B2093`, non-editable.
- `monitoring/grafana/provisioning/dashboards/dashboards.yml`: provider `MoniDashboards`, folder `monitoring`, file
  provider at `/var/lib/grafana/dashboards`, update every 10 s, deletion allowed.

`monitoring/grafana/dashboards/services-overview.json` is `CineBox Services Overview` using the newer Grafana dashboard
schema (`apiVersion`, `kind: Dashboard`, `spec.elements`). 17 panels:

| Area | Panels |
|---|---|
| Availability | Application and database availability (`up`, `pg_up`, `redis_up`) |
| Traffic | Backend request rate, AI request rate |
| Errors | Backend 5xx percentage, AI 5xx percentage |
| Latency | Backend p95 by view, AI p95 by route |
| Process | Resident memory MiB, CPU cores |
| PostgreSQL | Connections, connection utilization, deadlocks last 5m |
| Redis | Cache hit ratio, memory usage, memory utilization, hits/misses per second, evictions last 5m |

Grafana is on `127.0.0.1:3002`, admin login from `GF_SECURITY_ADMIN_USER/PASSWORD`, anonymous access/signup disabled.

## Log shipping

```mermaid
flowchart LR
    API["api / stdout + /app/logs/app.log"] --> LS["logstash"]
    AI["ai-api / stdout + data/logs/ai.log"] --> LS
    Worker["worker (/app/logs/worker.log)"] --> LS
    Beat["beat (/app/logs/beat.log)"] --> LS
    TCP["TCP :5000 JSON"] --> LS
    LS -->|"cinebox-logstash-YYYY.MM.dd"| ES[("Elasticsearch")]
```

`monitoring/elk/logstash/pipeline/logstash.conf`:

- TCP input on 5000, `codec => json`.
- File inputs: `/logs/backend/app.log*`, `/logs/ai/ai.log*`, `/logs/worker/app.log*`, `/logs/beat/app.log*`.
- Worker/beat plain-text Celery lines are grokked:
  `^[timestamp: LEVEL/process] message`, lowercased level, timestamp parsed to `@timestamp`, `celery` field removed.
- Adds `service.name` `backend-worker`/`backend-beat` and `event.dataset` `backend.celery.worker`/`backend.celery.beat`.
- Adds `source: logstash`.
- Elasticsearch output index `cinebox-logstash-%{+YYYY.MM.dd}`, user `elastic`, password `${ELASTIC_PASSWORD}`.
- Also prints rubydebug to stdout.

Django and AI emit ECS JSON to stdout and rotating files. Their log documents include `@timestamp`, `ecs.version`,
`log.level/logger/origin`, `service.name/environment`, host/process, `event.dataset`, `http.request.id/method`,
`url.path/original/query`, client IP, user agent, verified `user.id`, status, `event.duration` ns, outcome, error fields,
and response bytes (omitted for streaming SSE). Query strings redact credential-like keys (`token`, `api_key`, `password`,
`secret`, `code`, `state`, …).

**Filename mismatch:** the worker writes `/app/logs/worker.log` and beat writes `/app/logs/beat.log`, while Logstash reads
`/logs/worker/app.log*` and `/logs/beat/app.log*`. Unless the files are renamed or the pipeline globs are changed, worker
and beat logs are not ingested by the file inputs. Verify with `docker compose exec logstash ls /logs/worker
/logs/beat`.

Health probes are skipped from backend access and slow-request logs by `core.middlewares.is_health_request` and suppressed
from AI disk/console logs, but are still counted in Prometheus/telemetry metrics.

## Elasticsearch retention and snapshots

`monitoring/elk/setup/elasticsearch-setup.sh` waits for Elasticsearch, sets the `kibana_system` password, then creates:

| Item | Setting |
|---|---|
| ILM `cinebox-logs-30d` | hot phase empty, delete at 30 days |
| Index template `cinebox-logs-template` | pattern `cinebox-logstash*`, 1 shard, 0 replicas, ILM policy |
| Snapshot repo `cinebox-snapshots` | type `s3`, bucket `cinebox-elasticsearch-snapshots`, client `seaweed`, base path `elasticsearch-archives` |
| SLM `cinebox-daily-log-archive` | daily 02:00, indices `cinebox-logstash*`, no global state, expire 90d, min 7, max 90 |

`monitoring/elk/elasticsearch/elasticsearch.yml` sets network host, SeaweedFS S3 endpoint
`http://object-storage:8333`, region `us-east-1`, path-style access. `s3-entrypoint.sh` runs before Elasticsearch to make
the client config effective. `kibana-setup` imports `monitoring/elk/kibana/cinebox.ndjson` with overwrite after Kibana is
ready.

## Kibana queries

```text
service.name: "backend" and event.dataset: "backend.application"
service.name: "ai" and event.dataset: "ai.application"
user.id: "<uuid>"
event.outcome: "failure"
event.type: "access"
service.name: "backend-worker" or service.name: "backend-beat"
```

## Health signals

| Service | Probe |
|---|---|
| `api` | `/api/v1/health/ready/` (database, `redis_cache`, `redis_celery`, `redis_channels`, AI `/ai/health`) |
| `ai-api` | `/health/ready` (DB/vector/catalog; Redis degraded) |
| `backend-db` | `pg_isready` |
| `ai-db` | `pg_isready` |
| `redis-*` | `redis-cli ping` |
| `worker` | `celery -A core inspect ping` |
| `beat` | disabled in root Compose; `python -m core.beat` in backend-local |
| `object-storage` | master HTTP + S3 gateway 200/400/403 |
| `front-end` | Node `fetch('/')` |
| `nginx` | waits for api/front health, no own healthcheck |

The backend readiness/detailed probes are public, never cached, and perform short-timeout dependency checks: database
`SELECT 1`, Redis `PING` on all three instances, and AI `/ai/health` without internal credentials. `degraded` AI remains
ready; an unavailable required dependency returns 503 with generic details. The `api` healthcheck allows 20 seconds for the
request inside a 25-second Compose timeout.

## Symptom → signal

| Symptom | Check |
|---|---|
| `BackendDown` | `docker compose ps api`; `/api/v1/health/ready/`; API logs |
| `AIServiceDown` | `pip`/`ai-api` logs; `/health/ready` dependencies |
| `PostgreSQLDown` | exporter logs; `pg_isready`; disk |
| `RedisDown` | `redis-cli ping`; memory/eviction |
| 5xx spike | Grafana 5xx percentage and p95; Kibana `event.outcome:failure` |
| Chat slow/timing out | AI p95 route, `llm.*` logs, nginx AI timeout |
| No logs in Kibana | Logstash container, volume mounts, Elasticsearch disk/watermark, index pattern |
| Beat not running | heartbeat age, broker ping, beat logs |
| Missing metrics | target up; `/metrics` direct from service network |

## Related pages

- [Observability and Logging](../architecture/observability.md) — hub summary.
- [Compose Topology and Startup](compose-topology.md) — service/health definitions.
- [Runbooks, Backup, and Recovery](runbooks-and-backup.md) — remediation.
