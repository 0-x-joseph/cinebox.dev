# Files

- [API Reference: Auth, Users, and Media](api-auth-users-media.md) - Endpoint-level reference for authentication/accounts, users/profiles/avatars, media catalog, health, and docs, including request/response fields, auth/CSRF, pagination, and errors.
- [API Reference: Chat, AI Gateway, and GDPR](api-chat-ai-gdpr.md) - Endpoint reference for chat REST/WebSocket, Django AI gateway, direct FastAPI AI routes, GDPR exports, SSE frames, and the gateway-vs-direct auth matrix.
- [API Endpoint Reference](api-endpoints.md) - Cross-domain API conventions and route index, linking to the detailed auth/users/media, social/content, and chat/AI/GDPR endpoint pages.
- [API Reference: Social, Posts, Reactions, Preferences, and Watchlists](api-social-posts-watchlists.md) - Detailed endpoint reference for follow/block, posts/threads, votes/reactions, ratings, watchlists, and notifications with parameters, auth/ownership, pagination, errors, and side effects.
- [Configuration Reference](configuration.md) - Variable-by-variable reconciliation of root Compose, Django settings, AI settings, frontend environment, and the example files, including build-time versus runtime behavior and known mismatches.
- [AI Data Model Reference](data-model-ai.md) - Full pgvector schema — catalog and child tables, vector columns, interactions, conversations, ingest queue, every index including HNSW, migration lifecycle, and embedding-version semantics.
- [Backend Data Model Reference](data-model-backend.md) - Full Django model inventory with fields, constraints, indexes, relationships, denormalized counters, soft deletes, and cross-service key conventions.
- [Data Model Reference](data-model.md) - Index of the two database schemas and the cross-service identity keys that connect Django and the AI service.
- [Operations and Troubleshooting](operations.md) - Day-2 runbook for starting, verifying, inspecting, and recovering the CineBox Compose stack, including Celery outbox, GDPR exports, seeds, logs, and destructive reset warnings.
- [Testing and Quality Gates](testing.md) - Commands, coverage boundaries, environment requirements, and CI mapping for the Django, FastAPI, and Next.js test suites, linting, security scans, and image scanning.
