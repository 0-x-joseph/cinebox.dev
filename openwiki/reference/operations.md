---
type: reference
title: Operations and Troubleshooting
description: Day-2 runbook for starting, verifying, inspecting, and recovering the CineBox Compose stack, including Celery outbox, GDPR exports, seeds, logs, and destructive reset warnings.
tags: [operations, runbook, troubleshooting, docker-compose, celery, backups]
sources:
  - id: openwiki-source-0928d1bb442512aeb429778e
    resource: repo://apps/ai/app/api/health.py
  - id: openwiki-source-374c6a250af3012fde5a920c
    resource: repo://apps/ai/Makefile
  - id: openwiki-source-97451c3bf53ad003853b355a
    resource: repo://backend/apps/ai_gateway/services/interactions.py
  - id: openwiki-source-f28c4dc7613b0dc36454d42e
    resource: repo://backend/apps/demo_data/management/commands/cleanup_seed.py
  - id: openwiki-source-79d9ff6e716595ad62e1ed0b
    resource: repo://backend/apps/demo_data/management/commands/seed_demo.py
  - id: openwiki-source-bc3fc35025ec93ceae59f5bb
    resource: repo://backend/apps/gdpr/services/exports.py
  - id: openwiki-source-87c8829ee0671ea56572dec9
    resource: repo://backend/apps/gdpr/tasks.py
  - id: openwiki-source-e71e0dfbf13125a8969c024b
    resource: repo://backend/apps/health/services.py
  - id: openwiki-source-e40a75bb94424c151919592f
    resource: repo://backend/apps/health/views.py
  - id: openwiki-source-c208df2f15ff8e54b2abe72f
    resource: repo://backend/core/beat.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-54c42b3fc23534d2132942d3
    resource: repo://docker-compose.ai-full.yml
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
  - id: openwiki-source-2c3f3e04e6559b07f187ac33
    resource: repo://makefile
  - id: openwiki-source-649d010b832a1fd402507ad3
    resource: repo://monitoring/elk/logstash/pipeline/logstash.conf
  - id: openwiki-source-f3e4305791c8d8309bd9f0bc
    resource: repo://monitoring/elk/setup/elasticsearch-setup.sh
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
---

# Operations and Troubleshooting

This runbook assumes the root Compose stack and the root `makefile`. Commands are run from the repository root unless
noted. `make reset-data` and any `docker compose down -v` are destructive: they delete named volumes and therefore the
application database, AI catalog, object storage, Grafana state, and Elasticsearch data.

Detailed operational pages:

| Area | Page |
|---|---|
| Full symptom → diagnosis → fix runbooks, backups, restores | [Runbooks, Backup, and Recovery](../devops/runbooks-and-backup.md) |
| Compose services, dependencies, healthchecks, volumes | [Compose Topology and Startup](../devops/compose-topology.md) |
| Prometheus alerts, Grafana panels, Kibana/ILM | [Observability and ELK Operations](../devops/observability-and-elk.md) |
| SeaweedFS identities, bucket policy, seed restore | [Object Storage and Seed Data](../devops/storage-and-seeds.md) |
| nginx locations, TLS, SSE/WebSocket routing | [Nginx Edge and TLS](../devops/nginx-and-tls.md) |
| Variables changed during recovery | [Configuration Reference](configuration.md) |

## First-line commands

| Command | Touches | Use |
|---|---|---|
| `docker compose ps -a` | Read-only | Container state, health, exit codes |
| `docker compose logs --tail=200 api` | Read-only | API errors, ECS access/failure logs |
| `docker compose logs --tail=200 worker beat` | Read-only | Celery task failures and scheduler |
| `docker compose logs --tail=200 ai-api` | Read-only | AI retrieval/LLM/JIT errors |
| `docker compose logs --tail=200 nginx` | Read-only | 502/504 routing problems |
| `make ps` | Read-only | Same as compose ps |
| `make logs` | Read-only | Follow all logs |
| `make migrate` | Mutates DB schema + bucket policy | Re-run the one-shot migrate/bootstrap job |
| `make test` | Runs tests inside `api` and `ai-api` | Verify a deployment |
| `make down` | Stops containers, preserves volumes | Normal stop |
| `make restart` | Restarts containers | Reload code/env in an existing container (env changes need recreate) |
| `make clean` | Down + orphan removal | Remove stale containers |
| `make reset-data` | **Deletes all named volumes** | Full local reset; requires typing `DELETE` |

