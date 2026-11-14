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
  python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/api/v1/health/ready/', timeout=5).status == 200"

docker compose exec -T ai-api \
  python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/health/ready', timeout=5).status == 200"

docker compose exec -T worker celery -A core inspect ping
```

`beat` health is disabled in root Compose. In backend-local Compose, `python -m core.beat` checks PID, <90 s heartbeat,
and broker.

## Symptom → diagnosis → fix

### API down / `BackendDown`

1. `docker compose ps api backend-db redis-cache redis-channels redis-celery`.
2. `docker compose logs api` for startup/migration/settings errors.
3. `GET /api/v1/health/ready/` from inside `api`.
4. Check `migrate` exit status; `docker compose logs migrate`.
5. Verify DB creds/`ALLOWED_HOSTS`/Redis URLs.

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

Run in Bash with pipeline failure detection. Keep dumps private and copy them off the host.

```bash
set -euo pipefail
umask 077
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
  | docker compose exec -T backend-db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" "$POSTGRES_DB"'

gunzip -c ai-2026-11-11.sql.gz \
  | docker compose exec -T ai-db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" "$POSTGRES_DB"'
```

Then run migrations (`make migrate`) and verify health/catalog counts. The AI seed is not a substitute for a backup if
you need interactions/conversations.

### Object storage

SeaweedFS stores avatars/static, private GDPR archives, and Elasticsearch snapshots in `object_storage_data`. There is no
application-level backup job. Options:

- Stop `object-storage` and archive the named volume:
  ```bash
  set -euo pipefail
  umask 077
  storage_container=$(docker compose ps -q object-storage)
  test -n "$storage_container"
  storage_volume=$(docker inspect "$storage_container" --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}')
  test -n "$storage_volume"
  docker volume inspect "$storage_volume" >/dev/null
  # Quiesce application/Elasticsearch writers before stopping storage.
  docker compose stop object-storage
  trap 'docker compose start object-storage' EXIT
  docker run --rm -v "$storage_volume":/data:ro -v "$PWD":/backup alpine \
    tar czf /backup/seaweedfs-$(date +%F).tgz -C /data .
  docker compose start object-storage
  trap - EXIT
  ```
  Confirm the actual volume name with `docker volume ls` (Compose prefixes it with the project name).
- Or use SeaweedFS/S3 tooling to copy buckets to another endpoint.

GDPR objects are short-lived; backing them up prolongs personal-data retention, so exclude `gdpr-private-data` unless
there is a legal reason. Elasticsearch snapshots are already in the snapshot bucket; back up that bucket separately.

### Grafana/Prometheus/Alertmanager

Named volumes `grafana_data`, `prometheus_data`, `alertmanager_data`. Grafana dashboards/datasources are provisioned from
git; local users/annotations and Prometheus history are not. Back up `grafana_data` if local state matters; Prometheus
history cannot be reconstructed after loss; restarting only collects future samples. Back up history if it matters.
Alertmanager state includes silences and notification state; preserving only its configuration does not preserve those.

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

## Catalog-only recovery

Use this when the AI catalog is empty but conversations/interactions must survive. This procedure is a documented
recovery option, not a claim that a restore drill has passed. Run from the repository root in Bash. Keep the backup
from the PostgreSQL section first. Do not run concurrently with another catalog import or JIT ingestion.

1. Verify catalog row counts and take a full live AI database dump. Stop AI request writers during the copy phase.
2. Create a new staging database; if the name already exists, stop and inspect it rather than overwriting it.
3. Restore the seed there, then copy only catalog data into the existing live schema, inside one transaction.

```bash
set -euo pipefail
umask 077
# First complete the AI pg_dump backup documented above.
docker compose exec -T ai-db sh -c \
  'createdb -U "$POSTGRES_USER" cinebox_seed_restore'
gzip -dc apps/ai/data/seed-full/cinebox_seed_full.sql.gz |
  docker compose exec -T ai-db sh -c \
  'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d cinebox_seed_restore' \
  > /tmp/cinebox-seed-restore.log 2>&1

# Quiesce AI request writers; verify the live catalog tables are empty before importing.
docker compose stop ai-api
docker compose exec -T ai-db sh -c \
  'pg_dump -U "$POSTGRES_USER" -d cinebox_seed_restore --data-only --no-owner --no-privileges \
    -t public.catalog_items -t public.catalog_item_genres \
    -t public.catalog_item_keywords -t public.catalog_item_people' |
  docker compose exec -T ai-db sh -c \
  'psql --single-transaction -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
docker compose start ai-api
```

If any command fails, stop, preserve its complete output and inspect the failure. A catalog-copy conflict rolls back
that copy transaction; it does not silently replace existing records. Restart `ai-api` after resolving failures if it
was stopped. Verify catalog counts, unchanged conversation/interaction counts, readiness and a real recommendation.
Keep the staging database until verification succeeds; remove it later deliberately to recover disk space.

## Recovery boundaries and acceptance checks

- `pg_dump` is consistent per database; two independent dumps are not one coordinated cross-service snapshot.
- A backup is not proven until restored into a separate target and checked for expected rows and usable features.
- Record backup location, checksum, restore duration and the amount of acceptable data loss (RPO) and downtime (RTO).
- Elasticsearch snapshots in the same SeaweedFS stack do not protect against losing the host or storage volume.
  Keep an independent off-host copy if host-loss recovery is required.
- Only Elasticsearch has an explicitly configured scheduled snapshot policy here. General database/monitoring backups
  remain manual procedures; do not claim automated full-stack disaster recovery.
- Shell examples using `$ELASTIC_PASSWORD` require it in the host shell; Compose reading `.env` does not export it to
  your terminal. Use container-side variables or load the required value privately without printing it.


## Related pages

- [Observability and ELK Operations](observability-and-elk.md)
- [Object Storage and Seed Data](storage-and-seeds.md)
- [Compose Topology and Startup](compose-topology.md)
- [Operations and Troubleshooting](../../openwiki/reference/operations.md)
