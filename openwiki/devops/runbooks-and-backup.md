---
type: reference
title: Runbooks, Backup, and Recovery
description: Operational runbooks for health, Celery/outbox, GDPR exports, database/Redis/S3/AI/email/ELK failures, backups and restores, destructive resets, and escalation signals.
tags: [devops, runbook, troubleshooting, backup, restore, celery, gdpr, elk]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-0928d1bb442512aeb429778e
    resource: repo://apps/ai/app/api/health.py
  - id: openwiki-source-371bdd310650204a73bba336
    resource: repo://apps/ai/app/services/llm.py
  - id: openwiki-source-374c6a250af3012fde5a920c
    resource: repo://apps/ai/Makefile
  - id: openwiki-source-555ae95071efa260695b7326
    resource: repo://backend/apps/ai_gateway/models.py
  - id: openwiki-source-07640f2bf2964ae3c6e47607
    resource: repo://backend/apps/ai_gateway/services/chat.py
  - id: openwiki-source-97451c3bf53ad003853b355a
    resource: repo://backend/apps/ai_gateway/services/interactions.py
  - id: openwiki-source-038cf686e3fec5a5250a4f97
    resource: repo://backend/apps/chat/consumers.py
  - id: openwiki-source-95b448254fe546d1ba9c9ca4
    resource: repo://backend/apps/chat/middleware.py
  - id: openwiki-source-bc3fc35025ec93ceae59f5bb
    resource: repo://backend/apps/gdpr/services/exports.py
  - id: openwiki-source-87c8829ee0671ea56572dec9
    resource: repo://backend/apps/gdpr/tasks.py
  - id: openwiki-source-e71e0dfbf13125a8969c024b
    resource: repo://backend/apps/health/services.py
  - id: openwiki-source-e40a75bb94424c151919592f
    resource: repo://backend/apps/health/views.py
  - id: openwiki-source-97e04711b96681c627ec19a9
    resource: repo://backend/apps/users/management/commands/bootstrap_bucket_policy.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
  - id: openwiki-source-00b3214d059d7a24dca31843
    resource: repo://infrastructure/nginx/nginx.conf
  - id: openwiki-source-2c3f3e04e6559b07f187ac33
    resource: repo://makefile
  - id: openwiki-source-649d010b832a1fd402507ad3
    resource: repo://monitoring/elk/logstash/pipeline/logstash.conf
  - id: openwiki-source-f3e4305791c8d8309bd9f0bc
    resource: repo://monitoring/elk/setup/elasticsearch-setup.sh
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Runbooks, Backup, and Recovery

Commands run from the repository root. `make reset-data` and `docker compose down -v` are destructive to named volumes;
AI `data/pgdata*` directories are bind mounts and need separate handling.

## First response

```bash
docker compose ps -a
docker compose logs --tail=200 api
docker compose logs --tail=200 worker beat
docker compose logs --tail=200 ai-api
docker compose logs --tail=200 nginx
```

Health:

```bash
docker compose exec -T api \
  python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/api/v1/health/ready/', timeout=20).status == 200"

docker compose exec -T ai-api \
  python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/health/ready', timeout=5).status == 200"

docker compose exec -T worker celery -A core inspect ping
```

Backend readiness checks `database`, `redis_cache`, `redis_celery`, `redis_channels`, and `ai_service`. A `200` body
contains `ready`/`not_ready` per check; `503` means a required dependency failed. AI `degraded` remains ready (Redis rate
limiting bypassed). Failure details are intentionally generic, so use `docker compose logs` for the underlying cause. The
Compose healthcheck allows 20 seconds for this request inside a 25-second timeout.

`beat` health is disabled in root Compose. In backend-local Compose, `python -m core.beat` checks PID, <90 s heartbeat,
and broker.

## Symptom → diagnosis → fix

### API down / `BackendDown`

1. `docker compose ps api backend-db redis-cache redis-channels redis-celery`.
2. `docker compose logs api` for startup/migration/settings errors.
3. `GET /api/v1/health/ready/` from inside `api`; read the per-check map for `database`, `redis_cache`, `redis_celery`,
   `redis_channels`, or `ai_service`.
4. Check `migrate` exit status; `docker compose logs migrate`.
5. Verify DB creds/`ALLOWED_HOSTS`/Redis URLs and AI reachability from the API container.

Fix dependency/settings, `make migrate` if needed, then `docker compose up -d --force-recreate api`.

### AI down / `AIServiceDown`

1. `docker compose logs ai-api ai-db ai-redis`.
2. `/health/ready` dependency map.
3. `pg_isready` and `SELECT extversion FROM pg_extension WHERE extname='vector';`.
4. `SELECT count(*) FROM catalog_items;`.
5. Check image/model weights and `AI_SERVICE_SECRET` match.