Changing `.env` does not update a running container. Use `docker compose up -d --force-recreate <service>` (or
`make up`) after editing configuration.

## Health verification

```bash
# Container status and health
docker compose ps

# Django readiness (database, three Redis instances, AI /ai/health)
docker compose exec -T api \
  python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/api/v1/health/ready/', timeout=20).status == 200"

# AI readiness (pgvector + non-empty catalog; Redis may be degraded)
docker compose exec -T ai-api \
  python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/health/ready', timeout=5).status == 200"

# Celery worker; root beat has no healthcheck (see below)
docker compose exec -T worker celery -A core inspect ping
docker compose exec -T worker celery -A core inspect stats
# Only in the backend-local Compose variant, where beat runs core.beat:
# docker compose exec -T beat python -m core.beat

# Redis
docker compose exec -T redis-cache redis-cli ping
docker compose exec -T redis-celery redis-cli ping
docker compose exec -T redis-channels redis-cli ping
docker compose exec -T ai-redis redis-cli ping

# Object storage gateway
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8333/
```

Backend readiness returns a per-check map for `database`, `redis_cache`, `redis_celery`, `redis_channels`, and
`ai_service`. A degraded AI response stays ready with rate limiting bypassed; a required dependency failure returns 503.
The Compose healthcheck allows 20 seconds for the request inside a 25-second timeout. The full symptom runbooks and
backup/restore procedures are in [Runbooks, Backup, and Recovery](../devops/runbooks-and-backup.md), with topology and
container-build notes in the `docs/devops/` set.

The root `beat` service disables its Compose healthcheck. The `core.beat` probe (`python -m core.beat`) checks the PID, a
90-second scheduler heartbeat, and broker connectivity, but it only applies where beat runs `HeartbeatScheduler` — the
`backend/docker-compose.yml` variant, not the root `celery beat` container.

## Symptom → diagnosis → fix

| Symptom | Diagnose | Likely cause | Fix |
|---|---|---|---|
| `BackendDown` alert / API unhealthy | `docker compose ps api`, `docker compose logs api`, readiness payload (check database/redis_*/ai_service) | DB/Redis/AI unreachable, pending migration, bad settings, crash loop | Fix dependency or settings; `make migrate`; recreate `api` |
| `AIServiceDown` alert / AI 503 | `docker compose logs ai-api`, `/health/ready` | `ai-db` unhealthy, pgvector missing, empty `catalog_items`, model image broken | Check `ai-db`; restore seed or run ingestion; rebuild `ai-api` |
| `PostgreSQLDown` | `backend-postgres-exporter` logs, `pg_isready` | DB container down, credentials, disk full | Restart `backend-db`; check volume/disk; restore from dump |
| `RedisDown` | exporter logs, `redis-cli ping`, `docker compose logs redis-*` | Redis container down, memory/OOM, eviction policy mistake | Restart the specific Redis; do not merge broker/channels into an LRU instance |
| AI chat returns 502/504 | `docker compose logs api ai-api`, nginx logs | AI provider timeout, AI service down, SSE proxy buffering | Verify `AI_SERVICE_URL`, provider keys, and `/api/v1/ai/` nginx buffering |
| AI chat returns 401 | Django user session, `AI_SERVICE_SECRET` match, internal token TTL | Missing/expired user token; secret mismatch | Re-login; ensure the same `AI_SERVICE_SECRET` in both services; recreate both containers |
| `429` on chat or JIT recommendations | AI logs `rate_limit.*`, Redis | Per-user chat limit (10/min) or per-IP JIT limit (30/min, default) | Wait for `Retry-After`; raise limits only if capacity allows |
| Avatar/static 403 or broken images | nginx logs, SeaweedFS bucket policy, `bootstrap_bucket_policy --dry-run` | Policy not applied, wrong S3 keys, `SEAWEEDFS_ASSET_HOST`/protocol mismatch | Re-run `make migrate`; verify bucket policy and public prefixes |
| GDPR download 404/500 | `docker compose logs worker api`, `ExportRequest` row, S3 object | Build failed, object expired/purged, `SEAWEEDFS_PUBLIC_URL` wrong for presigning | Re-request export; inspect `ExportRequest.status/error`; correct public URL |
| Outbox not delivering | `Interaction` counts, worker logs, `celery inspect active` | Worker down, broker full/noeviction, AI unreachable, attempts saturated | Restart worker; fix AI; reset eligible rows after AI recovery |
| Notifications missing | `Notification` rows, signal logs, block rows | Self-action/block suppression, duplicate event constraint | Verify actor != recipient and no block; check `unique_notification_event` |
| Beat tasks not running | `python -m core.beat`, beat logs, broker | Stale heartbeat, PID mismatch, broker unreachable | Restart `beat`; check `/app/run/celery` permissions; recreate container |
| WebSocket closes 4401 | Browser cookies, `ALLOWED_HOSTS`, proxy path | Missing `access-token` cookie, origin rejected, wrong host, expired token | Sign in again; use the documented host consistently; check `AllowedHostsOriginValidator` |
| Frontend pages 502 | Next logs, `BACKEND_ORIGIN` | API hostname unreachable from the frontend container | Set `FRONTEND_BACKEND_ORIGIN`/`BACKEND_ORIGIN` correctly and recreate `front-end` |
| Login loop / CSRF 403 | Browser cookies, `CSRF_TRUSTED_ORIGINS`, `JWT_AUTH_SECURE` | Origin not trusted, Secure cookies over HTTP, cookie path collision | Use HTTPS or `JWT_AUTH_SECURE=false` for local HTTP; add the origin to CSRF settings |
| Grafana/Prometheus empty | `docker compose ps prometheus grafana`, targets page | Exporter down, scrape target unavailable | Fix target; check `http://localhost:9090/targets` |
| Kibana has no logs | `docker compose logs logstash`, index pattern | Logstash volume mount, Elasticsearch auth/disk watermark | Check `cinebox-logstash-*`, logstash pipeline errors, ES disk |

