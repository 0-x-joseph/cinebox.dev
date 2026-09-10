---
type: configuration-and-runtime
title: Configuration and Runtime
description: How the backend boots and is configured - core/settings.py, environment variables and their divergences from .env.example and the README, database reality, Celery wiring, and the entrypoints that actually exist.
tags: [configuration, settings, environment, celery, runtime, bootstrap]
---

# Configuration and Runtime

Everything here lives in `backend/core/settings.py`,
`backend/core/celery.py`, `backend/core/asgi.py`,
`backend/core/wsgi.py`, `backend/manage.py`,
`backend/requirements.txt`, and `backend/.env.example`.
The README's setup section is authoritative for *intent* but diverges from the code in several places that will bite you;
each divergence is recorded below with its source anchor.

## Environment load order

`settings.py` does:

1. `BASE_DIR = Path(__file__).resolve().parent.parent` → the `backend/` directory. This is the root for `manage.py`,
   `db.sqlite3`, and `.env`.
2. `env = environ.Env()` then `environ.Env.read_env(BASE_DIR / ".env")`.
3. Every setting is read through `env.str`/`env.bool`/`env.list`.

`django-environ`'s `read_env` does not override variables already present in the process environment, so exporting a
variable before running `manage.py` wins over `.env`. That is the supported way to run with different settings.

Files: `backend/.env` is **not tracked** (`backend/.gitignore:103`), `backend/.env.example` is tracked and contains only
placeholders, `backend/db.sqlite3` and `backend/venv/` are likewise ignored. Never copy real values out of a local `.env`
into documentation or source.

## Variable-by-variable reconciliation

| Setting | Source | Required? | Notes |
|---|---|---|---|
| `SECRET_KEY` | `env.str("SECRET_KEY")` | yes — import fails if absent | `.env.example` ships it empty. |
| `DEBUG` | `env.bool("DEBUG", default=False)` | no | Defaults to production-safe `False`. Controls JWT access-token lifetime (below). |
| `ALLOWED_HOSTS` | `env.list("ALLOWED_HOSTS")` | yes — import fails if absent | `.env.example` ships it empty; `env.list` on an empty string yields `[]`, which rejects every host at the HTTP layer. |
| `DB_NAME`, `DB_USER`, `DB_PASSWD`, `DB_HOST`, `DB_PORT` | **not read by any code** | no | Present in `.env.example`. The only consumer is a commented-out PostgreSQL `DATABASES` block, and that block uses `env("DB_PASSWORD")` — a different name from the `DB_PASSWD` in `.env.example`. Editing these has no effect today. |
| `TMDB_API_KEY` | `env.str("TMDB_API_KEY")` | yes — import fails if absent | Consumed at import time by `media/clients.py`. |
| `TMDB_BASE_URL` | `env.str("TMDB_BASE_URL")` | yes | `.env.example` suggests `https://api.themoviedb.org/3`. |
| `AI_SERVICE_URL` | `env.str(..., default="http://127.0.0.1:8001")` | no | Base URL for every AI-service call. See the port mismatch note in [AI Service Contract](../integrations/ai-service-contract.md). |
| `AI_SERVICE_SECRET` | `env.str(..., default="dev-internal-secret-change-me")` | no | HS256 signing/verification secret shared with the AI service. The default is a dev placeholder; production must set it. |
| `CELERY_BROKER_URL` | `env.str(..., default="redis://localhost:6379/1")` | no | Read twice — see the key-aliasing note below. |

## Database reality

`DATABASES` is assigned `{}` and then immediately reassigned to a hardcoded SQLite configuration:

```python
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    },
}
```

The PostgreSQL configuration exists only as a commented-out block that reads the `DB_*` variables. The README claims
"requires PostgreSQL connection, falls back to sqlite" and lists PostgreSQL in the requirements and tech stack;
**the code has no PostgreSQL path at all**. `psycopg` and `psycopg-binary` are in `requirements.txt` but unused while
this block is commented out. Tests run against the SQLite test database, which Django creates and destroys per run.

## Celery wiring

