# CineBox deployment plan — OVHcloud VPS-4

**Status:** deployment design; the Compose and application changes below are pending implementation.
**Decision date:** 5 December 2026.
**Monthly budget:** €20–40, with the final total depending on VAT, backup tier, domain, email and AI usage.

## 1. Selected infrastructure

| Component | Decision |
| --- | --- |
| Hosting | One **OVHcloud VPS-4**, x86-64, with **8 vCores, 24 GB RAM and 200 GB NVMe** |
| Region | Select a standard OVH datacentre near the application's users; confirm regional availability when ordering |
| Operating system | Ubuntu 24.04 LTS |
| Deployment | Docker Engine and Docker Compose v2 |
| Public entrypoint | Existing Nginx reverse proxy, with automated Let's Encrypt certificates |
| Application | Next.js, Django/Daphne, FastAPI AI, Celery worker and Celery Beat |
| Data services | Both PostgreSQL databases, the four role-specific Redis services and SeaweedFS on the VPS |
| Monitoring and logs | **Grafana Cloud Free + one Grafana Alloy collector** |
| Backups | **OVHcloud automated VPS backups**; Premium is recommended for seven daily restore points |
| Release distribution | Commit-tagged images published to GitHub Container Registry (GHCR) |

One server keeps hosting and operations inexpensive while supporting persistent workers, WebSockets, streaming responses and CPU-based embedding models. Server maintenance and outages affect the entire application, so recovery is part of the deployment procedure.

### Budget

Prices checked on **5 December 2026** against the OVH Ireland/EUR catalogue, excluding VAT:

| Item | Cost / billing basis |
| --- | --- |
| VPS-4, month-to-month | **€23.49/month** |
| VPS-4, 12-month upfront commitment | €19.96/month equivalent; €239.52 paid for 12 months |
| Standard automated backup | Included with the VPS; one daily restore point |
| Premium automated backup | Paid add-on; confirm the **VPS-4-specific** amount in the OVH order/control panel |
| Grafana Cloud Free | €0 within its usage limits |
| Domain | Registrar/TLD-dependent; reserve approximately €1–2/month equivalent |
| SMTP and Gemini/Groq | Usage-dependent; set a separate allowance |

Use month-to-month billing initially. Calculate the total as:

```text
VPS price + selected OVH backup option + domain + email/AI usage + applicable taxes
```

The advertised "from" price for Premium backup is not a confirmed quote for the VPS-4's 200 GB disk. Record the selected backup tier and its actual price before finalizing the recurring budget.

## 2. Target architecture

```text
Browser
   │ HTTPS / WSS
   ▼
Nginx + Let's Encrypt
   ├── Next.js frontend
   ├── Django / Daphne ── Celery worker + Beat
   │       ├── Application PostgreSQL
   │       ├── Redis cache / broker / Channels
   │       ├── SeaweedFS: avatars, static assets, private exports
   │       └── FastAPI AI
   │               ├── PostgreSQL + pgvector
   │               ├── AI Redis
   │               └── Gemini / Groq / TMDB
   └── Public object routes → SeaweedFS

Alloy ── metrics + logs ──► Grafana Cloud dashboards and alerts

VPS system disk ── daily automated backup ──► OVH backup infrastructure
```

Publish application traffic on ports **80 and 443**. Keep databases, Redis, AI and storage APIs on the Compose network; restrict SSH to administrative access.

## 3. Docker Compose changes

The current [root Compose file](docker-compose.yml) starts application services and the full local observability stack. Refactor it into:

```text
docker-compose.yml          Core services, image references and persistent volumes
docker-compose.dev.yml      Local builds and development port bindings
docker-compose.prod.yml     Production image selection, HTTPS mounts, limits and Alloy
```

The development and production files above are proposed files. Production must explicitly select the base and production overlay. Omitting a service from an overlay does not remove it from the base; move the old monitoring services out of the production file set.

Use a stable production Compose project name, such as `cinebox`, so named volumes are not accidentally replaced by changing the checkout directory.

### 3.1 Replace local monitoring and log management

Remove these services from the production configuration:

