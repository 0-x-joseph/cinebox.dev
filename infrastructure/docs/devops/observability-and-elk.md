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

Health probes are skipped from backend access logs and suppressed from AI disk/console logs but still counted in
telemetry/metrics.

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
| `api` | `/api/v1/health/ready/` (DB/cache/migrations) |
| `ai-api` | `/health/ready` (DB/vector/catalog; Redis degraded) |
| `backend-db` | `pg_isready` |
| `ai-db` | `pg_isready` |
| `redis-*` | `redis-cli ping` |
| `worker` | `celery -A core inspect ping` |
| `beat` | disabled in root Compose; `python -m core.beat` in backend-local |
| `object-storage` | master HTTP + S3 gateway 200/400/403 |
| `front-end` | Node `fetch('/')` |
| `nginx` | waits for api/front health, no own healthcheck |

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

## What these signals do and do not prove

- `up` means Prometheus scraped a target; it does not prove application readiness. AI can expose metrics while
  `/health/ready` returns 503 for an empty catalog.
- `pg_up` and `redis_up` describe database reachability from the exporter. Exporter failure is different: check its
  `up` series. There are four Redis instances but only three Redis exporters; Channels is not scraped.
- Missing series can disappear from the availability panel instead of producing a red tile. `noValue` does not create
  a tile for an absent series. The current alert file has no separate database-exporter scrape-failure rule or explicit
  missing-target rules. Treat these as coverage gaps, not implemented features.
- `process_*` on exporter jobs measures the exporter process, not PostgreSQL/Redis server or container resources.
- CPU `rate(process_cpu_seconds_total[5m])` is cores used, not a percentage. Memory is resident process memory.
- The resource gauges have automatic maxima, not capacity limits. Historical `lastNotNull` reductions can retain old
  values. They should not be interpreted as current capacity or health guarantees.
- Backend and AI p95 include health/monitoring traffic where instrumented. AI middleware measures until the response
  is returned; it does not measure completion of a streamed answer. Histogram p95 is an estimate, not an exact timer.
- Redis maxmemory of zero means no configured Redis limit; omit its utilization percentage rather than label it 0%.
- Five-minute deadlock/eviction increases are rolling estimates and can be fractional. Zero evictions under a
  `noeviction` policy does not prove there is no memory pressure.

## Verify alerts in layers

1. Check syntax with `docker compose exec -T prometheus promtool check rules /etc/prometheus/alerts.yml`.
2. Use `promtool test rules` with fixtures for failure duration, recovery, zero traffic and missing series. Syntax
   validation alone does not establish correct behavior. These tests are recommended; no passing run is claimed here.
3. In a planned local test, verify an alert becomes pending then firing, reaches Alertmanager, and reaches Discord.
   Verify the resolved notification too. Coordinate before stopping services or sending test notifications.
4. A synthetic alert sent directly to Alertmanager tests routing/delivery, but not Prometheus rule evaluation.

## Dashboard missing after recreation

Inspect `docker compose logs grafana` for provisioning errors. An exported v2 dashboard can retain a folder UID from
another Grafana database. If it differs from the provider folder UID, provisioning rejects the dashboard.
For a portable file, retain the stable `metadata.name` and remove server-generated UID/resourceVersion/generation,
timestamps and folder/manager/source annotations. Let the file provider select the folder. Preserve `spec` and the
Prometheus datasource UID. The current JSON again contains exported metadata: inspect it before a clean deployment.

Refresh after the ten-second provisioning interval and verify the dashboard exists in the `monitoring` folder.


## Related pages

- [Observability and Logging](../../openwiki/architecture/observability.md) — hub summary.
- [Compose Topology and Startup](compose-topology.md) — service/health definitions.
- [Runbooks, Backup, and Recovery](runbooks-and-backup.md) — remediation.
