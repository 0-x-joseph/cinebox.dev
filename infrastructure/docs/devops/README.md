# CineBox DevOps guide

This is the standalone DevOps documentation for study, demonstration and operations. It preserves the useful content
from `openwiki/devops/` and corrects the findings reviewed against repository source on 2026-11-14. It is manually
maintained; it does not claim that every procedure has been executed or every integration verified.

## Reading order

| Order | Guide | What you should be able to explain |
|---|---|---|
| 1 | [Quickstart](quickstart.md) | Configure, start and verify the stack |
| 2 | [Compose topology](compose-topology.md) | Services, dependencies, ports, volumes and failure boundaries |
| 3 | [Container builds](container-builds.md) | Images, build stages, non-root users and runtime roles |
| 4 | [Nginx and TLS](nginx-and-tls.md) | HTTPS, routing, WebSockets and both AI streaming paths |
| 5 | [Storage and seeds](storage-and-seeds.md) | S3 identities, public/private data, seeds and safe initialization |
| 6 | [Observability and ELK](observability-and-elk.md) | Metrics, exporters, alerts, dashboards, logs and snapshots |
| 7 | [CI/CD](ci-cd.md) | Tests, security gates, sequential image publishing and its limits |
| 8 | [Runbooks and backup](runbooks-and-backup.md) | Diagnose failures, preserve data and verify recovery |

## Current implementation caveats

Documentation corrections do not change application behavior. Verify these source issues before a demonstration:

- Seed download uses `--clobber`, which is incompatible with older GitHub CLI versions such as 2.4.0.
- Grafana JSON contains exported server metadata; an old folder UID can prevent provisioning after recreation.
- Celery command log filenames and Logstash input patterns differ; the observability guide explains the mismatch.
- Database failure alerts do not separately cover exporter scrape failure or disappearing targets.
- General database/monitoring backups are manual; Elasticsearch has a scheduled snapshot policy.
- Root Beat has no active healthcheck. Redis Channels has no exporter.

## Demonstration checklist

1. Explain startup through storage setup and migrations before API and Nginx.
2. Show HTTPS routing and a working WebSocket or streamed AI response.
3. Explain why only avatars/static are anonymous and GDPR exports require authorization or a signature.
4. Identify each exporter and distinguish scrape availability from database reachability and application readiness.
5. Trace one log from the application file through Logstash to Elasticsearch/Kibana.
6. Explain ILM retention versus SLM snapshots, including the same-host recovery limitation.
7. Walk through CI dependencies, scan scope and SHA-tagged image publication.
8. Describe a backup and independent restore verification; distinguish documented steps from tests actually performed.

## Maintenance

Keep these guides aligned with source code. Links into OpenWiki provide broader application context and are not copied
here. Generated OpenWiki files should be refreshed by their generator rather than edited through this documentation.
Only `.github/workflows/ci.yml` and `backend.ci.yml` are present in the reviewed tree; no scheduled wiki workflow is
currently checked in, despite the repository instruction describing one.