```mermaid
flowchart TD
    CoreInit["core/__init__.py exports celery_app"] --> CeleryMod["core/celery.py Celery('ft_transcendence')"]
    CeleryMod --> CfgFrom["config_from_object django.conf:settings namespace CELERY"]
    CfgFrom --> Keys["CELERY_BROKER_URL, CELERY_RESULT_BACKEND, CELERY_TASK_TIME_LIMIT, CELERY_BEAT_SCHEDULE"]
    CeleryMod --> Autodisc["autodiscover_tasks finds ai_gateway.tasks"]
    Autodisc --> Beat["beat entry drain-ai-outbox every 10s"]
    Beat --> Drain["ai_gateway.tasks.drain_outbox"]
    Drain --> Fan["deliver_user_batch.delay per user"]
```

How the Celery app is built and what actually schedules work.

Three things to know before touching this:

1. **Key aliasing.** `CELERY_RESULT_BACKEND` is populated from `env.str("CELERY_BROKER_URL", default="redis://localhost:6379/1")`
   — the *broker* key, not a result-backend key. Setting a dedicated result backend requires editing `settings.py`;
   adding `CELERY_RESULT_BACKEND` to `.env` does nothing.
2. **The result backend is specified but never consumed.** No task result is awaited anywhere; `deliver_user_batch`
   returns a dict that only tests read (`task.run(...)`).
3. **`CELERY_BEAT_SCHEDULE` is the only thing that drives delivery.** `{"drain-ai-outbox": {"task": "ai_gateway.tasks.drain_outbox",
   "schedule": 10.0}}` fires every ten seconds. If you run a worker without `celery beat`, outbox rows accumulate
   forever with no error — see [AI Interaction Delivery](../workflows/ai-interaction-delivery.md).

`CELERY_TASK_TIME_LIMIT = 60` bounds each task; `deliver_user_batch` also declares `max_retries=MAX_ATTEMPTS` (5) and
retries with `30 * 2**retries` seconds of countdown.

## Dependency-manifest drift

`pip install -r requirements.txt` as documented in the README is **not sufficient to run the Celery worker**:

- `requirements.txt` lists neither `celery` nor `redis` (nor `kombu`/`billiard`), yet `core/celery.py` imports
  `celery.Celery`, `core/__init__.py` imports `core.celery`, and every Django process therefore imports Celery at
  startup.
- The checked-in local `backend/venv/` does have them installed (`celery 5.6.3`, `kombu 5.6.2`, `redis 8.1.0`), which is
  why the application works locally and why the gap is easy to miss.
- This also means a `manage.py` invocation in an environment built only from `requirements.txt` fails immediately: importing
  `core.settings` first executes `core/__init__.py`, which imports `core.celery`, which imports `celery`.

If you add a Celery-adjacent dependency, update `requirements.txt`; it is the only manifest in the repository.

Two further mismatches between the manifest and the code are worth knowing before you touch `requirements.txt`:

- `pillow==12.2.0` is load-bearing for a single field: `users.User.avatar` is the project's only `ImageField`, and Django's
  `fields.E210` system check fails without Pillow. Removing the entry breaks `manage.py` startup rather than merely degrading
  avatar handling — see [Users](../apps/users.md#avatar-and-file-storage).
- `psycopg==3.3.4` and `psycopg-binary==3.3.4` are installed but unreachable: `core/settings.py` hardcodes the SQLite
  `DATABASES` block, and no code configures a PostgreSQL backend with them. See [Database reality](#database-reality).

## Network, middleware, and i18n defaults

- `ROOT_URLCONF = "core.urls"`; `WSGI_APPLICATION = "core.wsgi.application"`.
- `MIDDLEWARE` is the Django default set. `SessionMiddleware` matters functionally: `activity.services.log_with_req`
  reads `request.session.session_key`, so removing it breaks activity logging.
- `AUTH_USER_MODEL = "users.User"` — the custom user is required; migrations in `users` and `activity` depend on the
  swappable user model.
- `TIME_ZONE = "UTC"`, `USE_TZ = True`, `LANGUAGE_CODE = "en-us"`. Every stored timestamp is timezone-aware UTC.
- `STATIC_URL = "static/"`; there is no `STATIC_ROOT`, no `MEDIA_ROOT`, and no `MEDIA_URL`.
- There is **no `LOGGING` configuration block**. `ai_gateway/tasks.py` emits `logger.warning`/`logger.info` for delivery
  failures and dispatch counts, but with no configuration the output format and level are Django's defaults; see
  [Operations](../reference/operations.md).

## Entrypoints and deployment surface

| Entry callable | Status |
|---|---|
| `manage.py` (`DJANGO_SETTINGS_MODULE=core.settings`) | Present and used for `migrate`, `runserver`, `test`, `createsuperuser`. |
| `core.asgi:application` | Present (`get_asgi_application()`). The README recommends `uvicorn core.asgi:application` for both development and production. |
| `core.wsgi:application` | Present and referenced by `WSGI_APPLICATION`, but no WSGI server is documented or configured by the project. |
| `core.celery:app` | Present; needs a worker process and `celery beat` for the outbox to drain. |

Two claims in `backend/README.md` that the tree does not support:

- **ASGI is not declared.** `settings.py` sets `WSGI_APPLICATION` and there is no `ASGI_APPLICATION` assignment anywhere.
  Running under Uvicorn works because the callable is given on the command line, not because Django was configured for it.
- **Docker does not exist here.** The README has a "Docker Notes" section describing port 8000 and a container startup
  command, but there is no `Dockerfile`, `docker-compose.yml`, or any container definition in the repository. Treat the
  section as aspirational until a container file lands.

## Repository root layout

| Path | What it is |
|---|---|
| `README.md` | 18-byte stub (`# ft_transcendence`). |
| `AGENTS.md`, `CLAUDE.md` | Identical OpenWiki bootstrap markers (managed block telling agents the wiki is optional context and that source/tests are authoritative). |
| `.github/workflows/openwiki-update.yml` | Scheduled/manual OpenWiki documentation refresh that opens a PR touching `openwiki`, `AGENTS.md`, `CLAUDE.md`, and its own workflow file. **No test job** — see [Testing Reference](../reference/testing.md). |
| `backend/` | The entire service. |
| `skills/`, `conversation_history/` | Tooling-supplied at wiki-generation time; not service code. The `conversation_history/` transcript covers an unrelated project. |

## Bootstrap recipe

```bash
cd backend
python -m venv venv && venv/bin/pip install -r requirements.txt
# add celery if you intend to run the worker or beat (not in requirements.txt)
cp .env.example .env    # then fill SECRET_KEY, ALLOWED_HOSTS, TMDB_API_KEY, TMDB_BASE_URL
venv/bin/python manage.py migrate
venv/bin/python manage.py runserver          # or: venv/bin/uvicorn core.asgi:application --reload
```

Worker + scheduler (separate processes, both need `CELERY_BROKER_URL` pointing at a reachable Redis):

```bash
venv/bin/celery -A core worker -l info
venv/bin/celery -A core beat -l info
```

## Validation

```bash
cd backend && venv/bin/python manage.py check          # settings and app wiring
cd backend && venv/bin/python manage.py test core      # settings-adjacent behaviour
```

To prove a settings override takes effect without touching `.env`, export it inline — this is also how the test-suite
independence from `ALLOWED_HOSTS` was verified:

```bash
cd backend && ALLOWED_HOSTS=example.com DEBUG=False venv/bin/python manage.py test users.tests.MeAPITests
```

That command passes (6 tests). Django's test environment appends `testserver` to `ALLOWED_HOSTS` itself, so a green test
run does **not** by itself prove that a deployment's `ALLOWED_HOSTS` is correct.

## Related pages

- [Backend Architecture Overview](../architecture/overview.md) — where settings sit in the composition root.
- [API Response Conventions](../architecture/api-conventions.md) — the renderer `REST_FRAMEWORK` selects.
- [AI Interaction Delivery](../workflows/ai-interaction-delivery.md) — what the Celery beat entry actually drives.
- [Operations](../reference/operations.md) — missing `LOGGING`, the SQLite-vs-Postgres gap, and data lifecycle.
