# 01 - Cinebox backend

                    +-------------------------+
                    |         CINEBOX         |
                    | Discover. Discuss. Share.|
                    +-------------------------+

  A movie discovery and social platform.

  Backend focus:
    - Identity and access control.
    - Social data and real-time communication.
    - Reliable integration with the AI service.
    - Storage, privacy, testing, and operations.

  Scope: implemented backend + explicitly marked future work.

# 02 - Responsibilities and stack

  Python 3.14 + Django 6 + Django REST Framework
    HTTP APIs, validation, permissions, ORM, and migrations.

  Daphne + Django Channels
    One ASGI application for HTTP and WebSockets.

  PostgreSQL 16 + three Redis instances
    Persistent domain data; separate cache, broker, channels.

  Celery worker + Beat
    Background exports, AI interaction delivery, retention.

  SeaweedFS + S3-compatible storage
    Public assets and private personal-data exports.

  Design: modular Django backend; AI is a separate service.

# 03 - Architecture and request flow

  Browser / frontend
          |
       HTTPS / WSS
          v
        Nginx ------ public assets ------> S3 gateway
          |
          v
    Daphne / ASGI
          |
          +---- Django / DRF ------------> PostgreSQL
          +---- Channels ---------------> Redis channels
          +---- Cached reads -----------> Redis cache
          +---- Background jobs --------> Redis broker
          +---- AI proxy ---------------> AI service
                                              ^
    Beat ---> Redis broker ---> Celery worker -+

  Logical flow; deployment integration is a separate check.

# 04 - Database and application domains

  User ----< Watchlist ----< WatchlistItem >---- Media
    |
    +------< Post ----< Reply / Vote
    +------< Follow / Block
    +------< Notification
    +------< ConversationParticipant >---- Conversation
    +------< ExportRequest

  Django ORM manages relationships and migrations.
  Users have UUID primary keys.

  Database constraints prevent duplicate watchlist entries
  and enforce one default watchlist per user.

  Private resources are scoped to the requesting user.
  Chat creation uses transactions and ordered row locks.

# 05 - Authentication and account security

  Password login ------> dj-rest-auth ------> JWT cookies
  Google / 42 ---------> allauth session --+       ^
                                         |       |
                   CSRF-protected session exchange

  access-token:  HttpOnly; Secure by default; Path=/
  refresh-token: HttpOnly; Path=/api/v1/auth/
  JWT values are not returned in login/refresh JSON bodies.

  Cookie-authenticated writes require X-CSRFToken.
  Refresh reads the refresh cookie, not a body token.

  Additional flows:
    - TOTP second factor and recovery codes.
    - WebAuthn passkeys.
    - Email confirmation and password-reset links.

# 06 - Social features and notifications

  Profiles, follow/block relationships, posts, and replies.
  Watchlists: public, private, or followers-only visibility.
  Ratings and votes connect users to media and discussions.

        Follow / Reply / Upvote / Mention
                        |
                 Django signals
                        v
               Notification service
                        |
                        v
               PostgreSQL ---> REST API

  Notifications support unread counts and read state.
  Read notifications expire after 90 days by default.
  Unread notifications are preserved by the retention task.

# 07 - Real-time chat and presence

  /ws/chat/<conversation_id>/       /ws/presence/

  Browser cookie ---> JWT middleware ---> User identity
                             |
                  Participant / block checks
                             |
                 Persist message in PostgreSQL
                             |
                  Channels group broadcast

  Origin validation protects the WebSocket entrypoint.
  Credentials in query strings are rejected.
  Presence uses connection tracking and expiry.
  REST endpoints expose conversations and message history.

  Ordered user locks prevent duplicate concurrent creation
  of the same direct conversation on PostgreSQL.

