---
type: reference
title: Configuration Reference
description: Variable-by-variable reconciliation of root Compose, Django settings, AI settings, frontend environment, and the example files, including build-time versus runtime behavior and known mismatches.
tags: [configuration, environment, compose, django, ai, frontend]
sources:
  - id: openwiki-source-5f5b95b3d6a215fa02ceb945
    resource: repo://.env.example
  - id: openwiki-source-e6b043a102cd95bc3c4bd1f6
    resource: repo://apps/ai/app/core/config.py
  - id: openwiki-source-8999fd1e3c1a7be3f902f940
    resource: repo://backend/.env.example
  - id: openwiki-source-12caf5b148888694138675ad
    resource: repo://backend/apps/gdpr/services/exporter.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-3641e44aef067384d4965781
    resource: repo://backend/docker-compose.yml
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
  - id: openwiki-source-a775660774ac9a33866bca69
    resource: repo://front-end/.env.example
  - id: openwiki-source-6be4859da2e407b024535dfa
    resource: repo://front-end/app/backend/%5B...path%5D/route.ts
  - id: openwiki-source-ac0e0fca2e028f53c50116b5
    resource: repo://front-end/Dockerfile
  - id: openwiki-source-21cef7bd06f725a6e3215af7
    resource: repo://front-end/lib/auth-session.ts
  - id: openwiki-source-2288c53a0d0538b44a4f707e
    resource: repo://front-end/next.config.ts
  - id: openwiki-source-2c3f3e04e6559b07f187ac33
    resource: repo://makefile
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
---

# Configuration Reference

Configuration flows through four surfaces: the root `.env` consumed by Docker Compose, `backend/core/settings.py`
(django-environ), `apps/ai/app/core/config.py` (pydantic-settings), and Next.js runtime environment. The example files are
not perfectly aligned; this page records the effective defaults and the discrepancies that matter.

Operational detail for where these values are consumed:

| Area | Page |
|---|---|
| Compose service/env wiring, startup order, volumes | [Compose Topology and Startup](../devops/compose-topology.md) |
| Storage identities, bucket policy, seed paths | [Object Storage and Seed Data](../devops/storage-and-seeds.md) |
| Django settings, Celery, cache/storage aliases, logging | [Backend Core Runtime and Settings](../backend/core-runtime.md) |
| AI route/auth/rate-limit and chat knobs | [AI Service Route Contracts](../ai/routes-and-contracts.md) |
| JWT, CSRF, cookies, passkeys, OAuth | [Security and Authentication Model](../architecture/security.md) |
| Cookie/CSRF/refresh client behavior | [Frontend Session and API Clients](../frontend/session-and-api-clients.md) |
| nginx locations, TLS, body limits | [Nginx Edge and TLS](../devops/nginx-and-tls.md) |

## How values reach a process

```mermaid
flowchart LR
    RootEnv["Root .env"] --> Compose["docker compose interpolation"]
    Compose --> BackendEnv["api worker beat migrate env"]
    Compose --> AIEnv["ai-api env"]
    Compose --> FEEnv["front-end env"]
    BackendEnv --> Django["django-environ: container env wins over backend/.env"]
    AIEnv --> AI["pydantic-settings: environment wins over apps/ai/.env"]
    FEEnv --> Next["Next.js server runtime"]
```

- **Django:** `core/settings.py` calls `env.read_env(BASE_DIR / ".env")` when `DJANGO_READ_DOT_ENV_FILE` is true
  (default). `django-environ` does not overwrite already-present environment variables, so Compose-provided values win.
- **AI:** pydantic-settings uses `env_file=".env"` with `extra="ignore"`; process environment takes precedence. The root
  Compose `ai-api` service does **not** mount or `env_file` an AI `.env`, so only the variables in the `x-ai-env` anchor
  (plus image defaults) apply. `apps/ai/docker-compose.yml` (standalone) does use `env_file: .env`.
- **Frontend:** the standalone Next server reads `process.env` at request time in the `/backend` route handler. There are
  no `NEXT_PUBLIC_*` variables in the codebase.

## Root Compose / shared platform

### Required by interpolation

Compose fails fast (`:?`) when these are missing:

