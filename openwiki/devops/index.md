# Files

- [CI, Security Gates, and Image Publishing](ci-cd.md) - GitHub Actions workflows, triggers, job commands, Compose integration tests, Trivy scans, GHCR publishing, permissions, and known coverage gaps.
- [Compose Topology and Startup](compose-topology.md) - Complete Docker Compose service inventory, dependencies, healthchecks, port bindings, volumes, environment anchors, startup ordering, and root-vs-backend-local differences.
- [Nginx Edge and TLS](nginx-and-tls.md) - Nginx image/config/entrypoint — HTTP-to-HTTPS redirect, self-signed TLS bootstrap, every location/upstream, headers, timeouts, SSE/WebSocket behavior, static and object-storage routing, and exposure boundaries.
- [Observability and ELK Operations](observability-and-elk.md) - Operational detail for Prometheus targets/alerts, Grafana provisioning and panels, Alertmanager/Discord, ECS log fields, Logstash transforms, Elasticsearch ILM/SLM, Kibana setup, and health signals.
- [Runbooks, Backup, and Recovery](runbooks-and-backup.md) - Operational runbooks for health, Celery/outbox, GDPR exports, database/Redis/S3/AI/email/ELK failures, backups and restores, destructive resets, and escalation signals.
- [Object Storage and Seed Data](storage-and-seeds.md) - SeaweedFS buckets, identities, bucket policy, Django storage aliases, GDPR private objects, Elasticsearch snapshots, AI seed modes/download, and safe reset rules.
