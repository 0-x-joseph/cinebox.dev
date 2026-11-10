# Files

- [API Endpoint Reference](api-endpoints.md) - Complete catalog of Django /api/v1 endpoints, WebSocket routes, operational endpoints, and the internal FastAPI AI routes, with methods, authentication, and owning modules.
- [Configuration Reference](configuration.md) - Variable-by-variable reconciliation of root Compose, Django settings, AI settings, frontend environment, and the example files, including build-time versus runtime behavior and known mismatches.
- [Data Model Reference](data-model.md) - Complete persisted model and table inventory for the Django application database and the separate pgvector AI database, with constraints, indexes, relationships, and cross-service key conventions.
- [Operations and Troubleshooting](operations.md) - Day-2 runbook for starting, verifying, inspecting, and recovering the CineBox Compose stack, including Celery outbox, GDPR exports, seeds, logs, and destructive reset warnings.
- [Testing and Quality Gates](testing.md) - Commands, coverage boundaries, environment requirements, and CI mapping for the Django, FastAPI, and Next.js test suites, linting, security scans, and image scanning.