| Variable | Used by | Notes |
|---|---|---|
| `SECRET_KEY` | Django | No default |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Django/backend-db | No defaults |
| `TMDB_API_KEY` | Django and AI | No default |
| `AI_SERVICE_SECRET` | Django and AI | Must match exactly |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | ai-db and `DATABASE_URL` | No defaults |
| `S3_BOOTSTRAP_ACCESS_KEY`, `S3_BOOTSTRAP_SECRET_KEY` | `migrate` / bucket policy | Admin identity |
| `S3_ACCESS_KEY`, `S3_SECRET_KEY` | Django and AI object access | Application identity |
| `ELASTIC_S3_ACCESS_KEY`, `ELASTIC_S3_SECRET_KEY` | Elasticsearch snapshots | Snapshot identity |
| `GF_SECURITY_ADMIN_USER`, `GF_SECURITY_ADMIN_PASSWORD` | Grafana | No defaults |
| `ELASTIC_PASSWORD`, `KIBANA_SYSTEM_PASSWORD`, `KIBANA_*_ENCRYPTION_KEY` | Elasticsearch/Kibana | No defaults |

The Discord webhook is not a Compose variable; it is the file `.secrets/discord_webhook_url`, mounted as a Docker secret.

### Optional platform defaults

| Variable | Compose default | Effect |
|---|---|---|
| `ENVIRONMENT` | `prod` | Log level and AI `service.environment`; Django `LOG_LEVEL` is `INFO` for `prod`/`stag`, otherwise `DEBUG` |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,api` | Django host validation and WebSocket origin validation |
| `AI_SERVICE_URL` | `http://ai-api:8000` | Django → AI base URL |
| `TMDB_BASE_URL` | `https://api.themoviedb.org/3` | TMDB client |
| `EMAIL_*`, `DEFAULT_FROM_EMAIL` | `localhost`, `587`, empty, `noreply@cinebox.local` | SMTP delivery |
| `EMAIL_CONFIRM_REDIRECT_BASE_URL`, `PASSWORD_RESET_*`, `SIGNUP_REDIRECT_BASE_URL`, `LOGIN_REDIRECT_URL` | localhost frontend URLs | allauth email/frontend redirects |
| `ACCOUNT_EMAIL_VERIFICATION` | `optional` | `optional` or `mandatory` |
| `MFA_TOTP_ISSUER`, `MFA_EPHEMERAL_TOKEN_TIMEOUT` | `Cinebox`, `300` | TOTP issuer and challenge lifetime |
| `PASSKEY_RP_ID`, `PASSKEY_RP_NAME`, `PASSKEY_RP_ORIGINS` | `localhost`, `Cinebox`, `https://localhost` | WebAuthn scope |
| `SESSION_COOKIE_SECURE` | `true` | Session cookie `Secure` flag |
| `ACCOUNT_DEFAULT_HTTP_PROTOCOL` | `https` | allauth absolute-link protocol |
| `SOCIAL_LOGIN_REDIRECT_URL` | `http://localhost:3000/login/?social=1` | Post-social-login frontend redirect |
| `JWT_AUTH_SECURE` | `true` | Access/refresh cookie `Secure` flag |
| `SESSION_COOKIE_PATH` | `/` | Session cookie path shared with admin |
| `CSRF_TRUSTED_ORIGINS` | `http://localhost:3000,https://cinebox.dev` | Trusted browser origins for unsafe requests |
| `GDPR_EXPORT_TTL_HOURS`, `GDPR_PRESIGNED_URL_TTL` | `1`, `3600` | Export archive and link lifetime |
| `NOTIFICATION_READ_RETENTION_DAYS` | `90` | Read-notification purge threshold |
| `SEED_DEMO_DATA`, `SEED_DEMO_LABEL`, `SEED_DEMO_USERS`, `DEMO_USER_PASSWORD` | `true`, `launch-demo`, `24`, empty | Passed to the backend env but not invoked by the root `migrate` command |
| `FRONTEND_PORT`, `FRONTEND_BACKEND_ORIGIN` | `3000`, `http://api:8000` | Frontend host port and its Django origin |
| `HNSW_EF_SEARCH`, `HNSW_ITERATIVE_SCAN` | `100`, `relaxed_order` | AI query recall |
| `JIT_POSTER_DOWNLOAD_TIMEOUT_S`, `JIT_COVERS_BUDGET_S`, `JIT_WARMUP_VISION_MODEL_ON_STARTUP`, `JIT_RATE_LIMIT_PER_MINUTE` | `0.8`, `1.5`, `false`, `30` | AI JIT budgets |
| `JIT_MODEL_LOAD_TIMEOUT_S`, `JIT_INFLIGHT_TTL_S` | `120`, `300` | Background CLIP load bound and stale-job reclaim |
| `CHAT_TOP_K`, `CHAT_MIN_SIMILARITY`, `CHAT_MIN_POOL`, `CHAT_MAX_CITATIONS` | `30`, `0.40`, `10`, `5` | RAG retrieval/citation knobs |
| `LOG_LEVEL`, `AI_LOG_FILE` | `INFO`, `data/logs/ai.log` | AI logging |