- `elasticsearch`, `logstash`, `kibana`, `elk-setup`, `kibana-setup`.
- `prometheus`, `grafana`, `alertmanager`.
- `backend-postgres-exporter`, `ai-postgres-exporter`, `redis-cache-exporter`, `redis-celery-exporter`, `ai-redis-exporter`.

Add one pinned `grafana/alloy` image with a configuration under `monitoring/alloy/` and a persistent state volume.

Configure Alloy to:

1. Scrape `http://api:8000/metrics` and `http://ai-api:8000/metrics`.
2. Collect PostgreSQL and Redis metrics using its embedded exporters.
3. Collect host metrics and application container logs.
4. Forward metrics and logs to the Grafana Cloud endpoints using scoped credentials.
5. Persist metrics write-ahead logs and log collection positions across restarts.

Start with a 30–60 second scrape interval. Use service/environment labels; retain request IDs as searchable log fields rather than high-cardinality labels.

Grafana Cloud Free currently includes **10,000 active metric series**, **50 GB of logs ingested per month** and **14-day retention**. Migrate useful dashboards and alert rules from [monitoring/](monitoring/) into Grafana Cloud, including Discord contact points. Track telemetry usage against these limits.

Acceptance criteria include visible application errors, host RAM/disk usage, service availability and a successfully delivered test alert.

### 3.2 Pull versioned images

[CI already publishes](.github/workflows/ci.yml) these image families with Git commit tags:

```text
ghcr.io/<owner>/cinebox-api:<commit-sha>
ghcr.io/<owner>/cinebox-ai:<commit-sha>
ghcr.io/<owner>/cinebox-frontend:<commit-sha>
ghcr.io/<owner>/cinebox-nginx:<commit-sha>
```

- Move `build:` definitions into the development configuration.
- Replace local `image: api` references with the selected GHCR backend image.
- Use that same backend release for `api`, `worker`, `beat` and `migrate`.
- Remove `pull_policy: never` from `worker` and `beat`.
- Pin infrastructure images to tested versions or digests, including the currently floating `redis:alpine`.
- Make production deployments pull images rather than build Next.js and the ML image on the VPS.
- Record both the current and previous release tags for rollback.

Update CI's Compose build/test commands to select the development configuration after the split.

### 3.3 Public ports and HTTPS

For `nginx`, replace the current `8080:80` publication with `80:80`, alongside `443:443`. Remove production host-port bindings for the frontend and internal APIs.

Mount the certificate directory and ACME challenge webroot into Nginx. Use host-managed Certbot and a systemd renewal timer, with a successful-renewal hook that validates and reloads Nginx.

Bootstrap certificates using an HTTP-only challenge configuration before activating the HTTPS configuration. Production startup should require the issued certificate rather than generating a localhost certificate.

Preserve routing behavior for:

- `/backend/...` through Next.js, including OAuth callbacks and streaming responses.
- `/api/...` and `/admin/...` through Django.
- `/ws/...` WebSocket upgrades and long-lived connections.
- `/api/v1/ai/...` streaming without proxy buffering.
- `/avatars/`, `/static/` and signed `/cinebox-media/...` downloads.

### 3.4 Domain and storage URLs

The backend environment currently hard-codes the public storage hostname and URL to localhost. Add a production hostname variable, `APP_DOMAIN`, and integrate this fragment into `x-backend-env`:

```yaml
SEAWEEDFS_ENDPOINT: http://object-storage:8333
SEAWEEDFS_ASSET_HOST: ${APP_DOMAIN:?APP_DOMAIN is required}
SEAWEEDFS_PUBLIC_URL: https://${APP_DOMAIN:?APP_DOMAIN is required}
```

`APP_DOMAIN` is a hostname without a scheme or path. The public URL is used to generate signed private-export downloads, so it must match the browser-facing origin and the Host header forwarded to SeaweedFS.

### 3.5 Resources and concurrency

The VPS-4 provides room for the application, filesystem cache, backup preparation and bursts of AI work. Establish limits from a representative workload rather than treating idle usage as a capacity estimate.