## Celery and the AI outbox

`drain_outbox` runs every 10 seconds: it selects up to 500 eligible rows, groups them by `user_id`, sets a 120-second
claim token, and dispatches one `deliver_user_batch` per user. Delivery marks rows `delivered` only after the upstream
import succeeds. On failure `attempts` increments and `available_at` becomes `now + 30 * 2**attempts`; after **5**
attempts the row is permanently ineligible unless an operator resets it. A success followed by a crash before the
`delivered` update can re-send the batch (at-least-once). There is no dead-letter queue or alert.

Inspect:

```bash
docker compose exec -T api python manage.py shell -c "
from apps.ai_gateway.models import Interaction
from django.utils import timezone
print('pending', Interaction.objects.filter(delivered=False).count())
print('saturated', Interaction.objects.filter(delivered=False, attempts__gte=5).count())
print('active leases', Interaction.objects.filter(claimed_until__gt=timezone.now(), processing=True).count())
"
```

Manually drain (safe when the worker is healthy):

```bash
docker compose exec -T api python manage.py shell -c "
from apps.ai_gateway.tasks import drain_outbox
print(drain_outbox())
"
```

Requeue saturated rows only after the AI service is healthy:

```bash
docker compose exec -T api python manage.py shell -c "
from apps.ai_gateway.models import Interaction
from django.utils import timezone
rows = Interaction.objects.filter(delivered=False, attempts__gte=5)
print(rows.update(attempts=0, available_at=timezone.now(), claim_token=None, claimed_until=None, processing=False))
"
```

Do not reset a row whose `claimed_until` is still in the future and `processing=True`; that lease belongs to an active
worker. Full lease/fencing behavior: [AI Gateway Backend](../backend/ai-gateway.md); operational steps:
[Runbooks, Backup, and Recovery](../devops/runbooks-and-backup.md).

## GDPR export lifecycle

- Request: `POST /api/v1/gdpr/` creates a `pending` `ExportRequest` and queues `build_export`.
- Build: up to 3 retries with 30/60/120-second backoff and a 900-second hard limit; a final failure marks the row
  `failed`.
- Link email: `send_export_link_email` retries up to 3 times.
- Expiry: `purge_expired_exports` runs every 300 seconds, deletes up to 100 expired objects/rows per run, and is safe to
  invoke manually.
- Revoke: `DELETE /api/v1/gdpr/<uuid>/revoke/` deletes the object and row immediately.

Inspect:

```bash
docker compose exec -T api python manage.py shell -c "
from apps.gdpr.models import ExportRequest
from django.utils import timezone
print(list(ExportRequest.objects.values('id','user_id','status','expires_at','error')[:10]))
print('expired', ExportRequest.objects.filter(expires_at__lte=timezone.now()).count())
"
```

Run the purge manually:

```bash
docker compose exec -T worker celery -A core call apps.gdpr.tasks.purge_expired_exports
```

Full lifecycle and archive contents: [GDPR and Demo Data Backend](../backend/gdpr-and-demo-data.md).

