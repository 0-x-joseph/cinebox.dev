*This project has been created as part of the 42 curriculum by moirhira , abounade, 
moraouf, ybouryal.*

# CineBox — intelligent movie social platform

> ⚠️ **Before submission:** replace every **TEAM INPUT REQUIRED** marker,
> especially the 42 logins, team roles, module choices/points, database schema,
> and feature ownership. Those entries must reflect the final team agreement.

## Description

CineBox is a containerized movie and TV social platform. It combines a Next.js
web experience, a Django backend, and an independent AI recommendation service.
Users can discover titles, manage profiles, interact socially, and receive
personalized recommendations and conversational assistance.

The project runs as one reproducible Docker Compose stack. Nginx is the public
entry point; PostgreSQL and Redis provide state and background-job support;
SeaweedFS stores media; Prometheus/Grafana/Alertmanager provide observability;
and the ELK stack centralizes logs.

### Key features

- **⚠️ FRONTEND TEAM INPUT REQUIRED:** final user-facing feature summary and screenshots.
- **⚠️ BACKEND TEAM INPUT REQUIRED:** final API, authentication, social, and real-time feature summary.
- **⚠️ AI TEAM INPUT REQUIRED:** final recommendation, RAG chat, catalog, and analytics feature summary.
- **DevOps:** one-command local deployment, HTTPS reverse proxying, object storage,
  centralized logs, metrics dashboards, Discord alerts, health checks, and CI image security scanning.

## Architecture

~~~mermaid
flowchart LR
    User[Browser] -->|HTTPS| Nginx[Nginx]
    Nginx -->|pages| Frontend[Next.js frontend]
    Nginx -->|API and WebSocket| Backend[Django API]
    Nginx -->|avatars and static files| Storage[SeaweedFS object storage]
    Backend --> DB[(PostgreSQL)]
    Backend --> Redis[(Redis)]
    Backend -->|internal authenticated request| AI[AI service]
    AI --> AIDB[(PostgreSQL + pgvector)]
    Backend -. logs .-> ELK[ELK]
    AI -. logs .-> ELK
    Backend -. metrics .-> Prometheus[Prometheus]
    AI -. metrics .-> Prometheus
    Prometheus --> Grafana[Grafana]
    Prometheus --> Alertmanager[Alertmanager → Discord]
~~~

Detailed diagrams for Compose, Nginx, monitoring, ELK, SeaweedFS, and CI/CD are
available in [docs/devops-diagrams.md](docs/devops-diagrams.md).

## Team information

| Member | Role(s) | Responsibilities |
| --- | --- | --- |
| **⚠️ TEAM INPUT REQUIRED — [LOGIN]** | Product owner / project manager | Define the agreed scope, milestones, and final delivery process. |
| **⚠️ TEAM INPUT REQUIRED — [LOGIN]** | Frontend developer | Own the user interface, usability, and frontend tests. |
| **⚠️ TEAM INPUT REQUIRED — [LOGIN]** | Backend developer | Own the Django API, data model, authentication, and business logic. |
| **⚠️ TEAM INPUT REQUIRED — [LOGIN]** | AI developer | Own the AI service, recommendation logic, RAG, and AI tests. |
| **⚠️ DEVOPS — replace with your 42 login** | DevOps engineer | Own Compose orchestration, reverse proxy, object storage, observability, logging, CI/CD, documentation, and deployment verification. |

Adjust this table to the real team. A person may have more than one role; do not
add people who did not contribute to the submitted project.

## Project management

> ⚠️ **TEAM INPUT REQUIRED:** replace this section with the team’s real process.

Suggested final wording, only if accurate:

- Work was divided by frontend, backend, AI, and DevOps ownership.
- Work items were tracked with GitHub Issues and reviewed through pull requests.
- The team held regular planning and integration meetings.
- GitHub was used for source control and code review; Discord was used for daily
  communication and operational alerts.

## Technical stack

| Area | Technology | Why it is used |
| --- | --- | --- |
| Frontend | **⚠️ FRONTEND TEAM INPUT REQUIRED** | Add the final framework, UI libraries, state strategy, and justification. |
| Backend | **⚠️ BACKEND TEAM INPUT REQUIRED** | Add the final backend libraries and design choices. |
| AI | **⚠️ AI TEAM INPUT REQUIRED** | Add the final model, retrieval, vector-search, and provider choices. |
| Application database | PostgreSQL 16 | Reliable relational storage for the Django application. |
| AI database | PostgreSQL 16 + pgvector | Stores the AI catalog and supports vector similarity search. |
| Cache, channels, jobs | Redis 7 | Separates cache, Celery broker, and WebSocket/channel workloads into dedicated instances. |
| Containers | Docker and Docker Compose | Makes the multi-service environment reproducible. |
| Reverse proxy | Nginx | Terminates TLS and routes one public origin to frontend, backend, WebSockets, and public assets. |
| Object storage | SeaweedFS with S3 API | Stores avatars/static assets independently from containers and Elasticsearch recovery snapshots. |
| Metrics | Prometheus, PostgreSQL/Redis exporters | Scrapes application and infrastructure metrics. |
| Dashboards | Grafana | Visualizes availability, request rate, latency, CPU, and memory. |
| Alerts | Alertmanager + Discord | Routes Prometheus alerts to the team. |
| Centralized logs | Elasticsearch, Logstash, Kibana | Collects structured logs, makes them searchable, and supports investigation. |
| CI/CD | GitHub Actions, GHCR, pip-audit, Trivy | Tests builds, audits dependencies, scans images, and publishes approved images. |