| Service / setting | Initial tuning plan |
| --- | --- |
| `worker` | Parameterize concurrency; start at 2 and increase if queue latency requires it |
| `ai-api` | One Uvicorn process; initially bound `OMP_NUM_THREADS` and `MKL_NUM_THREADS` to 2 |
| `ai-db` | Initially retain `shared_buffers=512MB`; lower `maintenance_work_mem` from 1 GB to 256 MB for normal operation |
| Redis cache | Use an explicit memory budget and an evictable cache policy |
| Redis broker / Channels / AI | Set role-appropriate memory budgets and preserve queue/rate-limit behavior; alert on memory pressure |
| Long-running services | Add Compose `mem_limit` values after measuring warmed models and concurrent requests |

PostgreSQL maintenance memory is used during maintenance operations; it is not a permanently reserved allocation. Redis container limits must allow overhead beyond `maxmemory`, particularly for persistence operations.

Measure with both MiniLM and CLIP loaded, catalogue queries, concurrent chat, background exports and backup jobs. Keep several GB of host headroom. Preserve the existing health checks, including the AI image's readiness check, and tune startup grace periods for catalogue initialization.

### 3.6 Bounded logs

Add a shared logging configuration and apply it to each service:

```yaml
x-logging: &default-logging
  driver: local
  options:
    max-size: "10m"
    max-file: "3"
```

Reference it with `logging: *default-logging`. Use Alloy's Docker log collection for these streams rather than attempting to parse the Docker `local` driver's on-disk format.

After stdout-only application logging and Alloy collection are verified, remove the `backend_logs`, `ai_logs`, `worker_logs` and `beat_logs` mounts from production, along with retired ELK/metrics volumes and environment variables.

### 3.7 Persistent data

- Give `backend-db`, `ai-db`, SeaweedFS and persistent Redis services stable volumes on the **VPS system disk**.
- Replace the AI database's checkout-relative bind mount with a stable named volume or an explicit system-disk path.
- Migrate existing data using a planned export/restore before changing volume mappings.
- Review [docker-compose.ai-full.yml](docker-compose.ai-full.yml): it currently switches the AI database to `data/pgdata-full`. Production catalogue selection must not silently switch the database containing user conversations and interactions.
- Use seed import for first initialization of an empty database; exclude test-database bootstrap from production initialization.
- Keep only the required current/previous release images and bounded backup staging data to control disk growth.

OVH automated backups cover the system disk. Confirm that Docker's data root and all bind-mounted data paths actually reside there.

## 4. Supporting repository changes

| File / area | Required work |
| --- | --- |
| [Storage bootstrap](monitoring/elk/seaweedfs/setup-object-storage.sh) | Move application provisioning to `infrastructure/storage/`; separate the Elasticsearch snapshot bucket/identity from application setup |
| `seaweed-setup` and `migrate` in [Compose](docker-compose.yml) | Update the script mount and preserve storage setup → migration/bucket-policy → application startup ordering |
| [Backend logging](backend/core/settings.py) | Add a stdout-only production mode; the current configuration explicitly installs console and file handlers |
| [AI logging](apps/ai/app/core/logging.py) | Add a stdout-only mode; clearing `AI_LOG_FILE` currently falls back to a default path rather than disabling file output |
| Celery commands | Remove `--logfile` arguments after validating stdout collection |
| [Nginx entrypoint](infrastructure/nginx/entrypoint.sh) and [configuration](infrastructure/nginx/nginx.conf) | Add production certificate/domain handling, ACME bootstrap and renewal support |
| [.env.example](.env.example) | Document the production domain, image selection and Grafana Cloud configuration |
| [.gitignore](.gitignore) | Explicitly ignore `.env.prod`; the existing `.env` rule does not cover this filename |
| [Makefile](makefile) | Add explicit production validation, pull, deploy, status, logs and migration targets using a stable project name |
| [CI workflow](.github/workflows/ci.yml) | Adapt to the Compose split; validate production structure without requiring live Grafana Cloud credentials |
| Host backup tooling | Add a scheduled database-dump job, completion reporting and a documented restore procedure |

The storage bootstrap is an application dependency even though it currently lives under `monitoring/elk/`. Relocate it before retiring ELK.

Django's configured static storage is SeaweedFS. Review the existing shared `staticfiles` volume against actual `collectstatic` and Nginx behavior before removing redundant mounts.

## 5. Production environment