## Django settings

### Core

| Variable | Default | Notes |
|---|---|---|
| `DJANGO_READ_DOT_ENV_FILE` | `true` | Read `backend/.env` if present |
| `SECRET_KEY` | required | Django cryptographic signing |
| `DEBUG` | `false` | Compose forces `false` |
| `ENVIRONMENT` | `dev` | `prod`/`stag` selects `INFO` logging |
| `ALLOWED_HOSTS` | required (Compose supplies) | Comma-separated |
| `DB_HOST` | empty | Empty selects SQLite at `backend/db.sqlite3`; Compose sets `backend-db` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_PORT` | required when `DB_HOST` set; port `5432` | PostgreSQL |
| `API_VERSION` | not env-driven (`v1`) | URL prefix |

### Authentication, OAuth, email

| Variable | Default | Notes |
|---|---|---|
| `JWT_AUTH_SECURE` | `true` | Access/refresh cookie `Secure`; only disable for local LAN HTTP |
| `SESSION_COOKIE_PATH` | `/` | Required because Django admin shares the session cookie |
| `SESSION_COOKIE_SECURE` | `true` | Session cookies |
| `CSRF_TRUSTED_ORIGINS` | `http://localhost:3000,https://cinebox.dev` | Passed by root Compose with the same default; `.env.example` lists an `https://localhost` variant |
| `PASSKEY_RP_ID` | `cinebox.dev` (settings) / `localhost` (Compose) | Effective value in Compose is `localhost` unless set |
| `PASSKEY_RP_ORIGINS` | `https://cinebox.dev` (settings) / `https://localhost` (Compose) | Must include the real SPA origin |
| `PASSKEY_RP_NAME` | `Cinebox` | Display name |
| `MFA_TOTP_ISSUER` | `Cinebox` | Authenticator label |
| `MFA_EPHEMERAL_TOKEN_TIMEOUT` | `300` | Seconds |
| `ACCOUNT_EMAIL_VERIFICATION` | `optional` | `optional` or `mandatory` |
| `ACCOUNT_DEFAULT_HTTP_PROTOCOL` | `https` | Passed by Compose and documented in `.env.example` |
| `TRUSTED_EMAIL_PROVIDERS` | `forty_two` | Providers whose email is treated as verified |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | empty | Provider disabled when absent |
| `FORTY_TWO_CLIENT_ID`, `FORTY_TWO_CLIENT_SECRET`, `FORTY_TWO_REDIRECT_URI`, `FORTY_TWO_SCOPE` | empty / `public` | 42 provider |
| `LOGIN_REDIRECT_URL` | `http://localhost:3000/` | Post-login landing |
| `SOCIAL_LOGIN_REDIRECT_URL` | `http://localhost:3000/login/?social=1` | Passed by Compose and documented in `.env.example` |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL`, `DEFAULT_FROM_EMAIL` | `localhost`, `587`, empty, empty, `true`, `false`, `noreply@transcendence.local` | SMTP |
| `EMAIL_CONFIRM_REDIRECT_BASE_URL`, `PASSWORD_RESET_CONFIRM_REDIRECT_BASE_URL`, `PASSWORD_RESET_REDIRECT_BASE_URL`, `SIGNUP_REDIRECT_BASE_URL` | localhost frontend paths | allauth email links |

`CORS_ALLOWED_ORIGINS` is hardcoded in settings (localhost variants plus `https://cinebox.dev`) and is **not**
environment-configurable. `CORS_ALLOW_CREDENTIALS=True`.

### Redis, Celery, and retention

| Variable | Default | Notes |
|---|---|---|
| `REDIS_CACHE_URL` | `redis://localhost:6379/0` | Django cache |
| `REDIS_CHANNEL_URL` | `redis://localhost:6379/1` | Channels layer |
| `PRESENCE_REDIS_URL` | `REDIS_CHANNEL_URL` | Presence state |
| `CELERY_BROKER_URL` | `redis://localhost:6379/1` | Celery broker |
| `CELERY_RESULT_BACKEND` | not env-driven (`django-db`) | Results in backend-db |
| `NOTIFICATION_READ_RETENTION_DAYS` | `90` | Daily purge |

### Storage and AI