An empty catalog or missing vector extension returns 503. Redis only degrades.

### PostgreSQL down

1. Exporter logs/`pg_isready`.
2. Disk space on the host and volume.
3. Backend DB: `docker compose logs backend-db`; AI DB: `ai-db`.
4. Do not delete volumes to “fix” a running DB without a backup.

### Redis down

1. `docker compose exec -T redis-cache redis-cli ping` (and celery/channels/ai-redis).
2. `docker compose logs redis-*`.
3. Check memory/eviction and host RAM.
4. Do not merge broker/channels into the LRU cache.

Effects: cache reads fall through; AI limits fail open; chat/presence may degrade; Celery stops consuming.

### Outbox not delivering

```bash
docker compose exec -T api python manage.py shell -c "
from apps.ai_gateway.models import Interaction
from django.utils import timezone
print('pending', Interaction.objects.filter(delivered=False).count())
print('saturated', Interaction.objects.filter(delivered=False, attempts__gte=5).count())
print('active leases', Interaction.objects.filter(claimed_until__gt=timezone.now(), processing=True).count())
"
```

1. `docker compose logs worker` for `AI delivery failed`.
2. `docker compose exec -T worker celery -A core inspect active`.
3. Verify `AI_SERVICE_URL` and `/ai/data/import` reachability.
4. Manual drain (only when worker healthy):
   ```bash
   docker compose exec -T api python manage.py shell -c "
   from apps.ai_gateway.tasks import drain_outbox
   print(drain_outbox())
   "
   ```
5. Requeue saturated rows after AI recovery:
   ```bash
   docker compose exec -T api python manage.py shell -c "
   from apps.ai_gateway.models import Interaction
   from django.utils import timezone
   print(Interaction.objects.filter(delivered=False, attempts__gte=5).update(
       attempts=0, available_at=timezone.now(),
       claim_token=None, claimed_until=None, processing=False))
   "
   ```
   Do not clear an active lease (`claimed_until > now`, `processing=True`) that belongs to a live worker.

Retries: attempt N schedules `30 * 2**N` seconds; 5 is terminal. Delivery is at-least-once.

### GDPR export stuck/failed

```bash
docker compose exec -T api python manage.py shell -c "
from apps.gdpr.models import ExportRequest
from django.utils import timezone
print(list(ExportRequest.objects.values('id','user_id','status','expires_at','error')[:10]))
print('expired', ExportRequest.objects.filter(expires_at__lte=timezone.now()).count())
"
```

- Pending too long: check `worker` logs/`build_export` retries; queue reachable.
- Failed: inspect `error`; request a new export (pending dedup does not reuse failed).
- Expired/missing: request new.
- Storage errors: check S3 credentials/bucket policy/`SEAWEEDFS_PUBLIC_URL`.

Manual purge:

```bash
docker compose exec -T worker celery -A core call apps.gdpr.tasks.purge_expired_exports
```

Revoke one: `DELETE /api/v1/gdpr/<uuid>/revoke/`.

