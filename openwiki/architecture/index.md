# Files

- [FastAPI AI Service Architecture](ai-service.md) - Layering, data schema, embedding pipeline, recommendation strategies, RAG chat, and operational behavior of the standalone Python AI service under apps/ai.
- [Django Backend Architecture](backend.md)
- [Next.js Frontend Architecture](frontend.md) - Route structure, same-origin backend proxy, cookie-session handling, API client modules, component organization, and test setup of the Next.js App Router frontend under front-end/.
- [Deployment and Infrastructure](infrastructure.md) - Docker Compose service inventory, nginx routing, SeaweedFS bucket and identity bootstrap, image builds, make targets, and GitHub Actions CI/security workflows for the CineBox platform.
- [Observability and Logging](observability.md) - Metrics, health probes, Prometheus scrape targets and alerts, Grafana dashboards, Alertmanager Discord routing, and the ELK log pipeline with retention and snapshots.
- [System Architecture Overview](overview.md)
- [Security and Authentication Model](security.md) - Identity planes, cookie and CSRF rules, OAuth/MFA/passkey flows, per-domain authorization, blocks and privacy, internal AI JWT, secret handling, upload validation, and private object storage.