| Variable | Default | Notes |
|---|---|---|
| `AWS_ACCESS_KEY_ID` / `SEAWEEDFS_ACCESS_KEY` | empty | First name wins |
| `AWS_SECRET_ACCESS_KEY` / `SEAWEEDFS_SECRET_KEY` | empty | First name wins |
| `AWS_STORAGE_BUCKET_NAME` / `SEAWEEDFS_BUCKET` | `cinebox-media` | |
| `AWS_S3_REGION_NAME` / `SEAWEEDFS_REGION` | `us-east-1` | |
| `AWS_S3_ENDPOINT_URL` / `SEAWEEDFS_ENDPOINT` / `SEAWEEDFS_ENDPOINT_URL` | `http://localhost:8333` | SeaweedFS gateway |
| `SEAWEEDFS_ASSET_HOST` → `AWS_S3_CUSTOM_DOMAIN` | `localhost` | Public asset host |
| `SEAWEEDFS_PUBLIC_URL` | `http://localhost:8333` | Used to build presigned GDPR URLs |
| `AI_SERVICE_URL` | `http://127.0.0.1:8001` | Compose overrides to `ai-api:8000` |
| `AI_SERVICE_SECRET` | `dev-internal-secret-change-me` | Compose requires a real value |
| `GDPR_EXPORT_TTL_HOURS`, `GDPR_PRESIGNED_URL_TTL` | `1`, `3600` | Export lifecycle |

`AWS_S3_URL_PROTOCOL` is hardcoded to `https:`. `AWS_QUERYSTRING_AUTH` is `False` globally; the `gdpr_exports` storage
alias overrides it to `True`.

## AI service settings

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `postgresql://postgres:postgres@localhost:5432/cinebox_ai` | Compose builds it from `POSTGRES_*` and `ai-db` |
| `REDIS_URL` | `redis://localhost:6379/0` | Compose uses `ai-redis` |
| `AI_SERVICE_SECRET` | `dev-internal-secret-change-me-32bytes-min` | Must match Django |
| `PRIMARY_LLM_PROVIDER` | `gemini` (settings/Compose); `.env.example` sets `groq` | `gemini` or `groq`; ordering falls back to the other vendor |
| `GEMINI_API_KEY`, `GROQ_API_KEY` | unset | Chat/expansion unavailable without a key |
| `TMDB_API_KEY` | unset | JIT metadata/poster fetching |
| `TMDB_BASE_URL` | `https://api.themoviedb.org/3` | |
| `HNSW_EF_SEARCH` | `100` | Per-connection recall |
| `HNSW_ITERATIVE_SCAN` | `relaxed_order` | pgvector 0.8+ |
| `CHAT_TOP_K`, `CHAT_MIN_SIMILARITY`, `CHAT_MAX_CITATIONS`, `CHAT_MIN_POOL` | `30`, `0.40`, `5`, `10` | Passed by root Compose |
| `JIT_POSTER_DOWNLOAD_TIMEOUT_S`, `JIT_COVERS_BUDGET_S`, `JIT_RATE_LIMIT_PER_MINUTE` | `0.8`, `1.5`, `30` | JIT behavior |
| `JIT_WARMUP_VISION_MODEL_ON_STARTUP` | `false` | Preload CLIP (~600 MB) |
| `JIT_MODEL_LOAD_TIMEOUT_S`, `JIT_INFLIGHT_TTL_S` | `120`, `300` | Passed by root Compose |
| `ENVIRONMENT` | `development` | Log field |
| `LOG_LEVEL` | `INFO` | Logging |
| `AI_LOG_FILE` | `data/logs/ai.log` | Rotating file |
| `HF_HUB_OFFLINE` | `1` in Compose/Dockerfile | Models are baked into the image |

## Frontend settings

| Variable | Default | Consumed by | Notes |
|---|---|---|---|
| `BACKEND_ORIGIN` | none | `/backend` route handler and `next.config.ts` | Required for API proxying; Compose maps `FRONTEND_BACKEND_ORIGIN` |
| `BACKEND_WS_ORIGIN` | falls back to `BACKEND_ORIGIN` | `next.config.ts` rewrites | Optional when WebSocket origin differs |
| `FRONTEND_BACKEND_ORIGIN` | `http://api:8000` in Compose | Compose only | Not read directly by Next |
| `FRONTEND_PORT` | `3000` | Compose only | Host loopback port |
| `TEST_BASE_URL`, `E2E_EXTERNAL_SERVER`, `E2E_REAL_BACKEND`, `E2E_USERNAME`, `E2E_PASSWORD`, `E2E_MOVIE_ID`, `E2E_MOVIE_TITLE`, `E2E_PUBLIC_USERNAME`, `E2E_PUBLIC_WATCHLIST_ID`, `E2E_PUBLIC_WATCHLIST_NAME`, `BROWSER_PATH` | unset | Playwright/smoke scripts | Test-only |
| `PLAYWRIGHT_MODULE`, `CAPTURE_SCREENSHOTS`, `WATCHLIST_FIXTURE` | unset | Legacy smoke scripts | Test-only |