### DevOps design choices

- Nginx is the normal public entry point. Internal services communicate through
  the Compose network rather than exposing all ports.
- SeaweedFS uses separate identities and buckets for the application and
  Elasticsearch snapshots. Only avatars and static prefixes are anonymously
  readable; GDPR exports remain private.
- Prometheus collects metrics; Grafana queries Prometheus for dashboards; and
  Alertmanager handles notifications.
- Logstash indexes service logs in Elasticsearch; Kibana is used for incident
  investigation. Elasticsearch has retention and snapshot configuration.
- CI uses pip-audit for Python dependency CVEs and Trivy for final image
  scanning. Images are processed sequentially to prevent CI disk exhaustion.

## Instructions

### Prerequisites

- Git
- Docker Engine and the Docker Compose plugin (Docker Desktop is suitable on
  macOS/Windows)
- At least **8 GB RAM** available to Docker
- Ports 443, 8080, 3000, 3002, 5601, 8333, 9090, 9093, and 9200 available when
  their services are used
- A TMDB API key
- An AI provider key for the selected provider, if AI generation is enabled
- Optional: GitHub CLI (gh) for downloading the private full AI catalog seed

### Configure the environment

From the repository root:

~~~bash
git clone <repository-url>
cd ft_devops
cp .env.example .env
~~~

Open .env and fill every required secret. **Do not commit this file.** At
minimum, configure:

- Django/database values: SECRET_KEY, DB_NAME, DB_USER, DB_PASSWORD
- External services: TMDB_API_KEY and the chosen AI-provider key
- Internal service authentication: AI_SERVICE_SECRET
- Object-storage identities: S3_BOOTSTRAP_*, S3_*, ELASTIC_S3_*
- Grafana credentials: GF_SECURITY_ADMIN_USER, GF_SECURITY_ADMIN_PASSWORD
- Elasticsearch/Kibana passwords and encryption keys

Optional OAuth and mail variables are documented in .env.example. Configure
Google/42 callback URLs only when those providers are enabled.

### Start the standard stack

~~~bash
make up
~~~

Compose builds images, waits for dependencies through health checks, runs Django
migrations, creates the storage policy, and starts runtime services.