Create a restricted, untracked `.env.prod` after its ignore rule is added. Document new variable names alongside the implementation.

| Setting | Production value / requirement |
| --- | --- |
| `APP_DOMAIN` | Actual application hostname |
| `ALLOWED_HOSTS` | Public hostname plus internal names used by health checks/metrics, such as `api`, `localhost`, `127.0.0.1` |
| `CSRF_TRUSTED_ORIGINS` | Actual HTTPS application origin |
| Email confirmation, password reset, signup, login and social redirect URLs | Actual HTTPS application URLs |
| `FORTY_TWO_REDIRECT_URI`, `GOOGLE_REDIRECT_URI` | Exact HTTPS `/backend/api/v1/auth/social/.../login/callback/` URLs registered with the providers |
| `PASSKEY_RP_ID` | Public hostname without a scheme |
| `PASSKEY_RP_ORIGINS` | Actual HTTPS origin |
| Secure-cookie and account protocol settings | Secure cookies enabled; HTTPS protocol |
| `EMAIL_HOST` and related credentials | Reachable SMTP provider and verified sender |
| `AI_SERVICE_URL` | `http://ai-api:8000` |
| `FRONTEND_BACKEND_ORIGIN` | `http://api:8000` |
| `SECRET_KEY`, database/storage credentials, `AI_SERVICE_SECRET` | Independently generated production credentials; matching AI signing secret in both applications |
| Grafana Cloud settings | Metrics/log endpoints, instance identifiers and a scoped collection token |

Retain same-origin browser requests through Nginx. The backend currently has a hard-coded CORS allowlist; make it configurable if a separate browser origin is introduced.

## 6. OVH backup and recovery plan

### 6.1 Selected provider and recommended tier

**Backup provider: OVHcloud**, using its automated VPS backup service.

| Tier | Retention | Role in this plan |
| --- | --- | --- |
| Standard | One daily backup, retained for approximately 24 hours | Included baseline |
| Premium | Daily backups retained for seven rolling days | Recommended production tier; confirm purchase and VPS-4 price |

OVH stores these copies on separate servers, replicated within the **same datacentre**. This protects against loss of the individual VPS and provides rollback points; it does not provide cross-datacentre disaster recovery. Additional disks are excluded from automated VPS backups.

Select a standard datacentre with supported automated backups, verify the QEMU guest agent according to OVH's guide, configure the backup schedule, and confirm the first successful restore point in the OVH control panel.

### 6.2 Database recovery artifacts

Prepare daily application-level recovery artifacts on the system disk before the OVH backup window:

1. Create a PostgreSQL custom-format dump of the **application database**.
2. Create a separate dump of the **AI database**, including catalogue, user interactions and conversations.
3. Preserve the role/grant information and configuration needed to restore both databases.
4. Record the release image tags, dump timestamps and successful completion in a small manifest.
5. Write to temporary files and publish the completed backup set only after both dumps succeed.
6. Retain seven completed daily sets initially, subject to disk usage, under a restricted path such as `/var/backups/cinebox/`.

Use a host systemd timer for preparation and schedule OVH's backup after it with sufficient time for completion. Alert on stale or failed dumps and stale OVH restore points.

The local dumps become off-server recovery artifacts when captured by OVH's backup. Each dump is consistent for its own database; the two databases and object store do not share one transaction. A coordinated recovery point requires pausing application writes and draining background work during capture.

The same system-disk backup must include SeaweedFS data and metadata, persistent broker data, production configuration and TLS material. Test both whole-VPS recovery and selective database recovery; a successful VM snapshot alone does not prove application recovery.

### 6.3 Recovery procedure

1. Choose an OVH restore point and identify its application release and data timestamps.
2. For selective recovery, use OVH's backup-mount facility to retrieve the completed dumps and required files. For whole-server recovery, use the control panel's VPS restore operation.
3. Perform the first restore exercise in an isolated environment. Prevent restored workers, scheduled tasks, email delivery and external integrations from executing until deliberately enabled.
4. Restore both databases and the matching storage state where required, using the recorded configuration and compatible images.
5. Verify database readiness, accounts, avatars/static assets, private export access, AI history, WebSockets and streaming responses.
6. Resume background processing and public traffic after the checks pass.
7. Record recovery duration and the latest recovered data timestamp.