### Build-time vs runtime

- The `/backend` route handler reads `BACKEND_ORIGIN` at **runtime**. The frontend Docker build does not receive it, and
  the Compose service supplies it only to the running container, which is correct for the proxy.
- `next.config.ts` computes the `/ws`, `/avatars`, and `/static` rewrites when Next evaluates the config. The frontend
  Dockerfile passes no `ARG`/`ENV` for `BACKEND_ORIGIN` or `BACKEND_WS_ORIGIN` during `npm run build`, so those rewrites
  are absent from a standalone image built without them. In the root topology nginx serves those paths directly, so this
  does not affect the integrated deployment; a standalone frontend deployment must either set the variables at build time
  or front the app with nginx.
- The AI image bakes model weights; model-changing env vars (`HF_HOME`, `HF_HUB_OFFLINE`) are build/runtime image
  concerns, not application config.
- Django and AI read their environment at process start; changing `.env` requires recreating the container.

## Known mismatches and dead settings

1. **`POSTGRES_DB` naming drift.** The root `.env.example` uses `cinesphere_ai`; `apps/ai/app/core/config.py` defaults to
   `cinebox_ai`; the AI README uses `cinebox_ai`; `make catalog-status` hardcodes `cinesphere_ai`. The effective Compose
   value is whatever `POSTGRES_DB` contains, so keep the Makefile and database volume consistent with it.
2. **`SEED_DEMO_*` is inert in the root stack.** The variables are in the `x-backend-env` anchor, but the root `migrate`
   command only runs `migrate` and `bootstrap_bucket_policy`. The older `backend/docker-compose.yml` variant runs
   `seed_demo`; root Compose does not. `DEMO_USER_PASSWORD` is read by the management command directly, not settings.
3. **Passkey defaults disagree.** Compose defaults to `localhost` / `https://localhost`; `core/settings.py` and
   `backend/.env.example` default to `cinebox.dev` / `https://cinebox.dev`. The Compose environment wins in the root stack.
4. **`CORS_ALLOWED_ORIGINS` is hardcoded.** It cannot be changed with an environment variable; edit settings for a new
   origin. `CSRF_TRUSTED_ORIGINS` is now configurable and passed by Compose.
5. **`AI_SERVICE_URL` defaults differ.** Compose `http://ai-api:8000`, `backend/.env.example`
   `http://host.docker.internal:8000`, settings `http://127.0.0.1:8001`.
6. **`SEAWEEDFS_PUBLIC_URL` must match the browser-facing origin.** The Compose default `https://localhost` is used to
   build GDPR presigned links; a different public host produces links to the wrong host.
7. **Frontend `.env.local.example` does not exist.** The committed file is `front-end/.env.example`; Next also loads
   `.env.local`/`.env.e2e.local` in development as usual.
8. **Commented gateway examples were removed from `.env.example`.** `ALLOWED_HOSTS`, `TMDB_BASE_URL`, and `AI_SERVICE_URL`
   now rely on the Compose anchor/settings defaults rather than commented example lines; the live rows above list the
   effective values.

## Related pages

- [Compose Topology and Startup](../devops/compose-topology.md) — service/env wiring and startup order.
- [Object Storage and Seed Data](../devops/storage-and-seeds.md) — S3 identities, bucket policy, seed restore.
- [Backend Core Runtime and Settings](../backend/core-runtime.md) — how Django consumes these settings.
- [AI Service Route Contracts](../ai/routes-and-contracts.md) — AI env-driven route behavior.
- [Nginx Edge and TLS](../devops/nginx-and-tls.md) — public origin, TLS, body limits.
- [Deployment and Infrastructure](../architecture/infrastructure.md) — how Compose consumes these values.
- [Authentication and Account Lifecycle](../workflows/authentication.md) — OAuth, email, MFA, and passkey settings in
  context.
- [Operations and Troubleshooting](operations.md) — changing configuration safely and restarting services.
- [Security and Authentication Model](../architecture/security.md) — secret handling and cookie rules.
