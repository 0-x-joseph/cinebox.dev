*This project has been created as part of the 42 curriculum by moirhira, abounade, moraouf, ybouryal.*

# CineBox — Intelligent Movie/TV Social Platform

**Discover movies and TV, build your watchlist, and find what to watch next with AI-assisted recommendations.**

[![CI status on main](https://github.com/0-x-joseph/cinebox.dev/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/0-x-joseph/cinebox.dev/actions/workflows/ci.yml?query=branch%3Amain)
[![AI catalog release: ai-seed-v2](https://img.shields.io/badge/AI%20catalog%20release-ai--seed--v2-6f42c1?logo=github)](https://github.com/bneayoub/ft_transcendence/releases/tag/ai-seed-v2)
[![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Pull requests welcome](https://img.shields.io/badge/PRs-welcome-brightgreen)](CONTRIBUTING.md)

[![Next.js](https://img.shields.io/badge/Next.js-000000?logo=nextdotjs&logoColor=white)](front-end/)
[![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)](front-end/package.json)
[![Django](https://img.shields.io/badge/Django-092E20?logo=django&logoColor=white)](backend/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](apps/ai/)
[![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)](apps/ai/pyproject.toml)
[![PostgreSQL with pgvector](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)](#technical-stack)
[![Redis](https://img.shields.io/badge/Redis-DC382D?logo=redis&logoColor=white)](#technical-stack)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](docker-compose.yml)

[Getting started](#instructions) · [Architecture](#architecture) · [Contributing](CONTRIBUTING.md) · [Report an issue](https://github.com/0-x-joseph/cinebox.dev/issues)

## Description

**CineBox** is a containerized movie and TV discovery platform that combines a personal film library, a social community, and AI-assisted recommendations. Its goal is to help people find their next title, organize what they want to watch, and discuss their discoveries with other members.

Users can browse TMDB metadata, maintain watchlists, rate titles, publish discussions, follow other members, and exchange live messages. A separate AI service provides semantic and visual recommendations, personalized suggestions, a streaming movie assistant grounded in the catalog, and personal taste analytics.

The project runs as one Docker Compose stack: a Next.js frontend, a Django application backend, and an independent FastAPI AI service. Nginx is the public HTTPS entrypoint; PostgreSQL and Redis provide persistence, caching, messaging, and background-job support; SeaweedFS stores media and exports; Prometheus/Grafana/Alertmanager provide monitoring; and ELK centralizes logs.

### Key features

- **Frontend:** responsive discovery galleries, rich title pages, profiles, watchlists, discussions, messaging, account security, and analytics views.
- **Backend:** secure authentication, social relationships, transactional community APIs, WebSocket chat/presence, notifications, private exports, and asynchronous AI integration.
- **AI:** semantic and visual recommendations, behavior-aware personalization, grounded streaming chat, catalog pipelines, and taste analytics.
- **DevOps:** one-command deployment, HTTPS/WSS proxying, object storage, centralized logs, metrics dashboards, Discord alerts, health checks, and CI image security scanning.

### Contents

- [Architecture](#architecture)
- [Team information](#team-information)
- [Project management](#project-management)
- [Technical stack](#technical-stack)
- [Instructions](#instructions)
- [Production deployment plan](DEPLOYMENT.md)
- [Database schema](#database-schema)
- [Features list and ownership](#features-list-and-ownership)
- [Modules and point calculation](#modules-and-point-calculation)
- [Individual contributions](#individual-contributions)
- [Contributing](#contributing)
- [Resources](#resources)
- [License](#license)

## Architecture

```mermaid

flowchart TD
    Browser[Browser] -->|HTTPS / WSS| Nginx[Nginx]
    Nginx --> Frontend[Next.js frontend]
    Nginx -->|REST / WebSockets| Backend[Django / Daphne]
    Nginx -->|Avatars / static assets| Storage[SeaweedFS object storage]
    Frontend -->|Server-side API proxy| Backend
    Backend --> AppDB[(Application PostgreSQL)]
    Backend --> Cache[(Redis cache)]
    Backend --> Channels[(Redis channel layer)]
    Backend --> Storage
    Backend -->|Internal REST / SSE + signed identity| AI[FastAPI AI service]
    AI --> AIDB[(PostgreSQL + pgvector)]
    AI --> AIRedis[(AI Redis)]
    AI --> LLM[Gemini / Groq]
    Backend --> Broker[(Redis Celery broker)]
    Beat[Celery Beat] --> Broker
    Broker --> Worker[Celery worker]
    Worker --> AppDB
    Worker --> AI
    Worker --> Storage
    Backend --> Logs[Logstash / Elasticsearch / Kibana]
    AI --> Logs
    Metrics[Prometheus / exporters] --> Backend
    Metrics --> AI
    Metrics --> Grafana[Grafana]
    Metrics --> Alerts[Alertmanager / Discord]
```

- The browser uses same-origin `/backend/api/v1/...` requests through Next.js, direct HTTPS API paths where appropriate, and `/ws/...` for WSS. It never holds the internal AI signing secret.
- Django authenticates the user and mints short-lived internal JWTs for protected AI calls. FastAPI owns its catalog and conversation/interactions database independently.
- Application actions feed an interaction outbox. Celery delivers batches after transaction commit with claims, bounded retries, and backoff. This provides **eventual consistency and at-least-once delivery**, not an exactly-once guarantee.
- Redis responsibilities are separated: evictable cache, persistent Celery broker, Channels fan-out, and AI rate limiting.
- External application traffic is encrypted at Nginx. Unencrypted service-to-service traffic remains on the Compose network.

## Team information

The team has **four members**. All frontend contributions belong to **moraouf**, including work recorded under other Git identities. Leadership assignments are recorded below.

| Member / 42 login | Role(s) | Responsibilities |
| --- | --- | --- |
| **moirhira** | DevOps Engineer / Developer | Compose orchestration, Nginx, object storage, metrics/exporters, Grafana, ELK, alerting, CI/CD, operational documentation, and deployment verification. |
| **abounade** | AI Developer | FastAPI service, catalog ingestion, embeddings, retrieval, recommendations, conversational generation, analytics, and AI tests. |
| **moraouf** | Frontend Developer | Frontend foundation/themes, discovery and media pages, profiles, watchlists, discussions, messaging, notifications, account security, AI chat, analytics UI, legal pages, and browser tests. |
| **ybouryal** | Backend Developer | Django API, authentication, data models, social features, messaging, AI gateway/outbox, private data exports, tests, and backend documentation. |

### Assigned leadership roles

| Required role | Team member | Responsibilities |
| --- | --- | --- |
| Product Owner (PO) | abounade | Product vision, backlog priorities, feature acceptance, and evaluation scope. |
| Project Manager (PM) / Scrum Master | moirhira | Planning, coordination, deadlines, meetings, and blocker tracking. |
| Technical Lead / Architect | ybouryal | Architecture, integration contracts, stack decisions, and critical code review. |

All four members participate as developers. 

## Project management

The team followed an Agile/Scrum process. `moirhira` acted as Project Manager/Scrum Master and facilitated planning, progress tracking and blocker resolution; `abounade` was Product Owner and `ybouryal` Technical Lead. All four members contributed as developers.

### Work distribution

Ownership was split by service: `ybouryal` owned the Django backend, `moraouf` the Next.js frontend, `abounade` the FastAPI AI service, and `moirhira` the DevOps and observability stack. Each member owned the features of their service. Cross-stack work was delivered through GitHub pull requests with the affected owner added as reviewer.

### Tracking and review

Tasks, meeting notes and decisions were maintained in Trello. GitHub was used for source control and pull-request review, with descriptive commit messages; CI/CD checks had to pass before merging to `main`. Large database and catalog artifacts were published through GitHub Releases.

### Communication and coordination

Discord was the team's communication server. Scrum meetings were held weekly to bi-weekly for planning and progress review; blockers were resolved during those meetings and decisions were recorded in Trello and the Discord management channel.

## Technical stack

| Layer | Technologies | Technical rationale |
| --- | --- | --- |
| Frontend | Next.js **16.4.1**, React **19.2.8**, TypeScript, Node.js **22** | Component-based routing and UI with typed API integration; a standalone production build for containers. |
| Styling and interaction | Tailwind CSS **4**, local shadcn-style components, Base UI/Radix primitives, Lucide, CSS Modules, Framer Motion, GSAP, OGL | Shared controls and utility styling, with specialized animation and gallery rendering. Using these libraries is not itself a claim of a custom design-system or advanced-3D module. |
| Application backend | Python **3.14**, Django **6.0.11**, Django REST Framework **3.18.3**, Daphne | ORM, migrations, administration, request validation, REST endpoints, and an ASGI runtime for live connections. |
| Authentication | django-allauth, dj-rest-auth, SimpleJWT, TOTP, WebAuthn | Established authentication building blocks, OAuth provider integration, secure-cookie sessions, second factors, and passkeys. The dj-rest-auth source revision is pinned in `backend/pyproject.toml`. |
| Real-time messaging | Django Channels, Redis channel layer, WebSockets | Authenticated conversation groups, online presence, and targeted live delivery. |
| AI backend | Python **3.11**, FastAPI, Pydantic, Uvicorn, psycopg | Independent, validated API for retrieval, recommendation, and model-serving workflows. |
| ML and generation | SentenceTransformers, CPU PyTorch, `all-MiniLM-L6-v2`, `clip-ViT-B-32`, Gemini/Groq | Local text and poster representations with hosted generation; separates vector retrieval from LLM response generation. |
| Databases | PostgreSQL **16** for application data; PostgreSQL **16 + pgvector** for AI data | Relational constraints and transactions for multi-user data, plus vector search without a separate vector database. |
| Background work and caching | Celery worker/Beat, Redis, django-celery-results | Asynchronous interaction delivery, export generation, scheduled cleanup, task results, and cache isolation. |
| Object storage | SeaweedFS **4.47**, S3-compatible access | Self-hosted avatar storage, private personal-data exports, and Elasticsearch snapshot archives. No AWS account is required. |
| Entry point and deployment | Nginx, Docker Compose | HTTPS/WSS termination, streaming/WebSocket forwarding, and one-command orchestration. |
| Observability | Prometheus **3.5.0**, Grafana **13.2.2**, Alertmanager **0.28.0**, PostgreSQL/Redis exporters; Elasticsearch, Logstash, Kibana **9.1.4** | Metrics, dashboards, alert routing, centralized log searches, retention, and snapshot policies. |
| Testing and tooling | Django/unittest, Playwright, Node test runner, Ruff, ESLint, Prettier, Bandit, dependency audits, Gitleaks, Trivy | Unit/integration/browser checks and automated quality/security feedback. |

The manifests, lockfiles, and image tags are authoritative for dependency versions: [frontend](front-end/package.json), [backend](backend/pyproject.toml), [AI](apps/ai/pyproject.toml), and [Compose](docker-compose.yml).

### Authentication and validation

Django's default password storage uses **PBKDF2-SHA256 with a random per-password salt**; the encoded value records the algorithm, work factor, salt, and hash rather than the original password. Authentication libraries handle password verification. Browser JWTs are issued in **HttpOnly, Secure cookies**, with CSRF tokens on cookie-issuing and state-changing requests; password changes/resets invalidate previously issued password-bound JWTs.

Frontend form checks provide immediate feedback, while DRF serializers and FastAPI/Pydantic validate requests on the server. Database uniqueness/check constraints protect relational invariants. Avatar validation checks actual image contents and re-encodes accepted images instead of trusting a filename or content-type header. TOTP protects password-based sign-in; OAuth and passkeys have separate authentication policies rather than always adding another TOTP challenge.

### DevOps design choices

- Nginx is the normal public entrypoint. Internal services communicate through the Compose network rather than exposing every service port.

- SeaweedFS uses separate identities and buckets for the application and Elasticsearch snapshots. Only avatar/static prefixes are anonymously readable; personal-data exports remain private.

- Prometheus collects metrics, Grafana queries Prometheus for dashboards, and Alertmanager routes notifications to Discord.

- Logstash indexes service logs in Elasticsearch; Kibana supports incident investigation. Elasticsearch has explicit retention and snapshot policies.

- GitHub Actions combines dependency audits, health/integration checks, and Trivy image scans before GHCR publishing. Images are processed sequentially with build-cache/image cleanup to limit runner disk exhaustion.

## Instructions

All commands in this section run from the **repository root**, unless stated otherwise. The root Compose configuration starts the complete project; service-local Compose files are separate development environments.

For the planned production setup on **OVHcloud VPS-4**, including Grafana Cloud, OVH backups and required Compose changes, see the [deployment plan](DEPLOYMENT.md).

### Prerequisites

| Requirement | Notes |
| --- | --- |
| Git | Used to clone the repository. |
| Docker Engine or Docker Desktop | Running daemon with Linux-container support and permission to run Docker. |
| Docker Compose v2+ | Must support `docker compose`, health-based dependencies, and one-shot setup services. |
| GNU Make | Wraps the Compose commands; direct Compose commands also work. |
| Google Chrome | Latest stable release for the required browser evaluation. |
| Internet access | Needed for the initial images, Python/npm dependencies, model weights, TMDB, and LLM calls. |
| TMDB API key | Required for live movie/TV browsing and on-demand catalog enrichment. |
| Gemini or Groq API key | At least one working provider is needed to demonstrate real AI-generated chat answers. |
| SMTP service | Required for confirmation emails, password recovery, and emailed export links. |
| Discord webhook | Used by Alertmanager; store its URL in the local secret file described below. |

The complete stack includes two PostgreSQL databases, several Redis instances, ML models, Elasticsearch, Logstash, and Grafana. Allow substantial memory and disk space; **8 GB available RAM is a practical starting recommendation, not a measured minimum**. The AI image uses CPU-only PyTorch; a GPU is not required.

Host ports **443**, **8080**, **3000**, **3002**, **5601**, **9090**, **9093**, **9200**, **8333**, and **5000** should be available. Port 3000 can be changed using `FRONTEND_PORT`. All published ports except the Nginx entrypoints bind to loopback in the root Compose file.

For development outside Docker, the repository uses **Node.js 22**, **Python 3.14** for Django, **Python 3.11** for the AI container, and Poetry for backend dependencies. These do not need to be installed on the host for the normal containerized application.

### Configure the environment

Clone into a new directory:

```bash
git clone https://github.com/0-x-joseph/cinebox.dev.git
cd cinebox.dev
```

Create the local environment file:

```bash
cp .env.example .env
```

Edit `.env` before starting the stack. Do not overwrite an existing configuration. The root [`.env.example`](.env.example) is the reference for variable names; `.env`, `.secrets/`, and runtime data are ignored by Git.

| Variables | Configuration |
| --- | --- |
| `SECRET_KEY` | Long, randomly generated Django secret. |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Application PostgreSQL database and credentials. Keep the example names or change them consistently. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Independent AI PostgreSQL database and credentials. |
| `AI_SERVICE_SECRET` | Long random signing secret, shared by Django and FastAPI through Compose. Never expose it to browser code. |
| `TMDB_API_KEY` | Your TMDB API key. |
| `GEMINI_API_KEY`, `GROQ_API_KEY` | Provider keys; configure at least one. `PRIMARY_LLM_PROVIDER` defaults to `gemini` and can be set to `groq`. |
| `GF_SECURITY_ADMIN_USER`, `GF_SECURITY_ADMIN_PASSWORD` | Grafana administrator credentials. |
| `S3_BOOTSTRAP_ACCESS_KEY`, `S3_BOOTSTRAP_SECRET_KEY` | SeaweedFS bootstrap identity for storage provisioning. |
| `S3_ACCESS_KEY`, `S3_SECRET_KEY` | Separate application storage identity. |
| `ELASTIC_S3_ACCESS_KEY`, `ELASTIC_S3_SECRET_KEY` | Separate identity for Elasticsearch snapshot storage. |
| `ELASTIC_PASSWORD`, `KIBANA_SYSTEM_PASSWORD` | Elasticsearch administrator and Kibana service passwords; replace the example values. |
| `KIBANA_SECURITY_ENCRYPTION_KEY`, `KIBANA_REPORTING_ENCRYPTION_KEY`, `KIBANA_SAVED_OBJECTS_ENCRYPTION_KEY` | Independent random values of at least 32 characters each. |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | Reachable SMTP server and sender. `localhost` inside a container is not your host's mail server. |
| `EMAIL_USE_TLS`, `EMAIL_USE_SSL` | Match the mail provider: typically TLS on port 587, or SSL on port 465, not both. |
| `FORTY_TWO_CLIENT_ID`, `FORTY_TWO_CLIENT_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Needed only for the corresponding OAuth login demonstrations. |
| `PASSKEY_RP_ID`, `PASSKEY_RP_ORIGINS` | Default to `localhost` and `https://localhost`; match the browser origin when changing domains. |

For example, generate a secret locally with `openssl rand -hex 32`, or use a password manager. Generate a different value for each independent credential. Database passwords used in connection URLs should be URL-safe, or correctly percent-encoded.

The environment example contains development URLs on port 3000. For the HTTPS application at `https://localhost`, change the following entries in `.env`:

```dotenv

EMAIL_CONFIRM_REDIRECT_BASE_URL=https://localhost/email/confirm/

PASSWORD_RESET_CONFIRM_REDIRECT_BASE_URL=https://localhost/password-reset/confirm/

PASSWORD_RESET_REDIRECT_BASE_URL=https://localhost/password-reset

SIGNUP_REDIRECT_BASE_URL=https://localhost/login

LOGIN_REDIRECT_URL=https://localhost/

FORTY_TWO_REDIRECT_URI=https://localhost/backend/api/v1/auth/social/42/login/callback/

GOOGLE_REDIRECT_URI=https://localhost/backend/api/v1/auth/social/google/login/callback/

PASSKEY_RP_ID=localhost

PASSKEY_RP_ORIGINS=https://localhost

SESSION_COOKIE_SECURE=true

```

Register each OAuth callback URL **exactly**, including its trailing slash, in the corresponding provider application. Use `localhost` consistently rather than switching between it and `127.0.0.1`. Provider availability and valid credentials are necessary to validate the OAuth module.

Keep Docker-internal addresses such as `AI_SERVICE_URL=http://ai-api:8000` and `FRONTEND_BACKEND_ORIGIN=http://api:8000`: they are service-to-service connections behind the HTTPS entrypoint. Do not replace them with host-local addresses.

Create the alerting secret directory:

```bash
mkdir -p .secrets
```

Create `.secrets/discord_webhook_url` containing only your Discord webhook URL, then restrict its permissions:

```bash
chmod 600 .secrets/discord_webhook_url
```

The file must exist because Compose mounts it into Alertmanager. Keep it private and do not copy real webhook URLs into documentation or tracked configuration.

### Start the standard stack

```bash
make up
```

Equivalent single-command deployment:

```bash
docker compose up -d --build
```

The first build downloads dependencies and both embedding models. Startup provisions object-storage identities, applies Django migrations and bucket policy, restores the bundled AI catalog on an empty AI data directory, and starts the application and monitoring services. Initialization jobs such as `migrate` and `elk-setup` are expected to finish rather than remain running.

The bundled seed contains **6,284 catalog titles**. It is separate from optional social/demo accounts. Existing PostgreSQL data directories are reused: changing a seed file does not reimport it over an initialized database.

Nginx generates a self-signed development certificate on first boot. Trust its public certificate locally or accept the local browser certificate warning to open **https://localhost**. Use a trusted certificate without bypassing verification for a deployed service.

### Access from another device on the local network

Set `LAN_IP` in the root `.env` to an IPv4 address assigned to the Docker host. Update the browser-facing email and sign-in links to use that address:

```dotenv
LAN_IP=192.168.1.135
EMAIL_CONFIRM_REDIRECT_BASE_URL=https://${LAN_IP}/email/confirm/
PASSWORD_RESET_CONFIRM_REDIRECT_BASE_URL=https://${LAN_IP}/password-reset/confirm/
PASSWORD_RESET_REDIRECT_BASE_URL=https://${LAN_IP}/password-reset
SIGNUP_REDIRECT_BASE_URL=https://${LAN_IP}/login
LOGIN_REDIRECT_URL=https://${LAN_IP}/
SOCIAL_LOGIN_REDIRECT_URL=https://${LAN_IP}/login/?social=1
```

Run `make up`, then open **https://192.168.1.135** from another device on the same network. The app, API, admin, and WebSockets use this HTTPS entrypoint. Nginx generates a separate self-signed certificate for the address; trust its public `tls.crt` on client devices to avoid the browser warning. Passkeys require a hostname, and OAuth on the LAN requires a callback URL accepted and registered by the provider. Use password sign-in at the IP address.

### Start with the full AI catalog

```bash
make up-full
```

This downloads the checksum-verified full seed and starts Compose with [docker-compose.ai-full.yml](docker-compose.ai-full.yml). The release catalog is documented as 32,671 titles. Python 3 is required by the downloader; private releases also require repository access through `gh auth login`, `GITHUB_TOKEN`, or `GH_TOKEN`.

To download the seed separately, including GitHub authentication when required:

```bash
gh auth login
make seed-download
```

Full mode uses `data/pgdata-full`, separate from the default `data/pgdata`. Stop the default stack with `make down` before switching an already-running deployment. For subsequent operations, use the same pair of Compose files:

```bash
docker compose -f docker-compose.yml -f docker-compose.ai-full.yml ps
docker compose -f docker-compose.yml -f docker-compose.ai-full.yml down
```

The convenience target `make catalog-status` assumes the example AI database/user names. With customized names, query the container's actual configuration instead:

```bash
docker compose exec ai-db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT count(*) AS catalog_titles FROM catalog_items;"'
```

### Useful commands

| Command | Purpose |
| --- | --- |
| `make up` | Build and start the standard stack. |
| `make up-full` | Download/check the full AI seed and start full-catalog mode. |
| `make seed-download` | Download or verify the cached full catalog seed. |
| `make catalog-status` | Show the current AI catalog row count. |
| `make ps` | Show running container status. |
| `make logs` | Follow all container logs. |
| `make build` | Rebuild images. |
| `make restart` | Restart existing containers; does **not** reload changed environment values. |
| `make test` | Run backend and AI test suites. |
| `make migrate` | Run the backend migration/provisioning job. |
| `make down` | Stop services without deleting persistent volumes. |
| `make clean` | Stop services and remove orphan containers; keep volumes. |
| `make reset-data` | Destructive, confirmation-protected removal of Compose-managed volumes. |

After editing `.env`, recreate affected services with `docker compose up -d`, adding `--build` when code or image dependencies changed. AI databases live in bind-mounted `data/pgdata*` directories and are **not** removed by the volume-reset target. Do not delete these directories to troubleshoot without backing up data first.

Offline AI catalog-build targets (`db-init`, `queue-build`, `ingest`, `embed-text`, `embed-posters`, `hnsw-drop`, `hnsw-rebuild`, `offline-smoke-test`) live in [`apps/ai/Makefile`](apps/ai/Makefile) and are documented in [`apps/ai/README.md`](apps/ai/README.md#9-queue-based-ingestion--vector-pipelines).

### Service access

| Service | Address | Authentication / purpose |
| --- | --- | --- |
| CineBox | [https://localhost](https://localhost) | Public browsing; register or sign in for personal and social actions. |
| Privacy Policy | [https://localhost/privacy](https://localhost/privacy) | Linked from the application footer. |
| Terms of Service | [https://localhost/terms](https://localhost/terms) | Linked from the application footer. |
| API documentation | [https://localhost/api/v1/docs/](https://localhost/api/v1/docs/) | Swagger UI; schema at `/api/v1/schema/`, ReDoc at `/api/v1/redoc/`. |
| Django administration | [https://localhost/admin/](https://localhost/admin/) | Requires a staff/superuser account. |
| Frontend development port | [http://localhost:3000](http://localhost:3000) | Loopback binding; use Nginx/HTTPS for the integrated application. |
| Grafana | [http://localhost:3002](http://localhost:3002) | Use `GF_SECURITY_ADMIN_USER` / `GF_SECURITY_ADMIN_PASSWORD`. |
| Kibana | [http://localhost:5601](http://localhost:5601) | For local administration, use `elastic` / `ELASTIC_PASSWORD`. `kibana_system` is a service account. |
| Prometheus | [http://localhost:9090](http://localhost:9090) | Local metrics targets, queries, and alert rules. |
| Alertmanager | [http://localhost:9093](http://localhost:9093) | Local alert routing and notification status. |
| Elasticsearch | [http://localhost:9200](http://localhost:9200) | Authenticated local administration/development endpoint. |
| SeaweedFS S3 API | [http://127.0.0.1:8333](http://127.0.0.1:8333) | Local-only binding; do not expose publicly. |

Use the Nginx HTTPS entrypoint for the application, not the loopback frontend port. Monitoring UIs currently use loopback HTTP and must not be exposed publicly without appropriate HTTPS and access controls. The FastAPI service and databases have no public application endpoint in the root stack.

To create an administrator:

```bash
docker compose exec api python manage.py createsuperuser
```

To optionally populate social demo data:

```bash
docker compose exec api python manage.py seed_demo --label launch-demo --users 24
```

This explicitly creates a labeled batch; the root migration command does not itself call `seed_demo`. Demo accounts have no usable password unless one is supplied when creating their batch. Prefer registering your own accounts for multi-user evaluation. See [backend/README.md](backend/README.md#demo-data) for ownership tracking and batch-specific cleanup.

### Verify the deployment

```bash
docker compose ps -a
curl -k https://localhost/api/v1/health/ready/
docker compose exec -T ai-api python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/health/ready').status == 200"
```

The `curl -k` example is only for the local self-signed certificate. For a direct internal check of the Django container:

```bash
docker compose exec -T api python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/api/v1/health/ready/').status == 200"
```

If a service fails, inspect its complete error output before changing configuration:

```bash
docker compose logs --tail=100 <service-name>
```

## Database schema

The application has **two independent databases**. Cross-service user identities are stringified UUIDs, and media identities are `(tmdb_id, content_type)` pairs. There are no foreign keys across the two databases.

### Application database

The following names are Django model names, not literal SQL table names. Unspecified model primary keys use Django's configured `BigAutoField` (`bigint`). Model definitions and migrations under `backend/apps/` are the schema source of truth.

```mermaid
erDiagram
    USER ||--o{ FOLLOW : follows
    USER ||--o{ BLOCK : blocks
    USER ||--o{ WATCHLIST : owns
    USER ||--o{ MEDIA_PREFERENCE : rates
    USER ||--o{ REACTION : reacts
    USER ||--o{ POST : authors
    USER ||--o{ POST_VOTE : votes
    USER ||--o{ CONVERSATION_PARTICIPANT : joins
    USER ||--o{ MESSAGE : sends
    USER ||--o{ ACTIVITY : generates
    USER ||--o{ NOTIFICATION : receives
    MEDIA ||--o{ WATCHLIST_ITEM : listed
    WATCHLIST ||--o{ WATCHLIST_ITEM : contains
    MEDIA ||--o{ MEDIA_PREFERENCE : rated
    MEDIA ||--o{ REACTION : target
    MEDIA ||--o{ POST : about
    POST ||--o{ POST : replies
    POST ||--o{ POST_VOTE : voted
    CONVERSATION ||--o{ CONVERSATION_PARTICIPANT : has
    CONVERSATION ||--o{ MESSAGE : contains

    USER {
        uuid id PK
        varchar username
        varchar email
        varchar display_name
        boolean is_private
    }
    MEDIA {
        varchar id PK
        integer tmdb_id
        varchar media_type
        varchar title
    }
    WATCHLIST {
        bigint id PK
        uuid user_id FK
        varchar name
        varchar visibility
    }
    WATCHLIST_ITEM {
        bigint id PK
        bigint watchlist_id FK
        varchar media_id FK
        varchar status
    }
    POST {
        bigint id PK
        uuid user_id FK
        varchar media_id FK
        bigint parent_id FK
        varchar title
    }
    CONVERSATION {
        bigint id PK
        varchar kind
        varchar name
    }
    MESSAGE {
        bigint id PK
        bigint conversation_id FK
        uuid sender_id FK
        text body
    }
    AI_GATEWAY_INTERACTION {
        bigint id PK
        varchar user_id
        bigint tmdb_id
        varchar content_type
        varchar action
        boolean delivered
    }
```

`AI_GATEWAY_INTERACTION` intentionally has no database foreign keys to users or media; those identifiers are logical. Follow/block are directed relationships, not mutual friend records.

| Model | Key fields and types | Relations and constraints |
| --- | --- | --- |
| `users.User` | `id uuid PK`, `username varchar(150)`, `email varchar(254)`, hashed `password varchar(128)`, `display_name varchar(50)`, `bio text`, `avatar URL`, `avatar_key varchar(255)`, `is_private boolean`, timestamps | Extends `AbstractUser`; unique username. Email verification/uniqueness policy is handled through allauth. |
| `media.Media` | `id varchar(32) PK`, `tmdb_id integer`, `media_type varchar(10)`, `title varchar(255)`, `genres jsonb`, `release_date date`, `vote_average float` | Unique `(tmdb_id, media_type)`; IDs such as `550_movie` distinguish movies from TV series. |
| `social.Follow` / `Block` | User UUID foreign keys, timestamps; block `reason varchar(255)` | Directed user-to-user edges; unique pairs. Blocking has a database constraint preventing self-blocks. These are not mutual friend-request records. |
| `watchlists.Watchlist` | `user_id uuid FK`, `name varchar(100)`, `description text`, `visibility varchar(20)`, `is_default boolean` | One default list per user; unique `(user, name)`; public/private/followers-only visibility. |
| `watchlists.WatchlistItem` | `watchlist_id bigint FK`, `media_id varchar(32) FK`, `status varchar(20)`, timestamps | Many-to-many join between lists and media; unique `(watchlist, media)`; planned/watching/completed/dropped status. |
| `preferences.MediaPreference` | User/media foreign keys, nullable `rate float` | One rating per user/title, validated from **1 to 5**. AI interaction ratings use a separate **0–10** scale. |
| `reactions.Reaction` | User/media foreign keys, `kind varchar(10)` | One like/dislike reaction per user/title. |
| `posts.Post` | User/media foreign keys, nullable `parent_id`/`root_id`, `path varchar(512)`, `depth smallint`, `title varchar(300)`, `body text`, `is_deleted boolean` | Materialized-path discussion threads; self-relations maintain parent/root structure; content deletion can retain thread structure. |
| `reactions.PostVote` | User/post foreign keys, `value smallint` | Unique `(user, post)`; database check restricts values to `+1` or `-1`. |
| `chat.Conversation` | `kind varchar(10)`, `name varchar(255)`, nullable creator UUID, timestamps | Direct or group conversation; creator deletion sets the reference to null. |
| `chat.ConversationParticipant` | Conversation/user foreign keys, `joined_at timestamp`, nullable `last_read_at timestamp` | Unique `(conversation, user)`; enforces membership and supports unread counts. |
| `chat.Message` | Conversation FK, nullable sender UUID, `body text`, creation/edit timestamps | Persistent conversation history; sender deletion sets the reference to null. |
| `activity.Activity` | Nullable user FK, `session varchar(200)`, `event_type varchar(100)`, `timestamp`, `properties/context jsonb` | Event history for authenticated and anonymous activity. |
| `notifications.Notification` | Recipient/nullable actor UUIDs, `event_type varchar(50)`, `object_id varchar(36)`, `read boolean`, timestamp | Generic target via Django ContentType; uniqueness constraints deduplicate member and system events. |
| `ai_gateway.Interaction` | `user_id varchar(36)`, `tmdb_id bigint`, `action varchar(50)`, nullable rating, `delivered boolean`, attempts, UUID claim and lease timestamps | Durable AI-delivery outbox. User/media identifiers deliberately have no foreign keys here. |


Django/allauth/MFA/passkey/session tables and `django-celery-results` tables are managed by their package migrations. User-owned content generally cascades on deletion; nullable chat sender/creator references use `SET_NULL`. Generic notification targets are not database-enforced foreign keys to the target object.

### AI database

The catalog and user-state schema is initialized by [`app/db/schema.py`](apps/ai/app/db/schema.py) from the SQL baselines in [`app/db/sql/`](apps/ai/app/db/sql/); HNSW and bulk-load operations remain in [`apps/ai/migrations/`](apps/ai/migrations/).

```mermaid
erDiagram
    CATALOG_ITEMS ||--o{ CATALOG_ITEM_GENRES : has
    CATALOG_ITEMS ||--o{ CATALOG_ITEM_PEOPLE : has
    CATALOG_ITEMS ||--o{ CATALOG_ITEM_KEYWORDS : has

    CATALOG_ITEMS {
        bigint tmdb_id PK
        varchar content_type PK
        varchar title
        text overview
        vector text_embedding
        vector poster_embedding
    }
    CATALOG_ITEM_GENRES {
        bigint catalog_tmdb_id PK
        varchar content_type PK
        integer genre_id PK
    }
    CATALOG_ITEM_PEOPLE {
        bigint catalog_tmdb_id PK
        varchar content_type PK
        bigint person_tmdb_id PK
        varchar role_type PK
        varchar person_name
    }
    CATALOG_ITEM_KEYWORDS {
        bigint catalog_tmdb_id PK
        varchar content_type PK
        bigint keyword_tmdb_id PK
        varchar keyword_name
    }
    INTERACTIONS {
        serial id PK
        text user_id
        bigint tmdb_id
        varchar content_type
        varchar action
        double rating_value
    }
    CONVERSATIONS {
        serial id PK
        text conversation_id
        text user_id
        varchar role
        text content
    }
    INGEST_QUEUE {
        bigint tmdb_id PK
        varchar content_type PK
        real popularity
        varchar status
    }
```

`INTERACTIONS`, `CONVERSATIONS` and `INGEST_QUEUE` use logical identifiers rather than foreign keys to catalog rows.

| Table | Key fields and types | Relations / purpose |
| --- | --- | --- |
| `catalog_items` | Composite PK `(tmdb_id bigint, content_type varchar(10))`; title/overview `text`, popularity/rating `double precision`, `text_embedding vector(384)`, `poster_embedding vector(512)` | Catalog metadata and learned representations. Text and poster vectors have HNSW cosine-distance indexes in the seeded/indexed catalog. |
| `catalog_item_genres` | Composite catalog key + `genre_id integer` | Composite FK to the catalog; cascades on title deletion. |
| `catalog_item_people` | Composite catalog key, person ID/name, `role_type varchar(50)`, character name, credit order | Cast/director relations with a composite catalog FK. |
| `catalog_item_keywords` | Composite catalog key, keyword ID/name | Keyword relations with a composite catalog FK. |
| `interactions` | `id serial PK`, `user_id text`, title identity, `action varchar(50)`, nullable `rating_value double precision`, creation timestamp | Signals for personalization and analytics; user identity is logical, not a cross-database FK. |
| `conversations` | `id serial PK`, `conversation_id text`, `user_id text`, `role varchar(20)`, `content text`, creation timestamp | AI conversation turns, scoped by both conversation ID and owner; distinct from member chat tables. |
| `ingest_queue` | Composite title PK, `popularity real`, `status varchar(20)`, attempts/errors, lifecycle timestamps | Operational ingestion queue; tracks pending, in-progress, completed, skipped, and failed work. |

## Features list and ownership

Attribution combines repository history with the confirmed four-member team. Shared rows include both implementation and integration work; frontend identities are consolidated under moraouf.

| Feature | Functionality | Contributors |
| --- | --- | --- |
| Account registration and login | Email/username and password authentication, validation, email verification, password change/reset, secure cookies, CSRF protection, and token refresh. | ybouryal, moraouf |
| Social sign-in | Google and 42 OAuth callbacks, session-to-JWT exchange, and frontend error/redirect handling. | ybouryal, moraouf |
| Account security | TOTP enrollment, login challenge, recovery codes, disabling/regenerating factors, and WebAuthn passkeys. | ybouryal, moraouf |
| Movie and TV discovery | Search, media-type/genre filtering, paginated discovery, trending titles, and animated galleries. | ybouryal, moraouf |
| Rich title pages | Synopsis, artwork, cast, credits, trailers, languages, recommendations, and regional watch providers. CineBox links to availability; it does not stream films. | ybouryal, moraouf |
| Profiles and avatars | Public/self profile views, editable profile fields, privacy settings, validated avatar upload/replacement/deletion, and fallback avatars. | ybouryal, moraouf |
| Following and blocking | Follow/unfollow, follower/following lists and counters, blocking, and protected-content checks. | ybouryal, moraouf |
| Personal watchlists | Named lists, visibility, default list, add/remove/move titles, viewing status, search, and list statistics. | ybouryal, moraouf |
| Ratings and reactions | Personal 1–5 ratings, title likes/dislikes, aggregated ratings, and preference signals. | ybouryal, moraouf |
| Community discussions | Posts, nested replies, author edits/deletions, up/down votes, and Top/Latest/Trending ranking. | ybouryal, moraouf |
| Member messaging and presence | Direct/group conversations, persistent history, unread counts, live message delivery, presence heartbeats, and reconnect/history recovery. | ybouryal, moraouf |
| Notifications | Follow, post-like, reply, mention, and export-link notifications; unread counts and individual/read-all actions. | ybouryal, moraouf |
| Recommendations | Semantic description, shared cast/director, poster similarity, and behavior-aware For You recommendations with cold-start fallbacks. | abounade |
| Streaming AI assistant | Multi-turn catalog retrieval, LLM generation, linked sources, cancellation, and account-scoped browser history shared by widget and chat page. | abounade, ybouryal, moraouf |
| Personal activity analytics | Genre affinity, rating distributions, movie/TV balance, viewing habits, critic profile, and engagement charts. | abounade, ybouryal, moraouf |
| Catalog analytics | Backend catalog trends, filtered statistics, CSV/JSON catalog export, and operational telemetry APIs. | abounade, ybouryal |
| Personal-data exports | Asynchronous archive requests, status, authenticated downloads, expiring links, revocation, and cleanup. | ybouryal, moraouf |
| Catalog pipelines | TMDB ingestion queue, text/poster embeddings, JIT enrichment, full-seed download verification, and retrieval notebooks/benchmarks. | abounade |
| Containerized environment and secure entrypoint | Health-aware Compose orchestration, HTTPS/WSS routing, service boundaries, and startup/bootstrap jobs. | moirhira, ybouryal, abounade, moraouf |
| Object-storage integration | Public avatars/static assets, private exports, and Elasticsearch snapshot buckets with separate identities and bootstrap policies. | moirhira, ybouryal |
| Monitoring and alerts | Application metrics, PostgreSQL/Redis exporters, provisioned Grafana dashboards, availability/error alerts, and Discord routing. | moirhira, ybouryal, abounade |
| Centralized logging | Structured backend/AI logs, Logstash ingestion, Elasticsearch retention/snapshot policies, and provisioned Kibana dashboards. | moirhira, ybouryal, abounade |
| Continuous Integration | GitHub Actions tests, health checks, dependency audits, Trivy image scans, sequential GHCR publishing, and runner cleanup. | moirhira, ybouryal |
| Legal pages | Footer-accessible Privacy Policy and Terms of Service; outstanding operator details are listed under limitations. | moraouf |

## Modules and point calculation

### Point calculation

The following 15 modules are selected for evaluation. The combined frontend/backend framework Major is not also counted as two framework Minors. RAG and the LLM interface are selected separately: RAG demonstrates catalog retrieval and grounded answers; the LLM interface demonstrates user-driven generation, streaming, error handling, and rate limiting.

| # | Subject category | Selected module | Size | Points | Contributors |
| --- | --- | --- | --- | ---: | --- |
| 1 | Web | Frontend and backend frameworks | Major | 2 | moraouf, ybouryal, abounade |
| 2 | Web | Real-time features using WebSockets | Major | 2 | ybouryal, moraouf |
| 3 | User Management | Standard user management and authentication | Major | 2 | ybouryal, moraouf |
| 4 | Artificial Intelligence | Recommendation system using machine learning | Major | 2 | abounade |
| 5 | Devops | ELK log management | Major | 2 | moirhira |
| 6 | Devops | Prometheus and Grafana monitoring | Major | 2 | moirhira |
| 7 | Artificial Intelligence | Retrieval-augmented generation (RAG) | Major | 2 | abounade |
| 8 | Artificial Intelligence | LLM system interface | Major | 2 | abounade |
| 9 | Web | ORM for database access | Minor | 1 | ybouryal |
| 10 | Web | Notification system | Minor | 1 | ybouryal, moraouf |
| 11 | Web | Advanced search with filters, sorting, and pagination | Minor | 1 | ybouryal, moraouf |
| 12 | User Management | Remote authentication with OAuth 2.0 | Minor | 1 | ybouryal, moraouf |
| 13 | User Management | Two-factor authentication (2FA) | Minor | 1 | ybouryal, moraouf |
| 14 | User Management | User activity analytics and insights dashboard | Minor | 1 | abounade, ybouryal, moraouf |
| 15 | Web | User interaction: chat, profiles and friend system | Major | 2 | ybouryal, moraouf |
| **Total** | | **15 modules** | **9 Major + 6 Minor** | **24** | |

“Pagination” refers to the subject's **advanced search** Minor, which also requires filtering and sorting; pagination alone is not a separate module. “Analytics” refers to the **user activity analytics** Minor, not the separate 2-point advanced analytics dashboard Major.

Only functional, fully demonstrated modules count. This selection provides 10 potential points above the 14-point minimum, but bonus credit is capped at **5 points** and is available **only after** the mandatory part and at least 14 module points are validated. GDPR compliance, data import/export, and custom “Modules of choice” are not included in this point calculation.

### Implementation, justification, and demonstration

1. **Frontend and backend frameworks — 2 points.** Next.js/React structure the UI and routing; Django/DRF provide application APIs, and FastAPI structures the AI service. These frameworks support the platform's distinct UI, relational-data, and model-serving needs. **Demonstrate:** navigate discovery/profile pages and trace an API request through its route, serializer, and service. Sources: `front-end/app/`, `backend/core/urls.py`, `apps/ai/app/main.py`.

2. **Real-time WebSockets — 2 points.** Channels broadcasts persisted member messages to conversation groups and maintains presence via Redis. The frontend uses heartbeat, bounded reconnect backoff, and history recovery; Nginx forwards upgrades. This makes simultaneous member interaction possible without relying solely on refreshes. **Demonstrate:** two accounts in isolated browser sessions exchange messages, observe presence, disconnect/reconnect, and recover history. Sources: `backend/apps/chat/`, `front-end/components/messaging/`, `infrastructure/nginx/nginx.conf`.

3. **Standard user management and authentication — 2 points.** Django/allauth manage account registration, sign-in, profile editing, and email verification. Users have profile pages, validated avatar uploads with fallback avatars, privacy controls, follow/unfollow relationships, and online presence. These features provide an account identity and social profile across the platform. **Demonstrate:** register two accounts, edit a profile, upload/remove an avatar, view another member's profile, follow/unfollow them, and observe online status in separate sessions. The social graph uses directed follows rather than mutual friend requests; see the limitations below. Sources: `backend/apps/users/`, `backend/apps/authentication/`, `backend/apps/social/`, `front-end/components/profile/`.

4. **ML recommendation system — 2 points.** The recommender combines content signals with observed behaviour. Text documents are embedded with `all-MiniLM-L6-v2` (384-d), posters with `clip-ViT-B-32` (512-d), and cast/crew overlap and interaction history provide additional signals. For You uses weighted interactions (`view` +1, `watchlist` +2, `like`/high rating +3, `dislike`/low rating −3), content-profile similarity and item co-occurrence collaborative filtering, with cold-start popular/genre fallbacks, seen-item exclusion and a 0.45 similarity cutoff. Unknown titles are enriched JIT from TMDB; pgvector with HNSW indexes serves the catalog. Recommendations therefore become more personal as a member interacts. **Demonstrate:** show a returning user's For You shelf, then by-description, by-cast and by-covers; verify scores/reasons and the cold-start fallback for a new account. Sources: `apps/ai/app/repositories/catalog.py`, `apps/ai/app/services/recommender.py`, `apps/ai/app/services/embedder.py`, `apps/ai/app/services/jit_catalog.py`, `apps/ai/app/api/routes/recommendations.py`, `apps/ai/notebooks/`.

5. **ELK log management — 2 points.** Application logs flow through shared volumes into Logstash, Elasticsearch, and provisioned Kibana views. Setup creates a 30-day index-retention policy and daily snapshots to SeaweedFS, with 90-day snapshot expiry. Elasticsearch/Kibana use credentials and loopback host bindings. Centralized request IDs and structured fields support troubleshooting across services. **Demonstrate:** generate an application request, find its backend/AI logs in Kibana, inspect the pipeline, retention policy, snapshot repository/policy, and access controls. Sources: `monitoring/elk/`, `backend/core/logging.py`, `apps/ai/app/core/logging.py`.

6. **Prometheus/Grafana monitoring - 2 points.** Prometheus scrapes Django/FastAPI and PostgreSQL/Redis exporters every 15 seconds. Grafana provisions a service dashboard; alert rules cover availability and sustained server-error rates, and Alertmanager routes notifications to Discord. This gives operational visibility beyond application logs. **Demonstrate:** show live targets and dashboard metrics, explain a rule and alert routing, and verify Grafana requires login. Sources: `monitoring/prometheus/`, `monitoring/grafana/`, `monitoring/alertmanager/`.

7. **Retrieval-augmented generation — 2 points.** The assistant retrieves from the 32k+ title catalog through pgvector, applies a similarity-floor ladder (`0.45 → 0.40 → 0.35 → unfiltered`), detects media-type intent, reformulates follow-up messages from conversation history, and passes a bounded candidate pool to the LLM. Answers stream over SSE with cited TMDB IDs and titles; citations are capped and verified, the prompt forbids exhaustive claims, and weak retrieval falls back honestly instead of inventing titles. Conversation turns are persisted and reused for follow-ups. **Demonstrate:** ask a natural-language question, ask a pronoun-heavy follow-up, show the cited sources, and show a weak query returning a grounded fallback. Sources: `apps/ai/app/api/routes/chat.py`, `apps/ai/app/services/llm.py`, `apps/ai/app/repositories/catalog.py`, `apps/ai/notebooks/07_chat_floor_and_citation_cap.ipynb`, `apps/ai/notebooks/08_retrieval_fidelity.ipynb`.

8. **LLM system interface — 2 points.** The AI service supports Gemini and Groq as interchangeable providers; `PRIMARY_LLM_PROVIDER` selects the first and the other remains the fallback. Responses stream token-by-token over SSE. The client handles retries with backoff, provider timeout and error paths, and Redis-backed per-user rate limiting; if all providers fail, the service returns a grounded catalog fallback. The same interface powers the standalone assistant and RAG generation. **Demonstrate:** stream a prompt, show a rate-limited request, and force a provider failure to show fallback and error handling. Sources: `apps/ai/app/services/llm.py`, `apps/ai/app/services/rate_limiter.py`, `apps/ai/app/api/routes/chat.py`, `front-end/components/chat/`.

9. **ORM — 1 point.** Django models, migrations, relations, constraints, and transaction-aware services manage application persistence. This keeps schema evolution and multi-user invariants explicit. The AI service deliberately uses psycopg/SQL and does not need to be described as ORM-based. **Demonstrate:** trace a watchlist or discussion write from the service to its model and migration. Source: `backend/apps/`.

10. **Notifications — 1 point.** A recipient-scoped inbox presents follow, post-like, reply, mention, and export-link events with target summaries, pagination, unread counts, and individual/read-all actions. Current visibility checks suppress blocked actors and avoid exposing deleted content. This helps members follow relevant activity without revisiting every discussion. **Demonstrate:** trigger supported events from a second account, inspect the recipient's inbox and unread badge, mark items read, and check updated/deleted target handling. The subject's creation/update/deletion event coverage must also be verified; see the limitations below. Sources: `backend/apps/notifications/`, `front-end/components/navigation/notifications.tsx`.

11. **Advanced search with filters, sorting, and pagination — 1 point.** Discovery provides text search, media-type/genre controls, and paginated results; the watchlist API additionally supports status filtering and item ordering. Backend serializers validate supported query parameters, while the UI exposes navigation and loading/empty/error states. The selected module requires these capabilities to form a complete search workflow; pagination alone is not the entire claim. **Demonstrate:** search for a title, combine supported filters, exercise ordering and page navigation, and explain which operations apply to server results versus the current page. Verify the end-to-end sorting workflow rather than assuming an API option is exposed in the UI. Sources: `front-end/components/discover/discover-experience.tsx`, `front-end/lib/media-api.ts`, `backend/apps/media/`, `backend/apps/watchlists/`. Current search limitations are documented below.

12. **OAuth 2.0 — 1 point.** Google and 42 authentication use allauth provider flows, backend credential handling, callbacks, and a CSRF-protected session exchange into JWT cookies. This gives users an alternative to a local password. **Demonstrate:** complete real provider consent and return to the same-origin application; explain state, callback matching, and account identity. Sources: `backend/apps/authentication/`, `front-end/lib/auth-api.ts`, `front-end/app/backend/[...path]/route.ts`.

13. **Two-factor authentication — 1 point.** Users enroll a TOTP authenticator, confirm activation, and receive recovery codes. Password login then requires a short-lived second-step challenge. Recovery-code handling and protected deactivation/regeneration complete the lifecycle. **Demonstrate:** enable TOTP, sign out/in, reject an invalid code, use a recovery code, and explain disabling/regenerating factors. Sources: `backend/apps/authentication/views/mfa.py`, `front-end/components/profile/account-security.tsx`.

14. **User activity analytics — 1 point.** Authenticated `/profile/analytics` charts combine genre affinity, ratings, format balance, temporal habits, critic divergence, and engagement metrics derived from the user's interaction history. The AI analytics service aggregates the user's view, like, rating and watchlist events; the Django gateway supplies the verified identity, and the frontend renders the results as a personal taste profile. This makes personalization understandable and inspectable by the member. **Demonstrate:** view a new account's empty state, create views, likes, ratings and watchlist events, wait for outbox delivery, refresh the dashboard, and explain how each metric is computed. Sources: `apps/ai/app/services/analytics.py`, `apps/ai/app/repositories/interaction.py`, `apps/ai/app/api/routes/analytics.py`, `front-end/components/profile/profile-analytics.tsx`.

15. **User interaction — 2 points.** Authenticated member messaging provides direct and group conversations, persistent history, unread counts, WebSocket delivery and presence, reconnect handling and history recovery. Member profiles expose profile information, follow/block controls and relationship-aware visibility. **Demonstrate:** two accounts exchange messages in separate sessions, observe presence and history recovery, view each other's profiles, follow/unfollow and block/unblock, and verify that protected content is hidden. Sources: `backend/apps/chat/`, `backend/apps/social/`, `backend/apps/users/`, `front-end/components/messaging/`, `front-end/components/profile/`.

## Individual contributions

### ybouryal — application backend

- Designed and maintained the Django/DRF backend architecture, organizing functionality into models, querysets, serializers, services and API views with documented integration contracts.
- Built the application’s relational data models, migrations, indexes and database constraints; used transactions and row locking to protect concurrent operations.
- Implemented registration, login/logout, email verification, password change/reset, JWT refresh and OAuth integration with Google and 42.
- Integrated TOTP authentication, recovery codes and WebAuthn passkeys through the authentication libraries, including enrollment, login challenges and factor management.
- Added authentication security controls: HttpOnly/Secure cookies, CSRF enforcement, password-bound token revocation, request validation and ownership/visibility checks.
- Built profile APIs, privacy controls and avatar upload/replacement/deletion, including image-content validation, re-encoding and S3-compatible storage integration.
- Implemented follow/unfollow, follower/following lists and counters, blocking/unblocking and relationship-aware access checks.
- Built TMDB-backed movie/TV search, discovery, trending and genre APIs, media persistence, rich title metadata and explicit detail-view activity tracking.
- Implemented watchlist creation/editing/deletion, visibility rules, default lists, title addition/removal/movement, viewing statuses, search and statistics, with concurrent-write protection and targeted cache invalidation.
- Built personal ratings, atomic bulk rating updates, rating summaries/distributions, community aggregates, title reactions and post voting.
- Implemented threaded discussions with nested replies, author-only editing/deletion, backend soft deletion that retains thread structure, personalized vote state and paginated Top/Latest/Trending feeds.
- Built persistent direct/group messaging APIs and authenticated WebSocket consumers, including membership/block checks, live message broadcasting, unread tracking and multi-connection Redis presence.
- Implemented follow, post-like, reply, mention and export-link notifications, with recipient-scoped inboxes, pagination, unread counts, read/read-all actions, deduplication and scheduled retention.
- Integrated the independent AI service through validated gateway endpoints, short-lived signed user identities, recommendation/analytics forwarding and an SSE chat relay. AI algorithms and model generation remained owned by the AI contributor.
- Built activity collection and the durable AI interaction outbox, including event mapping, rating-scale conversion, batched Celery delivery, leased claims, bounded retries and backoff.
- Implemented asynchronous personal-data archive generation, authenticated downloads, emailed expiring links, archive revocation and cleanup, without claiming complete account erasure or GDPR compliance.
- Added backend health/readiness/liveness endpoints, worker/Beat probe code, request identifiers, ECS structured logging, exception logging and persisted background-task results.
- Developed backend regression, authorization, concurrency and integration tests; built the isolated PostgreSQL/Redis test runner and maintained backend CI checks, dependency/security updates, OpenAPI documentation and development guides.
- Served as Technical Lead, coordinating backend architecture and cross-service API contracts with the frontend, AI and DevOps contributors.
- **Challenges and solutions**
- Connecting the frontend and backend: We agreed on the data each request should send and receive, and tested the features together to catch mistakes.
- Preventing duplicate watchlist entries: Two requests could add the same title at once. We added database rules to keep each title from appearing twice in the same list.
- Keeping messages after a disconnection: We saved messages in the database so users could reload their conversations when they connected again.
- Sending activity to AI without slowing the website: We sent activity in the background and retried failed deliveries instead of making users wait.
- Testing without affecting existing data: We created a separate test environment that could be cleaned up without touching the running application’s data.

### moraouf — frontend, user experience, and AI chat

- Built the Next.js 16 / React 19 / TypeScript frontend foundation, App Router pages, shared layouts, responsive navigation, reusable UI components, and Tailwind CSS styling.
- Implemented movie and TV discovery experiences, including search, filtering, pagination, trending galleries, rich title pages, trailers, cast information, and recommendation displays connected to the backend REST APIs.
- Developed account-facing interfaces for registration, login, OAuth redirects, profile editing, avatars, privacy settings, password management, TOTP challenges, and passkey flows, integrating frontend form validation and backend error handling.
- Built social and community interfaces for following and blocking, watchlists, ratings, reactions, threaded discussions, voting, and notifications, with loading, empty, and error states.
- Implemented direct and group messaging interfaces using authenticated WebSocket connections, live message delivery, presence/heartbeat handling, reconnection, and conversation-history recovery.
- Integrated the AI assistant into a dedicated chat workspace and shared interface, consuming streamed responses over SSE, rendering incremental answers and linked sources, and supporting conversation history, cancellation, and failure states. AI retrieval and model generation are implemented by the AI-service contributor.
- Integrated the frontend with Django REST endpoints through the Next.js same-origin API proxy, including session-aware requests, CSRF handling, typed client services, and user-facing error feedback.
- Developed personal analytics views, responsive charts, account data-export interactions, and supporting legal pages.
- Added browser-focused tests and frontend quality tooling, including Playwright scenarios, linting, formatting, and TypeScript checks; collaborated with backend and AI owners to align API contracts and end-to-end user flows.

### abounade — AI service and catalog

- Built the FastAPI AI service and its catalog, recommendation, RAG/chat and analytics APIs, including readiness checks, verified internal-JWT dependencies and data export/import.
- Built the offline catalog pipeline: TMDB source ingestion and daily-export queue, JIT enrichment, MiniLM text embeddings, CLIP poster embeddings, pgvector/HNSW search, and seed generation/verification.
- Implemented content-based and hybrid recommendations, cold-start fallbacks, RAG retrieval and query strategy, streaming generation and provider fallback.
- Added AI observability and operations: ECS structured logs, Prometheus metrics, request telemetry, schema initialization, concurrency hardening and the offline Makefile/smoke-test workflow.
- Added the AI test suite, evaluation notebooks and benchmark methodology; maintained the AI README and deployment configuration.
- **Offline catalog collection:** built a reproducible TMDB daily-export queue and ingestion worker so the catalog can be rebuilt without live TMDB calls at request time; queue state and resumable runs keep partial failures recoverable.
- **Compute and catalog-size constraints:** the first catalog was limited to roughly 6k titles by CPU embedding and ingestion time. Queue-based bulk ingestion, batched text/poster embedding and HNSW indexing raised the production catalog to roughly 32k titles while keeping search latency low.
- **Titles missing from the catalog:** resolved this coverage gap with JIT enrichment instead of treating uncatalogued titles as unavailable; requests fetch and embed the missing seed on demand, while poster embedding is deferred to the background.
- **Retrieval grounding:** addressed weak or empty retrieval with the similarity-floor ladder, media-type intent detection, citation caps and a grounded catalog fallback, so the assistant does not invent titles when the candidate pool is poor.

### DevOps engineer — moirhira

- Designed the root Docker Compose topology for frontend, Django API, Celery
  worker/beat, AI service, PostgreSQL databases, and Redis services.
- Built Nginx routing for HTTPS, frontend/API routing, WebSockets, and public
  object-storage paths.
- Integrated SeaweedFS S3-compatible storage: bucket/identity initialization and
  a repeatable policy that exposes only public avatar/static prefixes while
  keeping GDPR exports private.
- Built observability: Prometheus scrape configuration, PostgreSQL/Redis
  exporters, Grafana provisioning/dashboard, alert rules, Alertmanager, and
  Discord notifications.
- Built centralized logging with Logstash, Elasticsearch, Kibana, retention
  policy, and SeaweedFS-backed Elasticsearch snapshots.
- Built GitHub Actions workflows for tests, health checks, dependency audit,
  Trivy image scanning, sequential GHCR publishing, and runner-disk cleanup.
- Diagnosed integration issues involving SeaweedFS IAM/policies, Elasticsearch
  snapshots, CI scan disk pressure, credentials, startup ordering, and frontend
  routing through Nginx.
- Produced architecture diagrams and operational documentation.

## Contributing

Bug reports, documentation improvements, and pull requests are welcome. Read the [contribution guide](CONTRIBUTING.md) for local setup, checks, and pull requests, and the [Code of Conduct](CODE_OF_CONDUCT.md) for community standards and private reporting.

## Resources

### Project documentation

- [Backend documentation](backend/README.md) — API contracts, authentication, storage, outbox delivery, exports, and tests.
- [AI service documentation](apps/ai/README.md) — recommendation/RAG internals, pipelines, configuration, and benchmark methodology.
- [AI notebooks](apps/ai/notebooks/README.md) — catalog, embeddings, retrieval quality, and analytics experiments.
- [Frontend documentation](front-end/README.md) and [browser test guide](front-end/docs/e2e-testing.md).
- [Member messaging](front-end/components/messaging/README.md) and [AI chat](front-end/components/chat/README.md) — distinct protocols and history behavior.
- [Backend security assessment](backend/docs/security/assessment.md) — documented evidence, regression checks, and remaining limits; not a certification of the complete deployment.

### Technical references

- [Next.js](https://nextjs.org/docs), [React](https://react.dev/learn), [TypeScript](https://www.typescriptlang.org/docs/), and [Tailwind CSS](https://tailwindcss.com/docs).
- [Django](https://docs.djangoproject.com/en/6.0/), [Django REST Framework](https://www.django-rest-framework.org/), [Django Channels](https://channels.readthedocs.io/), and [Celery](https://docs.celeryq.dev/).
- [django-allauth](https://docs.allauth.org/en/latest/), [SimpleJWT](https://django-rest-framework-simplejwt.readthedocs.io/), and [MDN WebAuthn](https://developer.mozilla.org/en-US/docs/Web/API/Web_Authentication_API).
- [FastAPI](https://fastapi.tiangolo.com/), [SentenceTransformers](https://www.sbert.net/), and [CLIP](https://github.com/openai/CLIP).
- [PostgreSQL](https://www.postgresql.org/docs/16/), [pgvector](https://github.com/pgvector/pgvector), [Redis](https://redis.io/docs/latest/), and [SeaweedFS](https://github.com/seaweedfs/seaweedfs/wiki).
- [SeaweedFS S3 API](https://github.com/seaweedfs/seaweedfs/wiki/Amazon-S3-API), [GitHub Actions](https://docs.github.com/actions), and [Trivy](https://trivy.dev/latest/docs/).
- [Docker Compose](https://docs.docker.com/compose/), [Nginx](https://nginx.org/en/docs/), [Prometheus](https://prometheus.io/docs/introduction/overview/), [Grafana](https://grafana.com/docs/grafana/latest/), and [Elastic](https://www.elastic.co/docs).
- [TMDB API](https://developer.themoviedb.org/docs/getting-started), [Gemini API](https://ai.google.dev/gemini-api/docs), and [Groq](https://console.groq.com/docs/overview).
- [Playwright](https://playwright.dev/docs/intro), [OWASP Cheat Sheet Series](https://cheatsheetseries.owasp.org/), and [MDN WebSockets](https://developer.mozilla.org/en-US/docs/Web/API/WebSockets_API).

### AI usage disclosure

AI tools were used as assistants rather than authors.

| Task area | How AI helped | Human validation |
| --- | --- | --- |
| Debugging and troubleshooting | Interpreted errors and suggested likely causes across application, container and CI failures | The owner reproduced the issue and verified the fix |
| Code review | Reviewed changes for edge cases, consistency and security concerns | The owning developer triaged findings and accepted or rejected them |
| Architecture and research | Compared approaches and explained trade-offs | The team made the final decisions |
| Testing and QA | Suggested edge cases and regression scenarios | The team implemented and ran the tests |
| Documentation | OpenWiki was used with AI assistance to structure and maintain project documentation | The team checked claims and commands against the repository and running services |
| Backend Security Assessment | Run a full pentest on backend | Validate and triage found vulnerabilities and fix them |

## License

CineBox is released under the [MIT License](LICENSE).
