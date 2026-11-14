# Intelligent Movies Social Platform API `ft_transcendence_api`

Backend API for the movie recommendation social platform.

Built with:
- Django
- Django REST Framework
- django-allauth + dj-rest-auth
- SimpleJWT
- Django Channels (WebSockets)
- Celery + Redis
- drf-spectacular (OpenAPI)
- PostgreSQL
- Daphne (ASGI)

---

# Overview

This service provides:
- User authentication
- User profiles
- Social features (follow/unfollow, block)
- Movie reviews and ratings
- Recommendation system APIs
- Notifications
- Reddit-style discussion posts (+1/-1 voting, hot ranking)
- Real-time chat (WebSockets) with presence

The application uses TMDB as a movie data provider but stores all platform-specific data internally.

---

# Tech Stack

- Python 3.14
- Django 6
- Django REST Framework
- django-allauth + dj-rest-auth
- SimpleJWT
- Django Channels + Daphne
- Celery + Redis
- PostgreSQL
- ecs-logging (Elastic Common Schema JSON)
- Docker

---

# Requirements

- Python 3.14
- PostgreSQL
- Poetry 2.x
- TMDB API Key

---

# Environment Variables

`.env.example` is the full list and the only thing that needs copying:

```bash
cp .env.example .env
```

The authentication and social-login variables it carries (see
[Authentication](#authentication) and [Social login](#social-login-42-intra-google)):

```env
# Confirmation / password-reset links, redirected to the SPA
EMAIL_CONFIRM_REDIRECT_BASE_URL=http://localhost:3000/email/confirm/
PASSWORD_RESET_CONFIRM_REDIRECT_BASE_URL=http://localhost:3000/password-reset/confirm/

# optional | mandatory
ACCOUNT_EMAIL_VERIFICATION=optional

# 42 Intra
FORTY_TWO_CLIENT_ID=
FORTY_TWO_CLIENT_SECRET=
FORTY_TWO_SCOPE=public
FORTY_TWO_REDIRECT_URI=http://localhost:3000/backend/api/v1/auth/social/42/login/callback/

# Google
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=http://localhost:3000/backend/api/v1/auth/social/google/login/callback/

# Providers whose emails count as already verified
TRUSTED_EMAIL_PROVIDERS=forty_two

# Where a non-social login sends the browser
LOGIN_REDIRECT_URL=http://localhost:3000/
```

Two related settings have defaults but are **not** in `.env.example`, so they are
easy to miss: `SOCIAL_LOGIN_REDIRECT_URL` (the landing page for a *social* login,
default `http://localhost:3000/login/?social=1`) and `CSRF_TRUSTED_ORIGINS`
(default `http://localhost:3000`, needed for the `POST /auth/social/token/` CSRF
header when the front-end is not on that origin).

`ENVIRONMENT` (`dev` / `stag` / `prod`) also labels the logs and sets their
verbosity; see [Logging (Elastic Common Schema)](#logging-elastic-common-schema).

Docker Compose forwards the frontend email-link URLs, social redirect/CSRF
settings, `SESSION_COOKIE_SECURE`, MFA settings, and the passkey relying-party
values through the shared backend environment. Set production values in `.env` and
recreate the services after changing them; restarting a container does not reload
its environment.

`SESSION_COOKIE_SECURE` defaults to `true` and should stay that way outside local
development: it governs the cookie that `POST /auth/session/` redeems, and
lowering it lets that authority travel in clear.

Mail is sent over SMTP (`EMAIL_*`); with `ACCOUNT_EMAIL_VERIFICATION=optional` a
broken mail config only means the confirmation never arrives — login still works.

---

# Development Setup

## Clone repository

```bash
git clone
git checkout backend
cd backend
```

## Create virtual environment and install dependencies

Poetry manages the virtualenv (in `backend/.venv/`) and resolves everything
from `pyproject.toml` / `poetry.lock`:

```bash
poetry install
```

## Activate the environment (optional)

All commands below use `poetry run`, which needs no activation. If you prefer
an activated shell:

```bash
poetry shell
```

---

## Linting and formatting

Ruff is pinned in the Poetry `dev` group and configured in `pyproject.toml` for
Python 3.14 and 88-character lines. It checks Pyflakes (`F`), pycodestyle (`E`),
and import ordering (`I`). Generated migrations retain syntax/error checks but
allow long lines, unused imports, and generated import ordering. Virtualenvs,
collected static files, logs, and SQLite artifacts are excluded.

Run from `backend/`:

```bash
poetry install --with dev

# Checks used by CI
poetry run ruff check .
poetry run ruff format --check .

# Apply safe lint fixes, then format
poetry run ruff check --fix .
poetry run ruff format .
```

GitHub Actions runs both checks as part of the backend CI workflow, described
below, using Python 3.14 and the same pinned Ruff version.

### Optional pre-commit hooks

The repository-root `.pre-commit-config.yaml` runs Ruff's safe lint fixes followed
by formatting for backend Python files. `pre-commit` is included in the Poetry
`dev` group. Install hooks locally from `backend/`:

```bash
poetry run pre-commit install
poetry run pre-commit run --all-files
```

If a hook changes files, review and stage them before committing again. Hook
installation is opt-in; the GitHub Actions checks still enforce the baseline.
When updating Ruff, keep its dependency pin, `required-version`, and hook revision
in sync. CI installs the version from `poetry.lock`.

### Backend CI and security checks

The reusable workflow is `.github/workflows/backend.ci.yml` at the repository
root. GitHub does not discover workflow files placed inside `backend/`. It contains
three backend jobs:

- `backend-lint`: Ruff linting and formatting checks.
- `backend-security`: Bandit source scanning plus auditing all locked dependencies
  with `poetry-audit-plugin` and Safety's advisory database. Findings and
  scanner/database errors fail the job; the audit still runs if Bandit fails.
- `backend-tests`: Django system/migration checks and the full test suite with
  eight parallel workers, using `scripts/test-backend.sh` to provision disposable
  PostgreSQL 16 and Redis 7 containers. Worker coverage is combined into an uploaded
  XML report. Cache and Channels use the existing in-memory test configuration;
  presence and dependency-health tests use the isolated Redis instance.

The parent Cinebox workflow owns the main-branch PR/push triggers, secret scan,
AI/frontend jobs, Compose tests, concurrency, and image publishing. Replace its
existing backend lint/security job definitions with these reusable-workflow calls:

```yaml
jobs:
  backend-lint:
    uses: ./.github/workflows/backend.ci.yml
    with:
      checks: lint

  backend-security:
    uses: ./.github/workflows/backend.ci.yml
    with:
      checks: security

  backend-tests:
    uses: ./.github/workflows/backend.ci.yml
    with:
      checks: tests
```

This preserves the parent `compose-test.needs` names, including running security
on pushes to main before Compose/publishing. Calling it without `checks` runs all three
jobs. This file does not register duplicate PR/push triggers or repeat the parent's
Compose integration tests. Add `backend-tests` to the parent's `compose-test.needs`
if that job should wait for the standalone backend suite. The standalone job sets
`SESSION_COOKIE_SECURE=true` explicitly; keep it enabled for Compose tests too.

Independently of parent calls, **both security scans run daily at 06:00 UTC**;
scheduled runs skip lint and tests. Manual dispatch can select `all`, `lint`,
`security`, or `tests`.
The schedule requires the workflow on the default branch, and GitHub may start it
later than the requested time.

These jobs do not use production secrets or deploy/publish images. Only the test
job starts PostgreSQL and Redis, with test-only credentials managed by the script.
Security reports are uploaded even when scans fail, when those reports exist.
Poetry is pinned to 2.5.1. The security job uses `poetry run poetry audit` so the
audit plugin from the project's locked dev dependencies is available.

### Isolated local backend tests

From `backend/`, use the single test entry point:

```bash
bash scripts/test-backend.sh
bash scripts/test-backend.sh apps.watchlists
bash scripts/test-backend.sh apps.chat.tests.PresenceRedisIntegrationTests
bash scripts/test-backend.sh --parallel 4
```

The Bash script requires Linux, a local Docker daemon, `ss` (iproute2), `setsid`
(util-linux), GNU coreutils, and project dependencies in `.venv` (or a Python
executable selected with `TEST_PYTHON`). These tools are available on Ubuntu CI
runners. It starts disposable PostgreSQL 16 and Redis 7 containers using host
networking, each bound to a random `127.0.0.1` port. This avoids Docker port
publishing and its iptables/DNAT rules.
It waits for both services, then runs `manage.py test` with test-only credentials
and `.env` loading disabled.
The real Redis presence tests run rather than being skipped. Other external
service URLs point to a closed loopback port, not deployment services.

Containers and their volumes are removed on completion, test failure, or
interruption. Existing application containers/databases are never reused or
stopped. Django test labels/options are forwarded and its exit code is preserved;
`--keepdb` does not retain the disposable PostgreSQL container between runs.

To run the same checks and parallel coverage as CI:

```bash
TEST_CHECKS=1 TEST_COVERAGE=1 bash scripts/test-backend.sh --parallel 8
poetry run coverage combine
poetry run coverage report
mkdir -p reports
poetry run coverage xml -o reports/coverage.xml
```

Both switches default to `0` and can be enabled independently. `TEST_CHECKS=1`
runs `check`, `makemigrations --check --dry-run`, and `migrate --noinput` before
tests, using the same isolated services and environment. `TEST_COVERAGE=1` clears
previous coverage data and runs tests through the selected Python executable's
`-m coverage run`. The coverage configuration measures multiprocessing workers
and threads; run `coverage combine` before generating reports, even for a serial
run. CI attempts to combine and report coverage after test success or failure.

Run security checks locally from `backend/`:

```bash
poetry check --lock
poetry run bandit -c pyproject.toml -r apps core manage.py -ll
poetry run poetry audit --json
```

The nested `poetry run poetry audit` uses the plugin installed in the project dev
environment. If Poetry has the plugin installed in its own environment, `poetry
audit --json` also works. The audit scans known advisories against locked versions;
a clean report is not proof that every dependency or application path is secure.

Bandit targets our source code explicitly, not `.venv`. CI blocks medium/high
findings, while low findings remain available for local review without `-ll`.
Trusted local pickle round-trips in the parallel-test regression suite have
line-specific `# nosec B301` justifications; there is no global pickle-rule skip.
Do not patch dependencies inside `.venv`: upgrade through Poetry and re-audit.

The security dependency update uses Django 6.0.9, DRF 3.17.2, and PyJWT 2.13.0.
DRF's patched JSON parser buffers `request.body` to enforce Django's upload-size
limit. The AI proxy regression now checks that JSON already parsed by another
Request wrapper is still forwarded intact, with upstream HTTP calls mocked.
The PostgreSQL chat tests assert bound UUIDs and deterministic ordering rather
than driver-specific SQL rendering. Async consumer tests close their ORM-thread
connections during cleanup so the test database can be dropped normally.
Cache parameter fingerprints now use SHA-256. Old cache keys are not reused and
expire through normal TTLs; no Redis flush is required. The activity migration
`0004_gdpr_event_choices` records the already-existing GDPR event choices so
`makemigrations --check` can run cleanly in CI; it does not remove activity data.

---

## Apply migrations

```bash
poetry run python manage.py migrate
```

---

## Demo data

Compose seeds a `launch-demo` batch after migrations and bucket bootstrap, before
the API and worker start. The default dataset includes 24 labeled demo profiles,
16 real movie/TV titles, 72 watchlists (48 public), discussions and replies,
post votes, ratings, reactions, follows, notifications, activity history, and
private conversations between demo accounts. Timestamps are spread over recent
weeks rather than making everything appear to have happened at startup.

```env
SEED_DEMO_DATA=true
SEED_DEMO_LABEL=launch-demo
SEED_DEMO_USERS=24
DEMO_USER_PASSWORD=
```

Set `SEED_DEMO_DATA=false` to disable automatic seeding. Each label is seeded
once: restarts do not duplicate or overwrite it. Changing the count or password
does not modify an existing batch; use a new label for a new dataset.

For local development or a manual seed, after migrations:

```bash
poetry run python manage.py seed_demo --label launch-demo --users 24
# Running stack:
docker compose exec api python manage.py seed_demo --label launch-demo --users 24
```

Every created row has an ownership entry under **Demo data > Seed batches / Seed
records** in Django admin. Users also have `demo_<label>_*` usernames, reserved
`@demo.invalid` emails, `(demo)` display names, and a label in their bio. Seeded
watchlist descriptions and activity contexts carry the label too. Existing
media matching a TMDB ID/type is reused without being overwritten or claimed.

Demo accounts have no usable password unless `DEMO_USER_PASSWORD` is set before
their batch is first created (or `seed_demo --password` is supplied). They never
receive staff or superuser privileges. Their email addresses are marked verified
without sending mail. Seeding needs no live TMDB, AI, SMTP, Redis, or S3 service;
cache invalidation is best-effort, and browser images still load from TMDB and
DiceBear. Fixture inserts bypass signals
and explicitly populate counters, notification targets, and discussion paths,
so synthetic activity does not enter the AI outbox.

### Remove a batch

```bash
docker compose exec api python manage.py cleanup_seed --label launch-demo --dry-run
docker compose exec api python manage.py cleanup_seed --label launch-demo
# Also remove catalog titles created by this batch, only when no remaining rows use them:
docker compose exec api python manage.py cleanup_seed --label launch-demo --prune-media
```

Use `poetry run python manage.py` instead of `docker compose exec api python
manage.py` for local commands. Dry-run counts describe the ownership ledger;
normal Django cascades may also remove later interactions attached to demo data
(for example a real user's vote/reply on a demo post). Real accounts and their
independent content are preserved. Follow edges are removed before users to keep
remaining users' counters correct. Catalog titles are kept by default; reused
titles are never deleted, and `--prune-media` preserves seed-created titles now
referenced by real content or another batch.

Cleanup retains a batch tombstone and the ownership of any retained catalog
titles. Automatic startup seeding will **not recreate a cleaned label**. Choose a
new `SEED_DEMO_LABEL` when intentionally starting another demo batch. Disable
automatic seeding before reversing the `demo_data` migration; rollback removes
the ledger tables, so run cleanup first if the fixture data should also go.

---

## Create superuser

```bash
poetry run python manage.py createsuperuser
```

---

# Running the API

## Using Django development server

```bash
poetry run python manage.py runserver
```

Default:

* [http://127.0.0.1:8000](http://127.0.0.1:8000)

---

## Using Daphne (ASGI)

```bash
poetry run daphne -b 127.0.0.1 -p 8000 core.asgi:application
```

`manage.py runserver` also serves the WebSockets: it uses `ASGI_APPLICATION`
through daphne when that package is installed. Daphne is what production runs on.

---

# Production

Run using Daphne (the container's entrypoint):

```bash
poetry run daphne -b 0.0.0.0 -p 8000 core.asgi:application
```

---

# Docker / Docker Compose

The full stack is defined in `docker-compose.yml` (run from `backend/`):

| Service | Image | Role |
|---|---|---|
| `nginx` | built from `docker/nginx/` | TLS-terminating reverse proxy, ports `80`/`443` — the only entrypoint |
| `api` | `api` (built from `docker/Dockerfile`) | Django API behind nginx, served by Daphne (ASGI) |
| `worker` / `beat` | `api` | Celery delivery worker + 10 s outbox drain tick |
| `migrate` | `api` | One-shot `migrate` + `bootstrap_bucket_policy`; `api`/`worker` start only after it exits 0 |
| `db` | `postgres:16-alpine` | PostgreSQL (used when `DB_HOST` is set) |
| `seaweedfs` | built from `docker/seaweedfs/` | S3-compatible object storage: avatars, collected static files, GDPR exports |
| `redis-celery` | `redis:7-alpine` | Celery broker (`noeviction` + AOF) |
| `redis-channels` | `redis:7-alpine` | Django Channels layer — chat fan-out, group membership (`noeviction`) |
| `redis-cache` | `redis:7-alpine` | Django cache (`allkeys-lru`, ephemeral) |

## Run the stack

```bash
cd backend
export SECRET_KEY=... TMDB_API_KEY=... AI_SERVICE_SECRET=...
export DB_NAME=... DB_USER=... DB_PASSWORD=...
docker compose up -d --build
docker compose ps
curl -k https://127.0.0.1/api/v1/health/ready/
```

Required env (compose fails fast if unset): `SECRET_KEY`, `TMDB_API_KEY`,
`AI_SERVICE_SECRET`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`. Defaults that usually
need overriding per environment: `AI_SERVICE_URL`, `CELERY_BROKER_URL`,
`REDIS_CHANNEL_URL`, `REDIS_CACHE_URL`, `ALLOWED_HOSTS`.

On first boot nginx generates a self-signed cert; mount real certs at
`/etc/nginx/certs/tls.crt` + `tls.key` (see `nginx/entrypoint.sh`).

`api` runs `collectstatic` on start, which writes through the S3 storage backend,
so it waits on `seaweedfs` being healthy. Object storage is therefore a **hard
dependency of api start-up** — if the gateway is unreachable, the container
cannot boot.

## Service health checks

The Python image is shared by the API, Celery worker, Beat and migration job.
Health checks are defined per service in Compose rather than inherited from the
image: only the API listens on port 8000. Previously worker/Beat inherited its
HTTP readiness probe, giving `ConnectionRefusedError` and `unhealthy` despite
successfully scheduling and executing tasks.

| Service | Probe |
|---|---|
| `api` | HTTP `/api/v1/health/ready/` inside the API container |
| `worker` | Celery control ping addressed to `celery@<this container's hostname>` |
| `beat` | Live PID, scheduler heartbeat no older than 90 seconds, and Redis broker ping |
| `migrate` | Exit code of the one-shot job; no HTTP health check |

API readiness requires PostgreSQL, all three backend Redis instances and the AI
service at `AI_SERVICE_URL`. Compose's HTTP request timeout is 20 seconds, with
a 25-second container probe timeout, to allow the individual probes to finish.
The AI service must be reachable for the API to become healthy and nginx to start.

Beat uses `core.beat.HeartbeatScheduler`, extending Celery's persistent
scheduler. It updates `/app/run/celery/celerybeat-heartbeat` after each completed tick;
`--max-interval=30` bounds the sleep between ticks even when no task is due.
`python -m core.beat` checks this heartbeat, `/app/run/celery/celerybeat.pid`, and broker
connectivity. This catches a stalled scheduler that a PID-only check would miss.
Worker/Beat have a 60-second startup grace period and three retry attempts.

The PID, heartbeat, and persistent schedule live together in a private directory
owned by the runtime user (mode `0700`), not shared `/tmp`. The scheduler and
probe reject a group/world-accessible, foreign-owned, or symlinked directory.
Locally, the default is `backend/run/celery/`; `CELERY_BEAT_RUNTIME_DIR` can
override it. Set matching `--pidfile` and `--schedule` paths when overriding the
directory. Rebuild the image before recreating Beat to provision its private
runtime directory.

To run the probes manually:

```bash
docker compose exec worker sh -c 'celery -A core inspect ping --timeout=5 --destination="celery@$HOSTNAME"'
docker compose exec beat python -m core.beat
docker compose ps api worker beat
```

## Object storage (SeaweedFS)

Avatars, collected static files and GDPR exports all live in SeaweedFS. Three
storage aliases in `STORAGES` (`core/settings.py`), distinguished by bucket
prefix, so a private prefix cannot be reached by accident:

| Alias | Prefix | Access |
|---|---|---|
| `default` | `avatars/` | public read — avatars appear in the public profile serializer |
| `staticfiles` | `static/` | public read — collected assets |
| `gdpr_exports` | `gdpr-private-data/` | **private**; presigned URLs and the authenticated download only |

`s3.json` is **baked into the seaweedfs image** rather than mounted. SeaweedFS
opens the gateway with `defaultEffect: Allow` when it cannot read a config file,
so a missing mount would leave every avatar and personal export world-readable.

Public read is granted by `manage.py bootstrap_bucket_policy` (run by the
`migrate` service), **not** by the `policies` array in `s3.json` — that array is
inert for anonymous reads; only a real bucket policy opened them in testing.

### Never proxy the filer

SeaweedFS exposes two HTTP surfaces: the **S3 gateway** (8333) and the **filer**
(8888). Only the gateway evaluates the bucket policy. The filer was measured
serving every object to an anonymous caller with HTTP 200 — including a private
GDPR export — because it ignores per-object ACLs. The filer port is therefore not
published in `docker-compose.yml`, and the nginx locations proxy to 8333.

The bucket name is duplicated between `docker/nginx/nginx.conf` and
`AWS_STORAGE_BUCKET_NAME`, because nginx cannot read Django settings. Changing
one without the other 404s the affected files.

### Local hosts

`SEAWEEDFS_ASSET_HOST` defaults to `localhost`, so `{% static %}` and
`storage.url()` render same-origin and no CORS rule is needed (web fonts require
one cross-origin). `s3.cinebox.dev` has no ingress or certificate yet, so nothing
resolves it; switch to it once both exist. `SEAWEEDFS_PUBLIC_URL` /
`SEAWEEDFS_ASSET_HOST` must be a **bare host** — django-storages builds
`<protocol>//<domain>/<key>` and a value containing `https://` yields
`https://https://…`.

## Container user

The shared backend image runs as `app` (UID/GID `10001:10001`), including the
API, Celery worker, beat, and migration command. `/app`, `/app/logs`, and
`/app/staticfiles` are writable by this user so beat can create its schedule
and PID files and the API can run `collectstatic`.

When upgrading a stack that previously ran as root, repair the existing
`staticfiles` volume's ownership once before recreating the services:

```bash
docker compose build api
docker compose run --rm --no-deps --user 0:0 api chown -R 10001:10001 /app/staticfiles
docker compose up -d api worker beat
docker compose exec worker id
```

The final command should report `uid=10001(app) gid=10001(app)`. The temporary
root container only repairs volume permissions; normal services use the image's
non-root default. Fresh static-file volumes inherit ownership from the image.

## Useful commands

```bash
docker compose logs -f api          # follow API logs
docker compose logs worker          # delivery worker logs
docker compose exec api python manage.py createsuperuser
docker compose exec api python manage.py shell
docker compose down                 # stop, keep data
docker compose down -v              # stop and wipe volumes (fresh DB)
```
---

# Authentication

All routes are namespaced under `/api/v1/auth/` and served by the libraries:

| Concern | Provided by |
| --- | --- |
| Login, logout, password change/reset, registration | `dj-rest-auth` |
| TOTP + recovery codes | `dj-rest-auth.mfa` |
| Passkeys (WebAuthn) | `dj-rest-auth.passkeys` |
| Email confirmation, password-reset mails, OAuth2 flow | `django-allauth` |

```txt
POST   /api/v1/auth/register/                    Create an account (sends a confirmation email)
POST   /api/v1/auth/register/verify-email/       Confirm an address with the emailed key
POST   /api/v1/auth/register/resend-email/       Send the confirmation email again
POST   /api/v1/auth/token/                       Sign in; sets the JWT cookies
POST   /api/v1/auth/session/                     Redeem an allauth session for the JWT cookies
POST   /api/v1/auth/token/refresh/               New access cookie (no body token)
POST   /api/v1/auth/logout/                      Clear the JWT cookies
POST   /api/v1/auth/password/change/             Change a password (requires the current one)
POST   /api/v1/auth/password/reset/              Email a reset link
POST   /api/v1/auth/password/reset/confirm/      Set a new password
```

`ACCOUNT_LOGIN_METHODS` is `{username, email}`, so `POST /api/v1/auth/token/`
takes either as `username`; the user model is `users.User` (UUID primary key).
`ACCOUNT_EMAIL_VERIFICATION=mandatory` is enforced by `LoginSerializer` itself,
so an unverified address cannot obtain tokens — the setting needs no extra code
here.

## Authentication is cookie-based

`REST_AUTH["JWT_AUTH_HTTPONLY"] = True`, so a successful login **sets cookies**
and the response body carries no token material at all:

```txt
Set-Cookie: access-token=…; HttpOnly; Secure; SameSite=Lax; Path=/
Set-Cookie: refresh-token=…; HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth/
200 {"data": {"user": {…}}}
```

Consequences for a client:

- Send requests with `credentials: "include"`. A wildcard `Access-Control-Allow-Origin`
  is rejected by browsers on credentialed requests, so `CORS_ALLOWED_ORIGINS` lists
  the SPA origin explicitly and `CORS_ALLOW_CREDENTIALS` is on.
- `cinebox.dev` and `api.cinebox.dev` are same-site, so `SameSite=Lax` cookies are
  sent cross-origin without a shared `Domain=` attribute.
- State-changing requests must send `X-CSRFToken`, matched against the `csrftoken`
  cookie. `JWT_AUTH_COOKIE_USE_CSRF` turns that check on for cookie-authenticated
  requests. Django also has to see `csrf.get_token()` called once, e.g. from a GET
  endpoint, so the cookie exists.
- This includes **login, registration, MFA verification, passkey login, and
  refresh**, even before authentication or after the access cookie expires.
  Bootstrap with `GET /api/v1/health/live/`, then send the CSRF header with the
  POST. Credential-entry views ignore expired/revoked access cookies so users
  can sign in again. A bearer header does not exempt cookie-issuing endpoints
  from CSRF.
- `JWTCookieAuthentication` is first in `DEFAULT_AUTHENTICATION_CLASSES` but
  prefers an `Authorization: Bearer` header when one is present, so the chat
    WebSocket handshake (which authenticates via the HttpOnly cookie) is
  unaffected.

### Refreshing

The access cookie lives 5 minutes, so the SPA must renew it:

```txt
POST /api/v1/auth/token/refresh/    no body; reads the refresh-token cookie
  X-CSRFToken: <csrftoken cookie value>
  → 200 Set-Cookie: access-token=…   (and refresh-token, if rotated)
        {}                            no token in the body
```

`ROTATE_REFRESH_TOKENS` is off, so the refresh token is reused rather than
rotated. A session is therefore bounded by one `REFRESH_TOKEN_LIFETIME` (24 h)
from login: after that the refresh cookie is dead and the user must sign in again.
On a `401` from any request, call this once and retry; on a second `401`, send
them to the login screen.

The library's refresh view returns `access` in the body, which would hand the
token back to JavaScript on every rotation;
`CookiesOnlyTokenRefreshView` (`apps/authentication/views/refresh.py`) strips it
so the response matches the login contract. Another documented workaround.

JWTs are bound to the current password hash (`CHECK_REVOKE_TOKEN`), including
the refresh serializer. Changing or resetting a password invalidates previously
issued access/refresh tokens. **Deploying this hardening signs out existing JWT
sessions**, because older tokens lack the binding claim; users must sign in again.
The profile endpoint treats email as read-only, as its API contract specifies;
changing email requires a separately designed reauthentication/verification flow.

See [the security assessment](docs/security/assessment.md) for evidence,
regression tests, limitations, and the remaining assessment backlog.
The [live API assessment](docs/security/live-assessment.md) adds a disposable
PostgreSQL/Redis/Daphne lab, actual HTTP/WebSocket probes and privacy fixes.

### The `csrftoken` cookie

Cookie-authenticated writes need the double-submit token: the value of the
`csrftoken` cookie echoed back in an `X-CSRFToken` header.

```txt
GET /api/v1/auth/mfa/status/            → 401, but sets csrftoken
POST /api/v1/auth/mfa/totp/activate/    Cookie + X-CSRFToken  → 200
POST /api/v1/auth/mfa/totp/activate/    Cookie, no header      → 403 "CSRF Failed"
```

A JSON API has no template to render the token into, and Django only emits that
cookie when `get_token()` is called, so `CSRFTokenMiddleware` calls it on API
responses. It is registered after `CsrfViewMiddleware` so Django still writes
the cookie out on the way back. Nothing is weakened — the token is still
unguessable and still enforced — but without that middleware every
state-changing request fails with "CSRF cookie not set".

Read it from `document.cookie`; the token is not `HttpOnly`, because the client
has to send it.


## Email links

`HEADLESS_FRONTEND_URLS` in `core/settings.py` sends allauth's email links directly
to the SPA rather than backend views. It needs `"allauth.headless"` in
`INSTALLED_APPS`; its API routes are not mounted, so it does not duplicate
dj-rest-auth. **dj-rest-auth overrides the password-reset form and normally
bypasses that mapping.** `FrontendPasswordResetSerializer` supplies a URL-generator
hook that also reads `HEADLESS_FRONTEND_URLS`, using `password_reset_confirm` with
separate `{uid}` and `{token}` placeholders.

| Link in the email | Lands on | Then POST |
| --- | --- | --- |
| Confirmation | `$EMAIL_CONFIRM_REDIRECT_BASE_URL/{key}` | `register/verify-email/` with `{key}` |
| Password reset | `$PASSWORD_RESET_CONFIRM_REDIRECT_BASE_URL/{uid}/{token}` | `password/reset/confirm/` with `{uid, token, new_password1, new_password2}` |
| "Email already exists" | `$PASSWORD_RESET_REDIRECT_BASE_URL` | — |
| Unknown account | `$SIGNUP_REDIRECT_BASE_URL` | — |

The REST reset email uses `/password-reset/confirm/{uid}/{token}`, matching the
existing frontend page. The uid is the user's UUID hex (32 characters), not a
base64-encoded ID; submit it unchanged with the token. Native allauth flows use
the separate `account_reset_password_from_key` mapping and a combined
`"<uid>-<token>"` key. That combined-key format is not the one emitted by
`POST /api/v1/auth/password/reset/`.

The redirect views in `apps/authentication/views/email.py` remain as a fallback: allauth
reverses its own URLs for any name missing from the dict, and a blank base URL is
dropped from the dict rather than emitting an empty URL that would resolve back to
the backend. All four bases are settings — see `backend/.env.example`.

### `FrontendPasswordResetSerializer` is a workaround, not a pattern

`dj-rest-auth` owns the password-reset flow but assumes the confirmation page
shares the API host: its default `url_generator` reverses the
`password_reset_confirm` route and returns an API URL. It offers **no setting**
for this — `PasswordResetSerializer.get_email_options()` is the only extension
point, and the library never calls allauth's `get_frontend_url`. So the override
supplies one that reads `HEADLESS_FRONTEND_URLS["password_reset_confirm"]`, and
falls back to the library default when that mapping is unset.

Remove it and the emailed link silently points at the API, so the SPA reset page
becomes unreachable. `test_email_links.py::ResetUrlGeneratorWorkaroundTests`
fails if it does. It is retired by either of:

- **dj-rest-auth gaining native headless support**, routing its reset link through
  allauth's `account_reset_password_from_key` like every other allauth email.
  Worth checking on each upgrade — this is the upstream fix.
- **Dropping dj-rest-auth's reset serializer** in favour of allauth's headless
  reset flow, which removes the workaround rather than reimplementing it. This
  changes the endpoint the frontend calls, so it is a coordinated change.

Full rationale, with the call chain through the library, is in the module
docstring at `apps/authentication/serializers/email.py`.

### `CookiesOnlyTokenRefreshView` is a workaround too

`POST /auth/token/refresh/` reads the refresh cookie and sets fresh cookies, but
dj-rest-auth leaves `access` in the JSON body. That would undo
`JWT_AUTH_HTTPONLY`, since every rotation would hand the token back to
JavaScript. The override delegates cookie creation to the library, then removes
JWTs and their expiration fields from the response body, leaving an empty object
inside the standard response envelope. Login returns the user instead. Retired
when the library redacts its own refresh response.

`PasswordBoundCookieTokenRefreshSerializer` also checks the token against the
current user and password hash before rotation. The library's refresh serializer
does not perform SimpleJWT's password-hash revocation check on its own. This
preserves password-change/reset revocation for both access and refresh tokens.

`CookieIssuingCSRFMixin` requires CSRF on login, registration, MFA verification,
passkey login, and refresh without authenticating an ambient access cookie.
The submitted credentials or challenge authenticate these requests, so an expired
or revoked access cookie must not prevent signing in again or refreshing safely.

`ACCOUNT_EMAIL_VERIFICATION` is `optional`: the confirmation email goes out but login
is never blocked. Set it to `mandatory` to require a confirmed address.
`ACCOUNT_UNIQUE_EMAIL` is on and `TranscendenceAccountAdapter.clean_email` lowercases,
so addresses are effectively case-insensitive and unique.

> **Front-end:** this API is called through the Next.js proxy at `/backend/api/v1/...`.
> The front-end changes required for this flow (proxy redirect/`Set-Cookie` handling,
> `lib/auth-api.ts`, the new email/reset pages) are in the patch
> [FRONTEND_AUTH_E2E.patch](./FRONTEND_AUTH_E2E.patch).

## Two-factor (TOTP)

**Opt-in.** Nobody is required to enrol, and `/auth/token/` is unchanged for
anyone who has not. Routes come from `dj_rest_auth.mfa`.

| Method | Endpoint | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `mfa/status/` | cookie | `mfa_enabled`, `created_at`, `last_used_at` |
| `GET` | `mfa/totp/activate/` | cookie | `{secret, totp_url, qr_code_data_uri, activation_token}` |
| `POST` | `mfa/totp/activate/` | cookie | `{activation_token, code}` → activates, returns recovery codes |
| `POST` | `mfa/totp/deactivate/` | cookie | `{code}` → removes the device |
| `POST` | `mfa/recovery-codes/` | cookie | `{codes}` — the unused set |
| `POST` | `mfa/recovery-codes/regenerate/` | cookie | New codes; the previous set stops working |
| `POST` | `mfa/verify/` | none | `{ephemeral_token, code}` → sets the JWT cookies |

The login flow becomes two steps once a device exists:

```txt
POST /auth/token/  {username, password}
  → 200 {"data": {"mfa_required": true, "ephemeral_token": "…"}}   no cookies set
POST /auth/mfa/verify/  {ephemeral_token, "123456"}
  → 200 Set-Cookie: access-token=…; refresh-token=…; {"data": {"user": {…}}}
```

The `ephemeral_token` stands in for the password step and expires after
`MFA_EPHEMERAL_TOKEN_TIMEOUT` (default 300 s). A recovery code works once; a TOTP
code is accepted for the current period and the one either side, to absorb clock
skew. Deactivation and regeneration both require a valid code, so a session alone
cannot remove a device.

**One project override.** `apps/authentication/views/mfa.py` replaces the
library's activation view, because that view signs its activation payload with
`django.core.signing.dumps`, which JSON-encodes it — and a `UUID` primary key is
not JSON-serializable, so the stock view returns `500` for this user model. The
override stores the pk as a string and compares it back the same way, reusing the
library's secret generation, `otpauth://` URI, QR rendering and code validation.

The signing helper lives in `services/mfa.py`, confirmation validation in
`serializers/mfa.py`, and the view delegates activation and recovery-code creation
to dj-rest-auth. Signing salt, expiry, user ownership checks, and audit events are
unchanged.


## Passkeys (WebAuthn)

Passwordless sign-in with Touch ID, Windows Hello, Android biometrics, or a
hardware key. Routes come from `dj_rest_auth.passkeys` and are mounted under
`/api/v1/auth/passkeys/`.

| Method | Endpoint | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `passkeys/register/begin/` `{name}` | cookie | Create-options for a new credential |
| `POST` | `passkeys/register/complete/` `{credential, name}` | cookie | Store the verified credential |
| `POST` | `passkeys/login/begin/` `{username\|email}` | none | Assertion options plus a `session_id` |
| `POST` | `passkeys/login/complete/` `{credential, session_id}` | none | Verify, then set the JWT cookies |
| `GET` | `passkeys/` | cookie | List the caller's credentials |
| `GET`\|`PATCH`\|`DELETE` | `passkeys/{id}/` | cookie | Retrieve, rename, or delete one |

`register/complete/` returns the initial recovery codes.

### Relying-party configuration

`PASSKEY_RP_ID` must be **equal to, or a registrable domain suffix of, the origin
that runs the ceremony**. The SPA is served from `cinebox.dev`, so that is the
value; `api.cinebox.dev` is a *parent* of that origin and would be rejected by the
browser with `NotAllowedError`. The RP ID is independent of where the HTTP
requests go, so the API may still live on a subdomain.

Two consequences worth knowing:

- **The value cannot be changed later.** Every enrolled credential is scoped to
  the RP ID it was registered with, so switching hosts silently breaks all
  existing passkeys.
- **Local development needs `https` and `PASSKEY_RP_ID=localhost`.** WebAuthn
  requires a secure context, and `localhost` is its own relying party.

`PASSKEY_RP_ORIGINS` lists the origins permitted to complete a ceremony and must
match the SPA exactly.


---

## Breaking changes

The previous hand-written auth views were removed in favour of the library
endpoints:

| Before | Now |
| --- | --- |
| `POST /auth/register/` `{username, email, password}` → `{"messsage": "User created successfully"}` | `POST /auth/register/` `{username, email, password1, password2}` → `201 {access, refresh, user}` |
| `POST /auth/token/` → `{access, refresh}` | `POST /auth/token/` → **HTTP-only cookies**, with `{"user": …}` as the only body content |
| `POST /auth/forgot-password/` | `POST /auth/password/reset/` |
| `POST /auth/reset-password/` `{reset_token, password, confirm_password}` | `POST /auth/password/reset/confirm/` `{uid, token, new_password1, new_password2}` |
| `POST /auth/token/` always returns `{access, refresh}` | **Returns `{mfa_required: true, ephemeral_token}` with no cookies — but only for a user who has enrolled 2FA.** Everyone else is unchanged. See [Two-factor](#two-factor-totp). |
| — | `magic-link/request/`, `magic-link/verify/` removed; use **passkeys** for passwordless sign-in |
| `POST /auth/social/token/`, `GET /auth/social/csrf/` | removed; `POST /auth/session/` exchanges allauth's session for the JWT cookies |
| — | `password/change/` added; requires the current password |
| — | `POST /auth/session/` added; **required** to finish a social login — see [Social login](#social-login-42-intra-google) |

Register is the biggest one: it now **returns a usable token pair**, so a client that
registered and then immediately called `/auth/token/` can drop that second round trip.
`user` is `{pk, username, email, first_name, last_name}` — not the full profile; fetch
that from `/api/v1/users/...`.

With `ACCOUNT_EMAIL_VERIFICATION=optional` the response is the token pair; set it to
`mandatory` and it becomes `201 {"detail": "Verification e-mail sent."}` with no tokens,
because the account cannot be logged into yet.

Every one of these sits inside the standard envelope (see
[Response Envelope](#response-envelope)), so the payloads above are the `data`
field, not the whole body.

Note the old `forgot-password/` response **included the reset token in the HTTP
body**; the library endpoint only ever emails it. Password validators from allauth
now apply at registration, so weak or common passwords are rejected (`400` with a
per-field `errors` object, e.g. `{"password1": ["This password is too short. ..."]}`).

Registration touches the cache through allauth's rate limiter, so a `500` on
`register/` in a bare local checkout means Redis (`REDIS_CACHE_URL`) is unreachable,
not that registration is broken.

---

# Social login (42 Intra, Google)

OAuth2 is a **four-step** flow, and the fourth step is easy to miss:

```txt
1. GET  /social/<provider>/login/          redirect the browser to the IdP
2. (the IdP)  GET /social/<provider>/login/callback/   allauth exchanges the code
                                                    and starts a Django session
3. redirect to the SPA with that session cookie, no JWT
4. POST /auth/session/                     redeem the session for the JWT cookies
```

Skipping step 4 leaves the user authenticated at the provider but unauthenticated
here — see [Flow](#flow) below and `POST /auth/session/`.

`django-allauth` drives the redirect; the resulting tokens are the same SimpleJWT
pair as password login, delivered as the same HTTP-only cookies. Provider:
**42 Intra** (allauth ships no 42 provider, and 42 publishes no OIDC discovery
document, so it is a small hand-written one in `apps/authentication/providers.py`).

Register these exact URLs in each provider's console (the values shipped in
`.env.example`, i.e. the front-end proxy paths):

```txt
42 Intra (intranet → Settings → Applications)
    http://localhost:3000/backend/api/v1/auth/social/42/login/callback/
Google (Cloud console → Credentials → your Web application client)
    http://localhost:3000/backend/api/v1/auth/social/google/login/callback/
```

`FORTY_TWO_REDIRECT_URI` / `GOOGLE_REDIRECT_URI` override what allauth would
otherwise build from the incoming request host, which is what makes the proxy
work — the API never sees the browser's host. Point them at the direct API URLs
(`https://localhost/api/v1/auth/social/<provider>/login/callback/`) instead if the
front-end calls the API without the proxy.

With no override set, the callback URL is derived from the host you browse to, so
always use `localhost` and never `127.0.0.1` — a mismatch is rejected by 42.

A login view whose provider has no `client_id`/`secret` answers `503
provider_not_configured` and names the env vars to set, rather than redirecting
to a broken IdP. A callback that fails answers `502` (IdP unreachable) or `400
social_login_failed` / `social_login_rejected`.

## Flow

```txt
GET  /api/v1/auth/social/42/login/          302 to 42 (scope=public)
GET  /api/v1/auth/social/42/login/callback/ 42's target: exchanges the code, starts a session,
                                             redirects to SOCIAL_LOGIN_REDIRECT_URL
GET  /api/v1/auth/social/google/login/      302 to Google (scope=profile email)
GET  /api/v1/auth/social/google/login/callback/  Google's target: same exchange
POST /api/v1/auth/session/             allauth session -> the JWT cookies
```

The old `social/token/` and `social/csrf/` endpoints are gone; `POST
/api/v1/auth/session/` replaces the former.

`SOCIALACCOUNT_LOGIN_ON_GET` is on, so the login routes are plain `GET`s with no CSRF
pre-flight. Steps for the client:

1. Send the user to `GET /api/v1/auth/social/42/login/`.
2. They authorise at 42 and land back on `SOCIAL_LOGIN_REDIRECT_URL`
   (default `http://localhost:3000/login/?social=1`) carrying an **allauth Django
   session cookie** and **no JWT**. **No tokens are in the URL** — that would put
   them in nginx access logs, proxy logs and browser history.
3. **Finish the login:** `POST /api/v1/auth/session/` with `credentials: "include"`
   and the `csrftoken` cookie
   ([above](#the-csrftoken-cookie)) echoed back in `X-CSRFToken`.

Step 3 is not optional. Until it runs, the user has a session the API refuses to
act on, so every other request is unauthenticated — the callback succeeded and the
login still fails.

The response body is identical to a password login (`{"user": …}`, no token
material), so the client needs no separate code path for social authentication:

```txt
POST /api/v1/auth/session/          Cookie: sessionid + csrftoken, X-CSRFToken
  → 200 Set-Cookie: access-token=…; refresh-token=…
        {"data": {"user": {…}}}
```

It is safe to call more than once: a repeat exchange mints a fresh pair for the
same user.

### OAuth2 and the session cookie

dj-rest-auth has no session→JWT exchange of its own. `LoginSerializer` takes only
`username`/`password`, and `SESSION_LOGIN` merely controls whether login *creates*
a session, never whether one can be *redeemed* — so with no bridge, a completed
provider login produced a session the API would not act on:

```txt
POST /auth/token/   authenticated session, no password   → 400
GET  /users/me/     session only                        → 401
```

`POST /auth/session/` (`apps/authentication/views/session.py`) is that bridge. It is
a separate endpoint rather than a branch in `POST /auth/token/` on purpose: a login
route that mints cookies when a password is supplied and does something else when
one is absent is easy to reason about wrongly.

The session cookie is ambient authority, so it is treated accordingly:

- `SessionAuthentication` authenticates from it **and enforces CSRF**, so a
  cross-site POST cannot spend someone's session. `POST` only, so a link or an
  image cannot trigger it.
- `SESSION_COOKIE_PATH` defaults to `/` so Django admin can use the same session.
  API endpoints still authenticate with JWT cookies except for this explicit
  session exchange; CSRF, not a narrower cookie path, protects the exchange.
- `SESSION_COOKIE_SECURE` defaults to `true`; lower it only for local HTTP.
- `REST_AUTH["USE_SESSION"]`/`["SESSION_LOGIN"]` stay `False` — they govern
  dj-rest-auth's own login, and are not part of this path.

A provider assertion is treated as a completed second factor: TOTP protects the
*password*, so it still applies to `POST /auth/token/`, but a valid Google or 42
login does not re-challenge it. That is a deliberate policy choice — change it if
you want MFA to apply to every login method.

| Method | Endpoint | Auth | Outcome |
| --- | --- | --- | --- |
| `POST` | `session/` | session cookie + `X-CSRFToken` | `200` sets the JWT cookies |
| `POST` | `session/` | session cookie, no CSRF header | `403` — CSRF failed |
| `POST` | `session/` | no session | `403` — not authenticated |
| `GET` | `session/` | — | `405` — `POST` only, so a link cannot trigger it |

`apps/authentication/tests/test_social_login.py::SessionExchangeTests` covers each
row, and asserts the settings that make the endpoint safe
(`SESSION_COOKIE_PATH`, `SESSION_COOKIE_SECURE`).

### Authentication code layout

- `views/`: thin HTTP handlers and library subclasses; no custom dispatch.
- `serializers/`: credential validation and response contracts.
- `services/`: small integration helpers for email links and UUID-safe MFA tokens.
- `providers.py` and `adapters/account.py`: provider profiles and account policy.
- `apps.py`: explicit registration of the 42 provider before loading the registry.
- `docs.py`: named schema decorators applied by views, without importing or
  modifying views as a side effect of URL loading.

Google and 42 use named function views with shared login/callback helpers.
Provider credentials are checked at request time, while allauth retains ownership
of OAuth state, token exchange, sessions, and account linking. Tests generate a
scoped authentication schema so unrelated diagnostics cannot mask missing auth
contracts.

## Linking to an existing account

`SOCIALACCOUNT_EMAIL_AUTHENTICATION = True`: a social login whose address the
provider *verified* is connected to the matching local account rather than
creating a second one, so a Google sign-in reaches the same user as a password
sign-in. An **unverified** address never connects.

42 is the exception: it sends no `email_verified` claim at all, so it is listed in
`TRUSTED_EMAIL_PROVIDERS=forty_two`, which marks its addresses verified
outright. The trade-off: whoever controls that address at 42 can sign in to the
matching account here. It is a single env var if you ever want it off — the
alternative is that every 42 user gets a separate account from their password
one.

Known asymmetry: Google's own claim is trusted, but allauth's
`GoogleProvider.extract_email_addresses` coerces it with `bool(...)`, so a
provider that ever returned the string `"false"` would read as verified. That is
allauth's code, not ours.

## Scope

`FORTY_TWO_SCOPE` defaults to `public`, the grant every 42 app is created with.
42 rejects an authorization request for a scope its app has not registered
("The requested scope is invalid, unknown, or malformed"). If `/v2/me` answers
403, enable the `user` scope in 42's app settings and set `FORTY_TWO_SCOPE=user`.

## Routes allauth reverses by name

These exist because allauth reverses them while sending mail or finishing a
login; a missing name is a 500 rather than an explanation.

```txt
GET /api/v1/auth/social/signup/                                  400: no usable email
GET /api/v1/auth/social/account/email-verification-sent/         200: confirmation sent
GET /api/v1/auth/account-confirm-email/<key>/                    302 -> frontend
GET /api/v1/auth/account/password/reset/                         200: how to request a reset
GET /api/v1/auth/account/password/reset/key/<uid>-<key>/         200: how to set the password
GET /api/v1/auth/password/reset/confirm/<uidb64>/<token>/       302 -> frontend
```

---

# Social (Follow / Block)

```txt
POST   /api/v1/social/toggle-follow/<user_id>/       Toggle follow/unfollow a user
GET    /api/v1/social/followers/<username>/          List a user's followers (paginated)
GET    /api/v1/social/followings/<username>/         List a user's followings (paginated)
GET    /api/v1/social/followers/<username>/count/    A user's follower count
GET    /api/v1/social/following/<username>/count/    A user's following count
POST   /api/v1/social/blocks/                        Block a user
DELETE /api/v1/social/blocks/<user_id>/              Unblock a user
GET    /api/v1/social/blocks/list/                   Users I have blocked
GET    /api/v1/social/blocks/blockers/               Users who have blocked me
GET    /api/v1/social/blocks/<user_id>/status/       Whether I have blocked this user
```

`<user_id>` is a UUID (`users.User` uses one for its primary key). Pagination is
DRF `LimitOffsetPagination`, `PAGE_SIZE=20`; the renderer hoists `count`/`next`/
`previous` out of the body and into `meta.pagination`, with the rows in `data`.

# Users

```txt
GET    /api/v1/users/me/              The authenticated user's own profile
PATCH  /api/v1/users/me/              Update it
POST   /api/v1/users/me/avatar/       Upload an avatar (multipart, field `file`)
DELETE /api/v1/users/me/avatar/       Remove the stored avatar
GET    /api/v1/users/<username>/      A user's public profile
```

### Avatars

`avatar` is **read-only** on both serializers. It used to be writable on
`PATCH /users/me/`, which let a client point its own profile at any URL; uploads
now go through the endpoint above.

Avatars are stored in object storage under `avatars/<user uuid>/<random>.<ext>`
and served from `/avatars/<user uuid>/<random>.<ext>` on the API host
(`nginx` proxies that prefix to the S3 gateway). The random component means a
replaced avatar always gets a new URL, so a cached one cannot be served
mistakenly for the new image.

The upload is **decoded and re-encoded before storage** — the stored bytes are
not what the client sent. That is what discards EXIF, which routinely carries GPS
coordinates, and it also means a file renamed to `.png` is rejected unless its
bytes really are a PNG. SVG is refused outright (it can carry script) and so is
anything over 5 MB or 4096×4096.

Only the storage **key** is kept on the user (`avatar_key`); the public URL is
derived on read. The legacy `avatar` URL column is kept and still renders when
`avatar_key` is empty, so avatars copied in from a Google or 42 profile are
untouched.

Both endpoints invalidate the cached public profile, which otherwise holds a
stale avatar URL for `PROFILE_TTL` (300 s).

# GDPR data export

A user can request a machine-readable copy of their personal data
([Art. 15](https://gdpr-info.eu/art-15-gdpr/), Art. 20).

```txt
GET    /api/v1/gdpr/                    List the caller's exports
POST   /api/v1/gdpr/                    Request one (202, queued)
GET    /api/v1/gdpr/<uuid>/             Status
GET    /api/v1/gdpr/<uuid>/download/    Stream the archive
POST   /api/v1/gdpr/<uuid>/link/        Email a presigned URL (202, queued)
DELETE /api/v1/gdpr/<uuid>/revoke/      Delete it now
```

Generation is asynchronous: `POST` returns `202` with a `pending` row and a Celery
task collects the data, gzips it, and uploads it to the private
`gdpr-private-data/` prefix. Poll the status endpoint until it reports `ready`;
`202` means still building, `409` means it failed, `410` means it expired.

The archive is gzipped JSON — one file with a `schema_version` and a `data`
object keyed by section (profile, emails, connected_accounts,
linked_login_count, two_factor_devices, activity, posts, messages,
notifications, connections, watchlists, preferences, reactions).

Section and field names are deliberately neutral product language, not backend
model names (e.g. `connections`, not `social_graph`; `votes`, not `post_votes`),
and pure internals are dropped outright (`avatar_key`, post tree `path`/`depth`).
Export files leave our perimeter, so their schema must not mirror it 1:1.
`apps/gdpr/tests.py::test_no_internal_names_leak_into_export_keys` pins this.

### Access control

Two independent gates, and the export id is **not** a capability on its own:

- every queryset is scoped to `request.user`, so another user's id returns `404`
- `SessionAuthentication` requires the caller's session **and** enforces CSRF

A presigned URL is also available, because a file only a browser can fetch is
awkward for some users. **That URL is a bearer capability** — whoever holds it can
read the export until it expires. It is therefore opt-in per request, never
issued automatically, short-lived (`GDPR_PRESIGNED_URL_TTL`, default 1 h) — and
it is **emailed, never returned in a response**. `POST .../link/` answers `202`
and queues a Celery task that generates the URL at send time (so the TTL
countdown starts when the email is composed, not when the button was tapped)
and mails it to the account address. SMTP failure retries with backoff without
touching the export itself. The task re-checks the export is still `ready` and
unexpired before sending — between the request and the worker running, it may
have expired or been revoked, in which case nothing is sent. An account with no
email address on file gets `409` instead of a queued task.

`gdpr-private-data/` is deliberately absent from the bucket's public-read policy,
and the SeaweedFS *filer* — which ignores per-object ACLs and was measured serving
private exports to an anonymous caller — is not published in `docker-compose.yml`.
Both matter; neither alone is sufficient.

### Audit trail

Every action on personal data leaves an `Activity` row (`apps/activity`), written
with the same `log_with_req` / `log` service functions the rest of the codebase
uses — views log with the request (capturing IP, user agent, session), tasks log
with the user:

| Action | Event | Where |
|---|---|---|
| export requested | `export_requested` | `POST /gdpr/` |
| archive downloaded | `export_downloaded` | `GET /gdpr/<uuid>/download/` |
| link email queued | `export_link_requested` | `POST /gdpr/<uuid>/link/` |
| link email sent | `export_link_emailed` | delivery task |
| link email failed (retries exhausted) | `export_link_failed` | delivery task |
| build failed (retries exhausted) | `export_build_failed` | build task |
| export revoked | `export_revoked` | `DELETE /gdpr/<uuid>/revoke/` |

List/status reads intentionally log nothing — polling must not flood the trail —
as do validation rejections (404/409/410) and skipped task paths (expired,
revoked, or missing rows): no personal data moves in any of those cases.
Properties carry only `export.id`; the presigned URL and email content never
touch the audit row.

### Retention

`GDPR_EXPORT_TTL_HOURS` (default 1) is stamped on the row when the user asks,
not when the build finishes, so the clock cannot be extended by a slow build. A
beat task (`purge-expired-exports`, every 5 minutes) deletes the **stored
object** as well as the row — a row marked expired while the file sits in the
bucket is exactly the leak this feature exists to prevent.

### What is excluded

- **Secrets.** TOTP `secret`, OAuth access/refresh tokens, the password hash, and
  JWT identifiers are stripped. `linked_login_count` records *that* token rows
  exist without exporting them.
- **Other people's data.** Chat messages are filtered to `sender=user` even in a
  shared conversation. Notifications carry the actor's username, not their
  profile. `Block.reason` is a note written *about* someone else and is dropped.
- **Soft-deleted posts** are included with `body` set to `null`: the row is still
  the user's data, but the retracted text is not republished.
- **`ai_gateway.Interaction`** is AI-training data derived from activity rather
  than user-facing personal data, and carries a `CharField user_id` instead of a
  real FK — a naive sweep would both over- and under-collect. Revisit if that
  policy changes.

Extending the collector to a new model is a deliberate policy decision, not a
mechanical one: decide per model whether the rows are the user's data, whether
anyone else's is entangled, and whether anything has to be blanked rather than
dropped.

---

# Media, Posts, Reactions, Ratings, Watchlists, AI

## Rating workflows

Preferences expose eight operations under `/api/v1/preferences/`. Ratings remain
floating-point values from 1 to 5, and writes affect only the authenticated user.
Statistics and top-rated media are public. The model/service still support legacy
null ratings, which are excluded from aggregates; HTTP rating requests require a
non-null value.

`MediaPreferenceService` owns individual and bulk writes, media resolution,
activity recording, and aggregate queries. Bulk requests are atomic, accept an
empty `items` list, and collapse duplicate media to the last supplied rating while
preserving first-appearance result order. Repeating an unchanged rating still
records an activity.

Preferences, their activities, and the existing AI outbox entries commit or roll
back together. The AI mapper retains its existing scale conversion: a preference
rating of `4.5` becomes an AI `rating_value` of `9.0`. Removing a rating records
`rate_removed` but does not introduce an AI removal action.

`apps/preferences/cache.py` shares the media-statistics payload across its
accessors and uses versioned cache namespaces for media, user summaries, and
top-rated queries. Writes change the affected namespace tokens after commit.
Reads inside transactions bypass shared caches, so uncommitted results cannot
leak into them. Old namespace entries expire through their normal TTLs, and cache
failures fall back to database queries. Demo-data cleanup retains its existing
media invalidation entry point.

Top-rated query parameters retain defaults of `min_votes=1` and `limit=10`.
`limit=0` returns an empty list, negative limits now return `400` rather than a
server error, and malformed integer parameters retain the existing error message.
There is no new upper limit or batch-size restriction. Media identifiers are
strings such as `301_movie` and `302_tv`.

## Discussion workflows

`PostService` owns post/reply writes, read orchestration, and posts-specific cache
scopes and TTLs. It uses the namespace utilities in `core/cache.py` directly.
`Post.objects` exposes the chainable `PostQuerySet` methods from
`apps/posts/managers.py` for counts, thread/media/author filtering, and database
ordering. Payload mapping, viewer-vote personalization, and bounded hot ranking
remain in the service. The default manager still includes deleted posts.
Public service entry points remain available, including
`PostService.invalidate_post(post_or_id)` for vote integration and demo cleanup.

Roots point to themselves at depth zero. Replies inherit the parent's media and
root, use slash-separated eight-digit ID segments, and stop at depth 10. Threads
are flat path-ordered lists capped at 2,000 nodes. Soft deletion returns a `200`
tombstone with empty title/body and preserves children; replies to deleted parents
remain supported. Ranking still uses vote-derived scores and the existing hot
formula, including its 2,000-candidate bound.

Detail, thread, and media-feed caches use namespace keys. Posts, post-vote totals,
and preferences share the transaction-aware primitives in `core/cache.py`, while
retaining app-specific scopes and TTLs. Namespace token changes run after commit;
transaction-local reads bypass shared caches. Post payloads aggregate vote totals
directly from SQL rather than nesting a separately cached vote-count response.
Shared payloads never contain personalized votes: readers copy them before a
bulk viewer-vote overlay. Cache invalidation is best-effort, not atomic with the
database; TTLs bound stale entries when cache writes fail. The stored metadata-key
suffix remains `:generation` for compatibility with existing Redis entries; the
Python utilities use namespace terminology.

Feed queries default to `limit=20&offset=0&sort=hot` and reject limits outside
1–100, negative offsets, or unknown sorts. My-posts queries retain integer
coercion and service clamping (`limit=0` uses 20). The user movie-comments listing
retains strict bounds, a default limit of 10, optional TV inclusion, and existing
privacy/block checks. Feed and author listings use `{count, results}` internally;
the renderer exposes the results as `data` and totals in `meta.pagination`.
Threads return `data` lists without pagination metadata.

## Route map

Live under `/api/v1/` in the apps listed in [Project Structure](#project-structure).
The schemas in `/api/v1/docs/` are generated from the views and are authoritative for
request and response bodies; the route map:

```txt
# media/  (TMDB-backed, all GET)
GET /api/v1/media/movies/<tmdb_id>/              GET /api/v1/media/tv/<tmdb_id>/
GET /api/v1/media/discover/movies/               GET /api/v1/media/discover/tv/
GET /api/v1/media/trending/                      GET /api/v1/media/genres/
GET /api/v1/media/search/<query>/                Cross-type search
GET /api/v1/media/search/movies/<query>/         GET /api/v1/media/search/tv/<query>/

# posts/  (discussion threads, +1/-1, hot ranking)
POST   /api/v1/posts/                   Create a post
GET    /api/v1/posts/me/                My posts
GET    /api/v1/posts/user/<username>/movies/?limit=10&offset=0
GET    /api/v1/posts/<post_id>/         A post
PATCH  /api/v1/posts/<post_id>/edit/    Edit
DELETE /api/v1/posts/<post_id>/delete/  Delete
POST   /api/v1/posts/<post_id>/reply/   Comment
GET    /api/v1/posts/<post_id>/thread/  A post and its replies
GET    /api/v1/posts/media/<media_id>/feed/

# reactions/
POST   /api/v1/reactions/media/<media_id>/          React to a movie/TV
DELETE /api/v1/reactions/media/<media_id>/          Remove that reaction
GET    /api/v1/reactions/media/<media_id>/state/    My reaction to it
POST   /api/v1/reactions/bulk/                      Reactions for many media at once
POST   /api/v1/reactions/posts/<post_id>/upvote/    POST …/downvote/
POST   /api/v1/reactions/posts/<post_id>/vote/      Set a vote
DELETE /api/v1/reactions/posts/<post_id>/vote/remove/
GET    /api/v1/reactions/posts/<post_id>/vote/state/

# preferences/  (ratings)
POST   /api/v1/preferences/media/<media_id>/rate/          Rate
DELETE /api/v1/preferences/media/<media_id>/rate/delete/   Remove the rating
GET    /api/v1/preferences/media/<media_id>/my-rate/       My rating for one media
GET    /api/v1/preferences/media/<media_id>/stats/         Aggregate stats
GET    /api/v1/preferences/media/top-rated/                Top rated
GET    /api/v1/preferences/ratings/me/                    My ratings
POST   /api/v1/preferences/ratings/bulk/                  Set many at once
GET    /api/v1/preferences/ratings/summary/               My summary

# watchlist/
GET    /api/v1/watchlist/public/  trending/  by-media/<media_id>/  mine/
GET    /api/v1/watchlist/user/<username>/             Also POST to create one
GET    /api/v1/watchlist/user/<username>/search/
GET    /api/v1/watchlist/user/<username>/public/?page=1
GET    /api/v1/watchlist/<watchlist_id>/              Also PATCH, DELETE
POST   /api/v1/watchlist/<watchlist_id>/set-default/
GET    /api/v1/watchlist/<watchlist_id>/items/        POST to add an item
DELETE /api/v1/watchlist/<watchlist_id>/items/<media_id>/
PATCH  /api/v1/watchlist/<watchlist_id>/items/<media_id>/status/
GET    /api/v1/watchlist/<watchlist_id>/stats/        <watchlist_id>/search/
POST   /api/v1/watchlist/move/<media_id/>
GET    /api/v1/watchlist/toggle/<media_id>/          Also POST

# ai/  (relay to AI_SERVICE_URL, authenticated by AI_SERVICE_SECRET)
POST /api/v1/ai/chat/                       SSE chat relay
POST /api/v1/ai/interactions/               Record an interaction
GET  /api/v1/ai/recommend/for-you/           Personalized recommendations
POST /api/v1/ai/recommend/by-description/    Public description recommendations
POST /api/v1/ai/recommend/by-cast/           Public cast recommendations
POST /api/v1/ai/recommend/by-covers/         Public cover recommendations
GET  /api/v1/ai/analytics/catalog/           Catalog analytics
GET  /api/v1/ai/analytics/catalog/export/    Download catalog analytics
GET  /api/v1/ai/analytics/operations/        Operational analytics
GET  /api/v1/ai/analytics/overview/          Analytics overview
GET  /api/v1/ai/analytics/users/me/          The caller's taste profile
```

AI routes preserve upstream response bodies and status codes instead of adding
the standard JSON envelope. Only the three public recommendation routes allow
anonymous access. The listed routes also accept their existing no-trailing-slash
form; unsupported paths and methods are rejected locally. Downloads preserve
`Content-Disposition`, and upstream rate limits preserve `Retry-After`.

User-facing AI data import/export routes are not exposed by the gateway. The
upstream bulk-import endpoint remains an internal dependency of interaction
delivery; it is not available through the catch-all proxy route.

Chat uses a synchronous function-based DRF view with standard dispatch. Responses
stream incrementally through an async iterator under ASGI/Daphne, with a
synchronous streaming fallback under WSGI. Cookie-authenticated writes still
require CSRF. Disconnects close the upstream stream, and chat responses disable
caching and proxy buffering.

Interaction delivery retains its existing AI import endpoint, payload fields,
action names, rating scale, timestamps, and internal JWT claims. Migration
`ai_gateway.0002_interaction_delivery_claims` adds local delivery bookkeeping only.
Beat still drains up to 500 due rows every 10 seconds, grouped by user. Persistent
claims prevent overlapping jobs from sending the same rows concurrently; expired
claims are recoverable after 120 seconds. Failed rows become due after
`30 * 2**previous_failures` seconds and stop after five recorded failures. Beat
owns this retry schedule, rather than racing separate Celery retry chains.

Delivery is not exactly-once: if the AI service accepts an import but its
acknowledgement is lost, a later retry can duplicate the import. No upstream
idempotency contract is introduced. Apply migrations before starting the updated
backend, workers, and Beat; do not leave old delivery workers running alongside
the new claim-aware workers.

### Watchlist workflows and caching

Watchlist reads use the model-linked querysets in `apps/watchlists/managers.py`;
both models attach them directly with `.as_manager()`. `WatchlistService` owns
mutations, default-list creation, activity records, and transaction boundaries.
Mutations lock the owner's user row first, so default-list creation/switching,
item moves, and toggles are serialized per owner. A toggle decides from live
database state; removing a title still removes it from all of the owner's lists
and ignores add-only fields.

The page serializers in `apps/watchlists/serializers.py` own collection pagination:
20 rows by default, `page_size` capped at 100, and support for `page=last`.

Details, items, owner collections, by-media collections, searches, and personal
media state read PostgreSQL. Only statistics (60 seconds), public discovery
(5 minutes), and trending discovery (15 minutes) use `core/cache.py` namespace
caching. Discovery caches ranked IDs for common query variants, not model
snapshots; current public rows, owners, and item counts are loaded on each read.
Permissions are always checked against PostgreSQL before returning statistics.

Watchlist/item save and delete signals invalidate affected namespaces after
commit, including admin changes, moves, and cascades. Bulk create/update bypasses
signals: bulk writers must call `WatchlistService.invalidate()` with affected
watchlist IDs where statistics may already be cached. Demo seeding explicitly
refreshes discovery. No Redis key scans or global cache flushes are needed.

### Profile collections

- `GET /api/v1/posts/user/<username>/movies/?limit=10&offset=0` returns
  non-deleted movie posts and replies by that user, newest first (post ID breaks
  timestamp ties). TV comments are excluded by default; add `include_tv=true`
  to include TV posts and replies in the same paginated feed. Each post retains its existing
  fields and adds `media_title`, `media_poster`, `media_year`, and `tmdb_id`.
  Unknown posters/years are `null`. `limit` defaults to 10 (range 1–100), and
  `offset` defaults to 0; invalid values return `400`.
- `GET /api/v1/watchlist/user/<username>/public/?page=1` returns only public
  watchlists, newest first, with `item_count` for the number of titles in each.
  Private and followers-only lists are excluded even for owners and followers.
  Pages default to 20 lists; `page_size` is capped at 100. An invalid or
  out-of-range page returns `404` (an empty collection's first page returns `200`).

Both collections allow anonymous reads of public profiles. Private-profile
collections are owner-only, regardless of follower status. An authenticated
viewer blocked in either direction receives `403`; an unknown username returns
`404`. Authorization and list visibility are checked against the database on
each request, not reused from cached collection data.

Responses use the standard envelope: rows are in `data`, totals in
`meta.pagination.count`, and watchlist navigation in `meta.pagination.next` and
`meta.pagination.previous`.

The existing authenticated `GET /api/v1/users/<username>/` profile response also
includes read-only `created_at` (ISO 8601) for “Member since.” Its authentication
and private-profile response behavior are unchanged. No database migration is
required for these additions.

---

# Health

| GET endpoint | Purpose |
|---|---|
| `/api/v1/health/` | Basic API availability: `healthy` |
| `/api/v1/health/live/` | Dependency-free process liveness: `live` |
| `/api/v1/health/ready/` | Required dependencies: `ready` or `not_ready` |
| `/api/v1/health/detailed/` | Per-dependency results: `healthy`, `degraded` or `unhealthy` |

These endpoints are public and ignore bearer tokens and JWT cookies, including
expired credentials. Responses include `Cache-Control: no-store` and the normal
request-ID header and JSON metadata. `/live/` also supplies the CSRF cookie used
by browser clients before authentication.

`HealthService` runs five checks for `/ready/` and `/detailed/`:

| Check | Probe | Configuration |
|---|---|---|
| `database` | `SELECT 1` on a short-lived connection | Django's default database |
| `redis_cache` | Redis `PING` | `REDIS_CACHE_URL` |
| `redis_celery` | Redis `PING` | `CELERY_BROKER_URL` |
| `redis_channels` | Redis `PING` | `REDIS_CHANNEL_URL` |
| `ai_service` | `GET /ai/health` | `AI_SERVICE_URL` |

Each dependency is checked even if an earlier probe fails. PostgreSQL probes use
a two-second connection timeout and a one-second statement timeout, scoped to
the probe connection. Redis and AI probes use two-second connection and
one-second read timeouts. Redis retries are disabled; Redis probes only ping.

All five dependencies must be available for HTTP `200`. An AI response of
`200` with `status: "degraded"` remains ready, following the AI service's
availability contract. It appears as `degraded` in detailed results and includes
`"AI service is degraded."` in readiness details. Timeouts, connection failures,
redirects and invalid AI responses fail the check. Any failed check produces HTTP
`503`; public details are stable messages and exceptions are logged server-side.

Successful readiness response (HTTP `200`):

```json
{
  "success": true,
  "status_code": 200,
  "message": "OK",
  "data": {
    "status": "ready",
    "checks": {
      "database": "ready",
      "redis_cache": "ready",
      "redis_celery": "ready",
      "redis_channels": "ready",
      "ai_service": "ready"
    },
    "details": {}
  },
  "errors": null,
  "meta": {
    "api_version": "v1",
    "request_id": "probe-123",
    "timestamp": "2026-11-13T12:00:00+00:00"
  }
}
```

Failed readiness response (HTTP `503`):

```json
{
  "success": false,
  "status_code": 503,
  "message": "Service Unavailable",
  "data": null,
  "errors": {
    "status": "not_ready",
    "checks": {
      "database": "ready",
      "redis_cache": "ready",
      "redis_celery": "not_ready",
      "redis_channels": "ready",
      "ai_service": "ready"
    },
    "details": {"redis_celery": "Redis is unavailable."}
  },
  "meta": {
    "api_version": "v1",
    "request_id": "probe-124",
    "timestamp": "2026-11-13T12:01:00+00:00"
  }
}
```

Detailed responses put a `{status, detail?}` object under each check name. Like
readiness, their payload is in `data` on HTTP `200` and in `errors` on HTTP `503`.
Metrics are served by `django_prometheus` at the site root (`/metrics`). Shared
request-ID, CSRF-cookie and access-logging middleware live in `core/middlewares.py`.

Run the health and shared logging tests with:

```bash
bash scripts/test-backend.sh apps.health core.test_logging
```

The isolated runner supplies PostgreSQL and Redis for integration checks. AI
responses, outages and timeouts are simulated in tests.

---

# Notifications

Endpoints:

```txt
GET  /api/v1/notifications/?page=1               My inbox (20 per page, newest first)
GET  /api/v1/notifications/unread-count/         My visible unread count
POST /api/v1/notifications/<id>/read/            Mark one notification read
POST /api/v1/notifications/read-all/             Mark my visible inbox read
```

All endpoints authenticate with the existing cookie/JWT flow. Writes require
the CSRF header when using cookies. No username or recipient id is needed:
the inbox is always scoped to the caller, and another user's notification id
returns `404`. Mark-read and read-all are idempotent; retries cannot make an
item unread again. Read-all returns `{"updated": <number>}` and unread-count
returns `{"unread_count": <number>}` inside the standard `data` envelope.

For compatibility, `GET /notifications/<username>/` still works for the caller's
own username. `POST /notifications/toggle-read/` still accepts `{"id": <id>}`,
but now **sets read to true rather than toggling**. New clients should use the
routes above.

### Self-contained notification data

Notifications contain current information, not navigation links or copies of
post text. The existing actor and generic target relations are expanded into
small, explicit summaries:

```json
{
  "id": 42,
  "event_type": "reply",
  "read": false,
  "timestamp": "2026-10-07T12:30:00Z",
  "actor": {
    "id": "user-uuid",
    "username": "alice",
    "display_name": "Alice",
    "avatar": "https://localhost/avatars/alice/avatar.png"
  },
  "subject": {
    "kind": "post",
    "id": 123,
    "available": true,
    "root_id": 100,
    "parent_id": 110,
    "title": "",
    "excerpt": "I noticed the same detail in the final scene…",
    "is_deleted": false,
    "media": {
      "tmdb_id": 550,
      "media_type": "movie",
      "title": "Fight Club",
      "poster_path": null
    }
  }
}
```

A follow's subject has `kind: "user"`, its UUID, `available`, and a `profile`
with the same small identity fields as `actor`. Avatar and poster URLs are image
references only; `target_url` has been removed. Emails, full profiles, tree
paths, ranking data and database content-type identifiers are not exposed.

Actor names/avatars and post summaries reflect edits immediately. Excerpts are
plain text, capped at 240 characters. Soft-deleted posts have `title` and
`excerpt` set to `null`; permanently removed or unsupported targets have
`available: false` and only their kind/id. Blocked actors are hidden from both
the inbox and unread count, even if blocking happened after the alert was made.

Pagination runs in the database before targets are batch-loaded, including
post/media joins. `NotificationPageSerializer` in `serializers.py` owns pagination;
`NotificationQuerySet` provides inbox, unread and retention queries. In HTTP
responses, the list is in `data` and pagination is in `meta.pagination`.

### Triggers and recipients

Follow/vote signals and explicit `PostService` calls use `NotificationService`:

| Event type | Trigger | Recipient |
|---|---|---|
| `follow` | New follow | User being followed |
| `upvote` | New upvote or downvote switched to upvote | Post/reply author |
| `downvote` | New downvote or upvote switched to downvote | Post/reply author |
| `reply` | New reply | Immediate parent author |
| `post_updated` | Title or body changes | Parent author and users who replied beneath the changed post |
| `post_deleted` | Post/reply soft-deleted | Same discussion participants |
| `export_link_emailed` | Export email accepted by the mail service | Export owner |

Root-post changes notify repliers in that thread. Reply changes notify its parent
author and repliers below that node. Each recipient gets one alert per action.
Self-actions, inactive recipients and blocked pairs are suppressed. Unchanged
edits, tree-metadata saves and repeated deletion produce no new event.
`@username` is ordinary text and does not produce mention notifications.

Follow/upvote/downvote/reply deduplication is per actor/recipient/event/target; export
alerts remain deduplicated per owner/export. Edit/delete alerts use the existing
activity row's ID internally, so separate edits produce separate alerts and
reprocessing one action preserves its notification and read state. Post mutations,
activity and notifications share one transaction.

Each vote direction has its own alert. Switching directions can leave one
historical `upvote` and one `downvote` alert for the same actor and post. Repeated
toggles preserve the existing alert's ID, timestamp and read state. Removing a
vote or saving its metadata produces no alert. Vote changes and their alerts
share the vote service's transaction.

Migration `notifications.0006_discussion_notifications` removes existing mention
alerts and adds a nullable internal `activity_id`. Other existing alerts retain
their IDs, timestamps and read state. Reversing removes action-based alerts;
deleted mention alerts cannot be restored.

Migration `notifications.0008_vote_notifications` renames existing `like` alerts
to `upvote`. If both names already exist for the same event, it keeps the oldest
alert's ID and timestamp and marks it read if either copy was read. Other alerts
are preserved. Reversing renames `upvote` to `like` and deletes `downvote` alerts;
merged duplicates and deleted downvote alerts cannot be restored.

### Frontend handoff

The endpoints, response fields, read operations and pagination format stay the
same. Add `post_updated` ("edited a post/reply") and `post_deleted` ("deleted a
post/reply") to the event labels; use `subject.parent_id` to distinguish replies.
Replace the `like` label with `upvote` ("upvoted your post/reply") and add
`downvote` ("downvoted your post/reply").
Remove `mention` from the supported event types. For deleted subjects, display a
placeholder using `is_deleted` and the null title/excerpt. Keep the unknown-event
fallback, and use a system label when `actor` is null for export-email alerts.

### Delivery and retention

This follows the signals + REST approach: notifications are stored in-app,
not emailed or pushed over WebSocket. A client can poll unread-count every 30
seconds while signed in and visible, and fetch the paginated inbox when opened.

Celery Beat runs `apps.notifications.tasks.purge_read_notifications` nightly at
03:00 in its configured timezone (UTC by default). It deletes read notifications
whose creation timestamp is older than `NOTIFICATION_READ_RETENTION_DAYS`
(default 90); unread notifications remain. Deletions are bounded to 10,000 per
run, in batches of 1,000. A larger backlog is handled by subsequent runs.

Notifications are registered in Django Admin. OpenAPI definitions live in
`apps/notifications/docs.py` alongside the app's backend contract.

---

# Chat (WebSockets)

REST endpoints:

```txt
GET    /api/v1/chat/conversations/                          List my conversations
POST   /api/v1/chat/conversations/direct/                   Get or create a direct conversation
POST   /api/v1/chat/conversations/group/                    Create a group conversation
GET    /api/v1/chat/conversations/<id>/messages/            Message history (marks messages read)
GET    /api/v1/chat/presence/online/?ids=<uuid1>,<uuid2>     Online status for up to 200 users
```

WebSocket endpoints (proxied by nginx on `/ws/`, long timeouts):

```txt
ws://…/ws/chat/<conversation_id>/    Send/receive messages in a conversation
ws://…/ws/presence/                  Online/offline events + heartbeat
```

## Chat workflows and storage

`Conversation`, `ConversationParticipant`, and `Message` expose model-linked
querysets from `apps/chat/managers.py`. Services own validation, access checks,
payload mapping, and read markers; consumers own the WebSocket transport.

**Message history is not cached.** Every history request reads PostgreSQL,
orders by descending message ID, and advances the caller's read marker only to
the newest fetched timestamp. Sending cannot move a read marker or conversation
recency backwards. HTTP history defaults to 30 messages and accepts limits 1–100;
direct service calls retain their existing clamping behavior.
Migration `chat.0003_message_history_index` adds a `(conversation_id, id DESC)`
index for history and last-message selection, retaining the existing timestamp
index. A local 25,000-message SQL profile showed that this avoided scanning past
20,000 unrelated messages for an older conversation; this is not a production
latency guarantee.

Only the existing conversation-summary cache remains (30 seconds per user), using
the namespace utilities in `core/cache.py`. Its invalidation runs after commit,
and transaction-local reads bypass it. A cold non-empty list uses four batched
queries; a warm list still checks current membership in one SQL query before
returning cached summaries. Membership changes through admin and user deletion
invalidate affected lists. Raw/bulk message writes outside the service must call
`ChatService.invalidate_conversations()` explicitly when summary freshness matters.
Redis and database updates are not atomic; cache failures fall back to SQL, with
the summary TTL bounding residual stale data.

Chat membership and blocking decisions use current database rows, not cached
authorization. Membership is rechecked for incoming frames and outgoing message
events. Direct creation and sending coordinate block checks with ordered user-pair
locks. Group sends remain allowed, with blocked recipients filtered at delivery;
history visibility is unchanged. No new activity or AI interaction events are added.

`PresenceService` lives in `apps/chat/services.py` and is separate from query
caching. It stores one Redis set per user at
`chat:presence:user:<uuid>:connections`, containing presence-socket channel names.
`PRESENCE_REDIS_URL` defaults to `REDIS_CHANNEL_URL`, using the non-evicting
`redis-channels` service rather than the LRU cache. There are no presence leases,
TTLs, timestamps, Lua scripts, or in-memory production fallback.

Connect/disconnect update the connection set and count it in one Redis transaction.
Only the first registration emits online; only the final removal emits offline.
Duplicate registration and stale disconnects do not affect other tabs. Presence
queries batch `SCARD` calls, and existing JSON heartbeats idempotently re-register
their connection after a Redis reset, without refreshing an expiry. Heartbeat
re-registration acknowledges online status but does not broadcast an online event.
Only `/ws/presence/` connections count toward presence, not chat sockets alone.

Daphne sends WebSocket protocol pings every 30 seconds with a 30-second pong
timeout. Browsers reply automatically; unresponsive connections close and trigger
disconnect cleanup. Protocol ping/pong does not enter the consumer's JSON handler
or revalidate JWTs. Existing JSON heartbeat frames and acknowledgments are unchanged.

Presence is best-effort: Redis failures return offline/false without inventing
transition events. **Abrupt API-worker termination can leave stale registrations**
because keys never expire; those require explicit reconciliation. No automatic
worker-crash recovery is provided. A Redis reset loses registrations until clients
send a JSON heartbeat or reconnect. Never clear another live worker's registrations
as a startup shortcut. The presence endpoint still returns `{"results": [...]}`
inside the response envelope. Message history remains uncached in PostgreSQL.

## WebSocket authentication

The access token travels in the `access-token` HttpOnly cookie — the same cookie
as the REST API — never in the handshake itself: browsers attach cookies to the
upgrade automatically, so JavaScript never touches the token and there is nothing
to leak into logs. A `?token=` query parameter is rejected with close code `4401`
(as are missing/invalid cookies), as are bearer tokens offered via
`Sec-WebSocket-Protocol` (accepting them would put the secret back in
JavaScript-reachable memory). No subprotocol is negotiated.

Authentication is rechecked before processing incoming frames or delivering
chat/presence events. Password changes, account disabling/deletion, or expiry
close the socket with `4401` on its next activity, before delivering the event.
An idle socket is not proactively closed by a timer. On expiry, refresh the
access cookie with CSRF and reconnect; refreshing cookies does not update the
credential on an already-open socket. Revalidation adds a database lookup per
frame/event; load testing this cost remains follow-up work.

Cross-site hijacking is stopped by `AllowedHostsOriginValidator` plus the
cookie's `SameSite=Lax` (withheld on cross-site handshakes, which are never
top-level navigations). Use `wss://` in production — plain `ws://` would send
the cookie in cleartext.

## Frames

Client → server:

```json
{"action": "send", "body": "hello", "client_msg_id": "c1"}
{"action": "ping"}
{"action": "heartbeat"}
```

Server → client:

```json
{"type": "message", "message": {"id": 1, "conversation": 1, "sender": "<user-uuid>", "sender_username": "alice", "body": "hello", "created_at": "..."}, "client_msg_id": "c1"}
{"type": "error", "code": "blocked", "detail": "Messaging is not allowed between these users."}
{"type": "presence", "event": "online", "user_id": "<user-uuid>"}
{"action": "pong"}
{"action": "heartbeat_ack", "online": true}
```

`client_msg_id` is echoed only to the sender, for optimistic-UI matching; it does
not deduplicate retried sends. Non-string bodies produce `invalid_message` rather
than disconnecting the socket with an unhandled error. Close
codes: `4401` unauthenticated, `4403` not a participant, `4404` conversation not
found. A broadcast failure closes the sending socket with standard code `1011`;
the message has already committed and can be recovered through history. Broadcasts
are best-effort, not exactly-once delivery. Both WS and REST chat endpoints are documented in Swagger/Redoc via
`drf-spectacular-websocket`.

---

# Response Envelope

`core.renderers.StandardJSONRenderer` is DRF's only renderer, so **every** `/api/v1/`
response — including the auth and social ones — arrives in this shape. The `data`
payloads quoted earlier in this file are the `data` field, not the whole body.

## Success Response

```json
{
    "success": true,
    "status_code": 200,
    "message": "OK",
    "data": {
    },
    "errors": null,
    "meta": {
        "api_version": "v1",
        "request_id": "a6e26606-019f-4f06-b2ba-bbd39e2a133e",
        "timestamp": "2026-05-16T17:53:33.306896+00:00"
    }
}
```

## Error Response

```json
{
    "success": false,
    "status_code": 401,
    "message": "Unauthorized",
    "data": null,
    "errors": {
        "detail": "Token is expired",
        "code": "token_not_valid"
    },
    "meta": {
        "api_version": "v1",
        "request_id": "61f66aa6-7439-47ab-acd8-76fdca1ae9b6",
        "timestamp": "2026-05-16T17:53:01.596630+00:00"
    }
}
```

`message` is the HTTP status phrase, so it carries no information of its own. Any
`2xx` puts the body in `data` and nulls `errors`; anything else does the reverse.
`meta.request_id` echoes an inbound `X-Request-Id` when the client sends one, and
`meta.pagination` (`count`/`next`/`previous`) is added for paginated list endpoints,
which use `LimitOffsetPagination` at `PAGE_SIZE=20`.

Validation errors keep their shape in `errors` rather than being flattened, e.g.
`{"username": ["A user with that username already exists."]}`. Anything that escapes
DRF's handler becomes a generic `500` with
`{"detail": "An unexpected error occurred. Please try again later."}` — the real
cause is in the logs, not the response.

---

# Logging (Elastic Common Schema)

Python log records are formatted by **`core.logging.ECSFormatter`**, a thin
subclass of Elastic's `ecs_logging.StdlibFormatter`, configured in
`core/settings.py`. Each record is one JSON line, including exception stack
frames escaped inside the JSON string. The library supplies timestamps,
lowercase levels, process/thread and source metadata, and `error.*` fields.

`log.level` is nested inside the `log` object, matching how ECS defines it
(`log` is a group and `level` is a field within it). The library's own
serialiser writes it as a flat dotted key beside that object instead;
`ECSFormatter` corrects that so the document is internally consistent. The one
remaining dotted key is `ecs.version`, which is a single top-level ECS field
name rather than a group, so it is left as it is.

`core/logging.py` also adds request metadata through a handler filter;
`core/middlewares.py` emits access events. Application code passes ECS
field names directly in `extra=`.

## Output streams

| Stream | Handler | Used for |
| --- | --- | --- |
| stdout | `console` (`StreamHandler`) | Container log collection |
| `logs/app.log` | `file` (`RotatingFileHandler`) | Local debugging; rotates at 10 MiB with five backups |

Both handlers use the same formatter and request filter. `django`,
`django.server`, and `trans` have explicit handlers with propagation disabled;
other Python loggers inherit the root handlers. Celery's `setup_logging` signal
in `core/celery.py` applies this same configuration to workers and beat.

`ENVIRONMENT=prod` or `stag` selects `INFO`; other environments select `DEBUG`.
`service.environment` carries that value. The noisy `django.template`,
`django.db.backends`, `django.utils.autoreload`, and `asyncio` loggers start at
`WARNING`. Output levels are always lowercase (`info`, `warning`, `error`, …),
as emitted by the package.

Daphne runs with `-v 0`, which disables its own access log: it writes
Apache-style plain text directly to stdout, bypassing Python logging, so no
formatter can make it ECS. [The field reference](#field-reference) below documents
the per-request access event emitted instead. Daphne's own logger records (the
`daphne.*` names) do flow through this configuration as ECS.

## Reading the logs

`docker compose logs` prefixes every line with the service and container name
(`api-1  | …`), which is not part of the payload. Strip it before parsing:

```bash
docker compose logs --no-log-prefix api | tail -1 | jq
docker compose logs --no-log-prefix worker | tail -1 | jq
```

To follow one request, filter on its id and pretty-print:

```bash
docker compose logs --no-log-prefix api | grep "<request_id>" | jq .
```

A few lines on the stream are **not** application log records and will not parse
as JSON, by design:

- The Compose service prefix itself.
- `collectstatic` and `migrate` command output.
- Celery's ASCII startup banner in `worker` / `beat` (the `[queues]`, `[config]`
  and `[tasks]` blocks). It is written to stderr before logging is configured.
  Celery's actual log *records* after that are ECS, on the `celery.*` loggers.
- One startup line from `django-environ` about `/app/.env` not being found. It is
  emitted while `core/settings.py` is being imported, i.e. before this
  configuration can be applied.

Because those are emitted at startup, `… | tail -1 | jq` is reliable for a
running service. Scanning a whole stream needs a tolerant parser. Point the
shipper at one source per service and route these separately rather than failing
the whole batch.

## Example line

Access event excerpt, pretty-printed for readability. `@timestamp` leads;
everything else is nested except `ecs.version`, which is a single dotted ECS
field name. Elasticsearch queries use dotted field paths regardless.

```json
{
  "@timestamp": "2026-09-28T10:28:58.806Z",
  "message": "API Request Completed",
  "ecs.version": "1.6.0",
  "service": {"name": "backend", "environment": "prod"},
  "log": {"level": "info", "logger": "trans"},
  "host": {"name": "api-1"},
  "process": {"pid": 41},
  "event": {
    "dataset": "backend.application",
    "kind": "event",
    "category": ["web"],
    "type": ["access"],
    "outcome": "success",
    "duration": 98000000
  },
  "http": {
    "version": "1.1",
    "request": {"id": "08a8dfd4-b6f4-41de-8dcd-82b868a2b589", "method": "GET"},
    "response": {"status_code": 200, "body": {"bytes": 7343}}
  },
  "url": {
    "path": "/api/v1/watchlist/public/",
    "original": "https://api.example.com/api/v1/watchlist/public/?limit=20",
    "query": "limit=20",
    "scheme": "https"
  },
  "network": {"protocol": "http"},
  "client": {"ip": "203.0.113.9"},
  "user_agent": {"original": "Mozilla/5.0"}
}
```

## Field reference

| Field | Notes |
| --- | --- |
| `@timestamp` | UTC timestamp with milliseconds and a `Z` suffix |
| `log.level`, `log.logger`, `log.origin.*` | Level, logger name, and source location |
| `service.name`, `service.environment` | `backend` and the configured `ENVIRONMENT` |
| `event.dataset` | `backend.application` on every record |
| `host.name`, `process.*` | Hostname, PID, process and thread information |
| `http.request.id` | Request correlation ID |
| `http.request.method`, `url.path`, `client.ip`, `user_agent.original` | Available request metadata; absent values are omitted |
| `user.id` | Authenticated user once authentication has resolved |
| `url.original`, `url.query`, `url.scheme`, `http.version` | Access event URL/protocol information, with a redacted query |
| `http.response.status_code`, `http.response.body.bytes` | Numeric status and buffered body size; streaming size is omitted |
| `event.duration` | Integer **nanoseconds**, measured with a monotonic clock |
| `event.kind`, `event.category`, `event.type` | Access events use `event`, `["web"]`, `["access"]` |
| `event.outcome` | Access events use `failure` for status ≥ 400, otherwise `success` |
| `error.type`, `error.message`, `error.stack_trace` | Derived by the package when a log record carries `exc_info` |

The API emits one access event per completed `/api/` request, excluding
`/api/v1/health/` probes. Levels are `info` for status < 400, `warning` for 4xx,
and `error` for 5xx. Requests over one second also produce a separate
`Slow Request` warning. Filter on `event.type: access` for request counts and
latency dashboards to avoid counting diagnostic records twice.

`http.request.id` reuses inbound `X-Request-Id` or generates a UUID. The same ID
is returned in the response header and `meta.request_id`. Request context is
scoped to the HTTP handler; Django error records carrying their own request
are also enriched after the handler returns. Configure the proxy to forward
the ID and include it in its access logs for cross-service correlation.

Application-specific fields such as `watchlist.id`, `movie.id`,
`ai_gateway.interaction_count`, and `task.retries` are custom fields, not
standard ECS fields. Give their IDs keyword mappings and counts numeric
mappings in your index template.

## Querying

Kibana KQL — follow a request, including its diagnostic and exception records:

```kql
service.name: "backend" and http.request.id: "08a8dfd4-b6f4-41de-8dcd-82b868a2b589"
```

Production server errors:

```kql
service.environment: "prod" and event.type: "access" and http.response.status_code >= 500
```

Requests slower than 500 ms:

```kql
event.type: "access" and event.duration > 500000000
```

ES|QL latency percentiles (replace the index pattern with your deployment's):

```sql
FROM ft-transcendence-*
| WHERE service.name == "backend" and event.type == "access"
| STATS p95_ns = PERCENTILE(event.duration, 95), count = COUNT()
    BY url.path, service.environment
| EVAL p95_ms = p95_ns / 1000000.0
| SORT p95_ms DESC
```

## Logging from application code

Use ECS field names directly. The request filter supplies HTTP context; pass
the domain identifiers that the operation knows:

```python
import logging

logger = logging.getLogger("trans")

logger.info(
    "Added media to watchlist",
    extra={
        "user.id": str(user.id),
        "movie.id": str(media.id),
        "watchlist.id": str(watchlist.id),
    },
)
```

In an exception handler, use `logger.exception("Operation failed", extra=...)`
or `exc_info=True`. The package extracts exception metadata; do not supply
duplicate `error.type`, `log.level`, or `process.pid` fields. Pass durations
directly as nanoseconds, preferably using `time.perf_counter_ns()`. There is no
custom alias mapping or automatic duration-unit conversion.

## Redaction

The access middleware masks credential query parameters (including `token`,
`key`, `code`, `password`, and `access_token`) in both logged URL fields. It
does not record bodies, cookies, or authorization headers. URL paths and
exception messages are not automatically redacted; application log calls
should avoid placing credentials in their messages or extra fields.

## Notes for the devops team

The application side needs nothing further from us: the schema, the access
events, and the request correlation ID are all already in place. What follows
is what a collector must do.

- Collect **stdout** for containers. Decode the container log envelope first,
  then parse its application message as JSON. A JSON decoder is required;
  a Grok/text parser is not.
- Use the record's own `@timestamp` rather than the collector's ingest time.
- Install an ECS-compatible index template: `client.ip` as `ip`, and
  `event.duration`, `http.response.status_code`, `http.response.body.bytes`,
  `process.pid` and `process.thread.id` as `long`. Identifier fields such as
  `http.request.id` and the custom `watchlist.id` / `movie.id` belong in the
  template as `keyword`, or they will not be aggregatable.
- Collect either stdout or the file, not both, to avoid duplicate ingestion.
  Rotating files are for local use; prefer stdout with multiple worker processes.
- Command output, startup banners, console email output, and proxy logs are
  outside Python logging configuration. They are not ECS documents, so a
  collector should not fail a batch on them — route them separately or to
  quarantine.

---

# Project Structure

```txt
backend/
├── apps/
│   ├── activity/        activity feed + event types
│   ├── ai_gateway/      AI service client
│   ├── authentication/  email-link routing + the 42/Google OAuth2 endpoints;
│   │                    login/logout/reset/MFA/passkeys come from the libraries
│   │                    (adapters/ views/ services/ serializers/ tests/)
│   ├── chat/            conversations, messages, presence (Channels)
│   ├── gdpr/            personal-data export (collect, Celery task, download)
│   ├── health/          /health, /live, /ready, /detailed
│   ├── media/           movies, people, genres (TMDB-backed)
│   ├── notifications/   per-user notifications
│   ├── posts/           discussion posts, comments, votes
│   ├── preferences/     user preferences
│   ├── reactions/       reactions
│   ├── social/          follow / block
│   ├── users/           profiles (AUTH_USER_MODEL = users.User) + avatars
│   └── watchlists/      watchlists
├── core/                settings, urls, asgi, celery, renderers, exceptions,
│                        logging (ECS formatter + request context),
│                        cache.py, storage.py (object-storage helpers)
├── docker/              Dockerfile + nginx config
├── .env.example
├── docker-compose.yml
├── pyproject.toml
└── manage.py
```

Docs: `/api/v1/schema/`, `/api/v1/docs/` (Swagger) and `/api/v1/redoc/`.

---