### S3/avatar/static failures

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8333/
docker compose exec -T api python manage.py bootstrap_bucket_policy --dry-run
docker compose logs object-storage seaweed-setup
```

Common causes: policy not applied, wrong `S3_*` keys, `SEAWEEDFS_ASSET_HOST`/protocol mismatch, GDPR object expired.
Re-run `make migrate` to apply policy. Public reads should work only for `avatars/*`/`static/*`.

### AI chat/provider failures

- `502` before stream: AI service/network/auth/timeout. Check `api`/`ai-api` logs, `AI_SERVICE_URL`, secret.
- `429`: chat 10/min per user or JIT 30/min per IP. Respect `Retry-After`.
- Provider 429/outage: AI tries the other vendor, then returns a grounded catalog message. Check `llm.failed_over`,
  `llm.fallback_chain`.
- No API keys: `[MOCK]` response. Set `GEMINI_API_KEY`/`GROQ_API_KEY`.
- SSE buffering: verify nginx `/api/v1/ai/` has `proxy_buffering off` and Django/Next set no-buffer headers.

### Email/password reset failures

- `docker compose logs api worker` for SMTP errors.
- Verify `EMAIL_HOST/PORT/USER/PASSWORD`, TLS/SSL flags, `DEFAULT_FROM_EMAIL`.
- `EMAIL_CONFIRM_REDIRECT_BASE_URL`/`PASSWORD_RESET_*` must point at the SPA.
- Rate limiting may hide repeated resets; wait and retry.

### WebSocket closes 4401/4403/4404

- `4401`: missing/expired `access-token` cookie, wrong host/`ALLOWED_HOSTS`, or query-token use.
- `4403`: user not a participant.
- `4404`: conversation missing.
- Check nginx `/ws/` upgrade headers and `AllowedHostsOriginValidator`.

### ELK/Kibana

```bash
docker compose ps elasticsearch logstash kibana
docker compose logs logstash
curl -s -u "elastic:$ELASTIC_PASSWORD" http://127.0.0.1:9200/_cat/indices/cinebox-logstash-*?v
curl -s -u "elastic:$ELASTIC_PASSWORD" http://127.0.0.1:9200/_ilm/policy/cinebox-logs-30d
curl -s -u "elastic:$ELASTIC_PASSWORD" http://127.0.0.1:9200/_slm/policy/cinebox-daily-log-archive
```

Check Logstash volume mounts, index pattern `cinebox-logstash-*`, Elasticsearch disk/watermark. Worker/beat logs may be
missing because Logstash globs `app.log*` while the files are `worker.log`/`beat.log` (rename or fix the pipeline).

### Disk pressure

```bash
docker system df
docker image prune -f
docker buildx prune -af
```

Do not delete volumes to reclaim space. Elasticsearch snapshots and AI seeds are large; prune old images first.

## Backups

### PostgreSQL

```bash
docker compose exec -T backend-db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  | gzip > backend-$(date +%F).sql.gz

docker compose exec -T ai-db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  | gzip > ai-$(date +%F).sql.gz
```

For a consistent backup, stop writers (`api`, `worker`, `beat`) or use `pg_dump`’s snapshot semantics; do not copy the data
directory while PostgreSQL is running.

Restore into an empty target DB:

```bash
gunzip -c backend-2026-11-11.sql.gz \
  | docker compose exec -T backend-db sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB"'

gunzip -c ai-2026-11-11.sql.gz \
  | docker compose exec -T ai-db sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB"'
```

Then run migrations (`make migrate`) and verify health/catalog counts. The AI seed is not a substitute for a backup if
you need interactions/conversations.

### Object storage

SeaweedFS stores avatars/static, private GDPR archives, and Elasticsearch snapshots in `object_storage_data`. There is no
application-level backup job. Options:

- Stop `object-storage` and archive the named volume:
  ```bash
  docker compose stop object-storage
  docker run --rm -v tran_object_storage_data:/data -v "$PWD":/backup alpine \
    tar czf /backup/seaweedfs-$(date +%F).tgz -C /data .
  docker compose start object-storage
  ```
  Confirm the actual volume name with `docker volume ls` (Compose prefixes it with the project name).
- Or use SeaweedFS/S3 tooling to copy buckets to another endpoint.

GDPR objects are short-lived; backing them up prolongs personal-data retention, so exclude `gdpr-private-data` unless
there is a legal reason. Elasticsearch snapshots are already in the snapshot bucket; back up that bucket separately.

### Grafana/Prometheus/Alertmanager

Named volumes `grafana_data`, `prometheus_data`, `alertmanager_data`. Grafana dashboards/datasources are provisioned from
git; local users/annotations and Prometheus history are not. Back up `grafana_data` if local state matters; Prometheus
history can be regenerated.

### Elasticsearch

Snapshots are written daily at 02:00 to `cinebox-elasticsearch-snapshots` in SeaweedFS, retained 90 days (min 7/max 90).
Verify with `_slm/policy`. ILM deletes indices after 30 days, so snapshots are the longer-term copy. Back up the snapshot
bucket if the object-storage volume is not backed up.

## Reset and destructive operations

- `docker compose down -v` deletes **named** volumes: `pgdata`, object storage, Elasticsearch, Prometheus/Grafana,
  Alertmanager, Redis AOF, static/log volumes. AI `./data/pgdata*` bind mounts survive.
- `make reset-data` asks for `DELETE`, then runs `down -v --remove-orphans`.
- To reset AI catalog: stop `ai-db`, remove `data/pgdata` or `data/pgdata-full`, restart; the seed restores only when the
  directory is empty.
- Never delete a live DB/volume without a dump. There is no undo.

## Escalation signals

| Signal | Where |
|---|---|
| `BackendDown`, `AIServiceDown`, `PostgreSQLDown`, `RedisDown` | Alertmanager/Discord |
| 5xx rate | Grafana `CineBox Services Overview` |
| p95 latency | Grafana backend/AI panels |
| Outbox saturation | `Interaction` query above; worker logs |
| Export failures | `ExportRequest.error`, worker logs |
| Log errors | Kibana `cinebox-logstash-*`, `event.outcome:failure` |
| Disk | host `df`, `docker system df` |

## Related pages

- [Observability and ELK Operations](observability-and-elk.md)
- [Object Storage and Seed Data](storage-and-seeds.md)
- [Compose Topology and Startup](compose-topology.md)
- [Operations and Troubleshooting](../reference/operations.md)