With daily backups, plan for roughly a day's potential data loss after a successful backup cycle; failed backups or older dump sets increase that window. Recovery time must be established by the restore exercise.

A whole-VPS restore replaces current disk contents. Schedule restore exercises and backup mounting/unmounting with OVH's documented reboot behavior in mind.

## 7. Implementation and rollout order

### Phase 1 — Prepare the repository

1. Split core/development/production Compose configuration.
2. Replace production observability services with Alloy and decouple storage bootstrap from ELK.
3. Add stdout-only logging, domain variables, certificate handling and stable data mappings.
4. Update the Makefile, environment example, ignore rules and CI.
5. Validate the resolved production configuration and proposed service list.

The intended configuration-validation command, **after the proposed files exist**, is:

```bash
docker compose --project-name cinebox --env-file .env.prod \
  -f docker-compose.yml -f docker-compose.prod.yml config --quiet
```

### Phase 2 — Prepare OVH

1. Order the selected VPS-4 and choose the OVH backup tier.
2. Install Docker/Compose, configure administrative SSH access and publish only the intended application ports.
3. Point the domain at the VPS and prepare production environment values.
4. Configure certificate issuance/renewal and OVH's backup prerequisites.

### Phase 3 — Deploy

1. Pull a known passing GHCR release and record its tag.
2. Start data services and wait for readiness.
3. Run idempotent storage provisioning and the release's migrations; stop the rollout if either fails.
4. Import the intended AI seed for a new database, or restore existing application and AI data.
5. Start the frontend, backend, AI, worker, Beat, Nginx and Alloy.
6. Verify HTTPS and internal/public readiness.

### Phase 4 — Validate and establish recovery

1. Verify registration/login, OAuth, passkeys, email links, avatar upload, static assets and private exports.
2. Exercise two-user WebSocket messaging and streaming AI through the public domain.
3. Verify Grafana Cloud metrics, logs and alert delivery.
4. Measure warmed AI memory, CPU, queue latency and disk growth under representative concurrent activity.
5. Finalize resource limits and concurrency.
6. Confirm successful daily dumps and OVH backups, then complete a restore exercise.

## 8. Routine releases and operations

- Deploy by pulling an explicit release tag, preparing a fresh recovery point, running migrations and recreating affected services.
- Retain the previous image tag. Image rollback is appropriate only when the database schema remains compatible; otherwise use a planned data/schema recovery procedure.
- Recreate services after environment changes; `docker compose restart` does not reload environment values.
- Review CPU, memory, disk space, Redis pressure, queue latency, backup freshness and certificate renewal.
- Control image, dump and telemetry retention so the 200 GB system disk has room for updates and recovery operations.
- Treat a change to the Compose project name, database volume or AI catalogue overlay as a data-location change requiring an explicit migration plan.

### Remaining deployment inputs

- Application domain and OVH datacentre.
- Standard versus recommended Premium OVH backup, exact price and schedule.
- SMTP provider and sender identity.
- Grafana Cloud stack and collection credentials.
- Initial release tag and initial catalogue/existing data to restore.

## Sources

Provider prices and service limits were checked on 5 December 2026:

- [OVH VPS specifications](https://www.ovhcloud.com/en-ie/vps/).
- [OVH official EUR catalogue](https://eu.api.ovh.com/1.0/order/catalog/public/vps?ovhSubsidiary=IE).
- [OVH backup options and retention](https://www.ovhcloud.com/en-ie/vps/options/).
- [OVH VPS backup storage and scope](https://www.ovhcloud.com/en-ie/vps/vps-backup/).
- [OVH automated backup configuration, QEMU agent and restore procedure](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/virtual-private-servers/using-automated-backups-on-a-vps).
- [Grafana Cloud pricing and free-tier limits](https://grafana.com/pricing/).
- [Grafana Alloy overview](https://grafana.com/docs/alloy/latest/introduction/), [PostgreSQL exporter](https://grafana.com/docs/alloy/latest/reference/components/prometheus/prometheus.exporter.postgres/), and [Redis exporter](https://grafana.com/docs/alloy/latest/reference/components/prometheus/prometheus.exporter.redis/).