Open [https://localhost](https://localhost). The local TLS certificate may need
a browser security exception during development.

### Start with the full AI catalog

The normal stack uses the small catalog seed. For the full catalog:

~~~bash
make seed-download
make up-full
~~~

While the repository is private, authenticate GitHub CLI first if needed:

~~~bash
gh auth login
make seed-download
~~~

### Useful commands

| Command | Purpose |
| --- | --- |
| make up | Build and start the standard stack. |
| make up-full | Download/check the full AI seed if needed, then start full-catalog mode. |
| make ps | Show service status. |
| make logs | Follow logs from all services. |
| make test | Run backend and AI test suites. |
| make migrate | Run the backend migration/bootstrap job manually. |
| make down | Stop containers while preserving volumes. |
| make clean | Stop containers and remove orphans. |
| make reset-data | **Destructive:** after explicit confirmation, remove Compose volumes and reset persisted data. |

### Service access

| Service | URL | Notes |
| --- | --- | --- |
| CineBox application | https://localhost | Normal browser entry point. |
| Frontend development port | http://localhost:3000 | Local-only binding; use Nginx/HTTPS for integrated routing. |
| Grafana | http://localhost:3002 | Sign in with the Grafana credentials in .env. |
| Prometheus | http://localhost:9090 | Targets, PromQL, and alert-rule inspection. |
| Alertmanager | http://localhost:9093 | Alert routing/status. |
| Kibana | http://localhost:5601 | Centralized log search and saved dashboards. |
| Elasticsearch | http://localhost:9200 | Local-only binding; administration/development only. |
| SeaweedFS S3 API | http://127.0.0.1:8333 | Local-only binding; do not expose publicly. |

### Verify the deployment

~~~bash
make ps
docker compose exec -T api python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/api/v1/health/ready/').status == 200"
docker compose exec -T ai-api python -c "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8000/health/ready').status == 200"
~~~

If a service fails:

~~~bash
docker compose logs --tail=100 <service-name>
~~~

## Database schema

> ⚠️ **BACKEND TEAM INPUT REQUIRED:** add the final Django ER diagram, table
> descriptions, important key fields/types, and relationship explanation.

> ⚠️ **AI TEAM INPUT REQUIRED:** add the AI catalog/pgvector schema diagram and
> explain its tables, embeddings, and indexes.

The project deliberately uses separate PostgreSQL databases: one for CineBox
application data and one for the AI catalog/vector workload.

## Features list and ownership

| Feature | Description | Owner(s) |
| --- | --- | --- |
| **⚠️ FRONTEND TEAM INPUT REQUIRED** | Complete final list of screens, UX features, and accessibility work. | Frontend team |
| **⚠️ BACKEND TEAM INPUT REQUIRED** | Complete final list of API, auth, social, notification, chat, and GDPR features. | Backend team |
| **⚠️ AI TEAM INPUT REQUIRED** | Complete final list of recommendation, chat/RAG, profile analytics, and catalog features. | AI team |
| Containerized environment | Docker Compose defines application, data, storage, monitoring, and logging services with health-aware dependency ordering. | DevOps |
| Secure entry point | Nginx provides TLS, path-based routing, WebSocket forwarding, and a single public origin. | DevOps |
| Object-storage integration | SeaweedFS S3 stores public avatars/static files, private GDPR exports, and Elasticsearch snapshots with separate IAM identities. | DevOps |
| Monitoring and alerts | Prometheus, exporters, Grafana provisioning, Alertmanager, and Discord notifications. | DevOps |
| Centralized logging | Logstash ingestion, Elasticsearch retention/snapshots, Kibana setup, and service log volumes. | DevOps |
| Delivery security gate | GitHub Actions runs tests, pip-audit, Trivy image scanning, and GHCR publishing. | DevOps |

## Modules and point calculation

> ⚠️ **TEAM INPUT REQUIRED:** complete this section from the official
> ft_transcendence subject and the team’s actual selected modules. Do not claim
> points for infrastructure work unless the subject/evaluator classifies it as a
> chosen module.

| Module | Major / Minor | Points | Implementation and justification | Owner(s) |
| --- | --- | ---: | --- | --- |
| **⚠️ TEAM INPUT REQUIRED** | — | — | Add every selected official module and its real implementation. | — |
| **Total** |  | **⚠️ Calculate from the official subject** |  |  |

## Individual contributions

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

### Other contributions

- **⚠️ FRONTEND TEAM INPUT REQUIRED:** describe each contributor’s concrete
  screens, components, tests, and design work.
- **⚠️ BACKEND TEAM INPUT REQUIRED:** describe each contributor’s concrete APIs,
  models, security work, tests, and migrations.
- **⚠️ AI TEAM INPUT REQUIRED:** describe each contributor’s concrete models,
  retrieval/recommendation work, datasets, tests, and evaluation.

## Security and operational notes

- Never commit .env, .secrets/, OAuth secrets, Discord webhook URLs, S3 access
  keys, or database passwords.
- SeaweedFS credentials are deliberately suppressed in setup logs. Rotate any
  secret displayed in a terminal, CI log, or chat.
- make reset-data deletes persisted Compose data. It is for local reset only.
- Local addresses are development defaults. A production deployment needs a
  domain, trusted TLS certificates, restricted administration endpoints, external
  backups, secret management, and an environment-specific review.

## Resources

### Technical references

- [Docker Compose documentation](https://docs.docker.com/compose/)
- [Django documentation](https://docs.djangoproject.com/)
- [Next.js documentation](https://nextjs.org/docs)
- [FastAPI documentation](https://fastapi.tiangolo.com/)
- [PostgreSQL documentation](https://www.postgresql.org/docs/)
- [pgvector documentation](https://github.com/pgvector/pgvector)
- [SeaweedFS S3 API documentation](https://github.com/seaweedfs/seaweedfs/wiki/Amazon-S3-API)
- [Nginx documentation](https://nginx.org/en/docs/)
- [Prometheus documentation](https://prometheus.io/docs/)
- [Grafana documentation](https://grafana.com/docs/)
- [Elastic documentation](https://www.elastic.co/guide/)
- [GitHub Actions documentation](https://docs.github.com/actions)
- [Trivy documentation](https://trivy.dev/latest/docs/)

### AI usage disclosure

AI assistance was used for documentation drafting, technology explanation,
troubleshooting hypotheses, and improving configuration and operational
guidance. Suggestions were reviewed, adapted, and validated by the team against
the repository and running services before use.

> ⚠️ **TEAM INPUT REQUIRED:** expand this disclosure with any other AI tools,
> prompts, assets, code, research, or generated content used by frontend,
> backend, and AI teams. State what was generated and what was reviewed or
> written by team members.

## License

> ⚠️ **TEAM INPUT REQUIRED:** add the agreed license or academic-use terms.