## Database operations

```bash
# Migration state
docker compose exec -T api python manage.py showmigrations --plan
docker compose exec -T api python manage.py migrate --noinput

# Django shell
docker compose exec -T api python manage.py shell

# Backend SQL
docker compose exec -T backend-db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'

# AI SQL
docker compose exec -T ai-db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

`make catalog-status` runs `SELECT count(*) FROM catalog_items` against the AI database, but its SQL hardcodes the
database name `cinesphere_ai`; confirm the value of `POSTGRES_DB` first. If the root `.env` uses a different name, use
the `psql` command above.

Backups are not automated by Compose. For a local snapshot:

```bash
docker compose exec -T backend-db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > backend-$(date +%F).sql.gz
docker compose exec -T ai-db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > ai-$(date +%F).sql.gz
```

The AI stack can also be rebuilt from its seed (`make up` small or `make up-full` full), but that discards runtime
interactions/conversations. Elasticsearch snapshots are written to SeaweedFS; Grafana/Prometheus data are local volumes
and need separate volume backup if dashboard history matters.

## Seeds and catalog modes

| Command | Effect |
|---|---|
| `make up` | Start the stack with the small (~6.3k title) AI seed; restores only into an empty `data/pgdata` |
| `make up-full` | Download/check the full seed, then start with `docker-compose.ai-full.yml` and `data/pgdata-full` |
| `make seed-download` | Download the full seed via `apps/ai/scripts/download_seed.py` (checksum verification) |
| `make catalog-status` | Count AI catalog rows (see database-name caveat above) |
| `docker compose exec -T api python manage.py seed_demo --label launch-demo --users 24` | Seed demo users/content in the backend DB |
| `docker compose exec -T api python manage.py cleanup_seed --label launch-demo` | Remove a seed batch's owned records |

The AI database restores a seed only when its data directory is empty. Root `make up-full` uses `data/pgdata-full`;
the standalone `apps/ai` `make up-full` uses `data/pgdata` and warns when it is non-empty. To switch modes from scratch,
remove the relevant data directory (or use the documented reset) before starting. Do not remove a volume while
containers are running.

## Disk, logs, and resets

```bash
docker system df
docker image prune -f
docker buildx prune -af
```

Logs are in named volumes: `backend_logs` (`/app/logs/app.log`), `ai_logs` (`data/logs/ai.log`), `worker_logs`,
`beat_logs`, and `logstash_data`. Kibana uses the `cinebox-logstash-*` index pattern with 30-day ILM deletion; daily
snapshots retain up to 90 days in SeaweedFS. Panel/alert/pipeline detail:
[Observability and ELK Operations](../devops/observability-and-elk.md). Note that Logstash currently globs
`app.log*` for worker/beat while those containers write `worker.log`/`beat.log`.

**Destructive reset:** `make reset-data` asks for `DELETE`, then runs `docker compose down -v --remove-orphans`. It
deletes `pgdata`, `object_storage_data`, `elasticsearch_data`, Grafana/Prometheus data, Redis volumes, and all log
volumes. AI `data/pgdata*` directories are bind mounts and are **not** removed by `down -v`; delete them separately only
after stopping `ai-db`. There is no undo.

## Log and dashboard quick reference

| Resource | Location |
|---|---|
| API / AI / nginx logs | `docker compose logs -f <service>` |
| Grafana | `http://localhost:3002` → `CineBox Services Overview` |
| Prometheus targets/alerts | `http://localhost:9090/targets`, `/alerts` |
| Alertmanager | `http://localhost:9093` |
| Kibana | `http://localhost:5601` → `cinebox-logstash-*` |
| Elasticsearch | `http://localhost:9200` (local only) |
| SeaweedFS S3 | `http://127.0.0.1:8333` (local only) |

## Related pages

- [Runbooks, Backup, and Recovery](../devops/runbooks-and-backup.md) — full diagnosis/fix procedures and backups.
- [Compose Topology and Startup](../devops/compose-topology.md) — services, dependencies, volumes.
- [Observability and ELK Operations](../devops/observability-and-elk.md) — metrics, alerts, log pipeline.
- [Object Storage and Seed Data](../devops/storage-and-seeds.md) — S3 identities, bucket policy, seed modes.
- [Deployment and Infrastructure](../architecture/infrastructure.md) — service topology and CI.
- [Configuration Reference](configuration.md) — variables changed during recovery.
- [Quickstart](../quickstart.md) — first-run setup.