# 08 - AI gateway and background delivery

  User action ---> Activity ---> Interaction outbox (DB)
                                       |
                               Beat every 10 seconds
                                       |
                              Celery per-user batches
                                       |
                             AI bulk interaction import

  Failed delivery increments attempts and uses backoff.
  Successful delivery marks the interaction rows delivered.
  Retries are bounded; this is not exactly-once delivery.

  Direct API requests use the authenticated AI proxy.
  Internal per-user JWTs identify the caller to the AI.
  Chat responses can be relayed as an SSE stream.

# 09 - Storage and personal-data exports

  One S3-compatible bucket; different access boundaries:

    static/*               Public application assets
    avatars/*              Public profile images
    gdpr-private-data/*    Private personal-data exports

  Avatars: validate image bytes, limit size, re-encode,
  and store an object key instead of uploaded bytes in DB.

  Export flow:
    Request ---> Celery ---> gzip JSON ---> Private object
                                                |
                   Authenticated download <-----+
                   Optional emailed signed link

  Export access is user-scoped and expiration-aware.
  Serve objects through the S3 gateway, never the filer.

# 10 - Observability and service health

  API / worker / Beat ---> ECS JSON logs
                            |
                    Request correlation ID

  /metrics                   Prometheus integration
  /api/v1/health/live/        Application liveness
  /api/v1/health/ready/       DB/cache/migration inspection

  Backend-local Compose defines role-specific probes:
    API: readiness endpoint.
    Worker: ping the worker in this container.
    Beat: PID + scheduler heartbeat + broker connectivity.

  Django admin includes Control Room operational panels.
  Root infrastructure provides ELK and Prometheus/Grafana.
  Verify log collection and role probes in the final stack.

# 11 - Security hardening and CI

  Implemented hardening:
    - SHA-256 cache parameter fingerprints.
    - Private Beat runtime directory with ownership checks.
    - Non-root application containers.
    - Patched Django, DRF, and PyJWT dependencies.

  Reusable backend CI:
    Ruff lint/format | Bandit | Dependency audit | Tests

  Tests use PostgreSQL 16 and upload coverage XML.
  Bandit scans project code, not installed dependencies.
  Security scans are scheduled daily at 06:00 UTC.

  Parent workflow must call the reusable backend jobs.
  Passing scanners does not prove absence of vulnerabilities.

# 12 - Testing and live demonstration

  Local checks from backend/ with test configuration:

    poetry run ruff check .
    poetry run ruff format --check .
    poetry run python manage.py makemigrations --check --dry-run
    poetry run coverage run manage.py test --noinput

  Live demonstration with two disposable users:
    1. Sign in; inspect cookie flags without showing values.
    2. Show a private resource rejects another user.
    3. Follow, reply, and inspect a notification.
    4. Exchange a chat message between two browser sessions.
    5. Upload an avatar; request a private data export.
    6. Show health, metrics, and redacted structured logs.

  Rerun checks before evaluation; do not claim stale results.

# 13 - WAF and Vault: planned, not implemented

  Browser ---> Nginx + ModSecurity v3 + OWASP CRS ---> App
                   Blocking mode after tuning
                   No public upstream bypass

  Vault (TLS + persistent encrypted storage)
       |
       v
  Vault Agent inside each application container
       |
       +-- supervises app; injects secrets into its environment

  Plan: least-privilege identities and controlled rotation.
  Non-secret configuration remains in Compose.
  Management commands also need agent-backed execution.

  WAF + Vault is one major module: not claimed as complete.
  Vault Community is free to self-host, but source-available.

# 14 - Limitations and next steps

  Complete root-stack integration before claiming deployment:
    - Reconcile S3 settings, bucket bootstrap, asset routing.
    - Port the backend-local worker and Beat health checks.
    - Connect the reusable CI jobs to the parent workflow.

  External integrations need working credentials and URLs:
    OAuth, SMTP, TMDB, AI, and browser-facing S3 downloads.

  Known boundaries:
    - AI outbox delivery is not an exactly-once guarantee.
    - Data exports alone do not establish full GDPR compliance.
    - WAF and Vault remain future implementation work.

  Evaluation goal:
    Demonstrate working flows, explain tradeoffs, and
    distinguish source-code features from deployed behavior.
