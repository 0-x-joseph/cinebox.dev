---
type: operations-guide
title: Operations - Admin Surface, Data Lifecycle and Runtime Observability
description: "What an operator can see and do today: the Django admin inventory, the Activity log's growth and stored PII, the write-once Media cache, the outbox's missing operator surface, Celery logging, database and deployment reality."
tags: [operations, admin, data-lifecycle, retention, observability, deployment]
---

# Operations — Admin Surface, Data Lifecycle and Runtime Observability

This page collects the concerns that are not owned by any single app: what an operator can inspect, what grows without
bound, what cannot be recovered, and what the deployment surface actually is. It exists because several of those answers
are "nothing" or "no", and a reader should not have to derive that from absence.

## Django admin inventory

`/admin/` is registered at `backend/core/urls.py` and requires a superuser
(`manage.py createsuperuser`). Verified registration state:

| Model | Registration | Detail |
|---|---|---|
| `media.Media` | bare `admin.site.register(Media)` | No `list_display`, filters, or search; opening the changelist loads every cached title. |
| `reviews.Review` | bare `admin.site.register(Review)` | Same; no way to search by author or media. |
| `social.Follow` | `FollowAdmin` | `list_display = ["follower", "following", "created_at"]`, `list_filter = ["created_at"]`, `search_fields` on both usernames, `ordering = ["-created_at"]`. |
| `activity.Activity` | `ActivityAdmin` | Read-only log view; see below. |
| `users.User` | **not registered** | `backend/users/admin.py` is an empty stub, so the project's custom user model — the model every other app references — is not manageable in the admin at all. Verified: `/admin/users/user/` returns `404`. |
| `notifications.Notification` | **not registered** | `backend/notifications/admin.py` is an empty stub, so notifications can only be inspected via the ORM. |
| `ai_gateway.Interaction` | **not registered** | The app has no `admin.py` file, so the outbox is invisible to operators (see below). Verified: `/admin/ai_gateway/` returns `404`. |

`ActivityAdmin` is the only purpose-built admin, and it is deliberately immutable:

- `readonly_fields = ["timestamp", "user_id", "event_type", "properties", "context"]`.
- `has_add_permission` returns `False`; `has_delete_permission` returns `False`.
- `list_filter = ["event_type", "timestamp"]`, and `short_props` truncates `properties` to 50 characters.

**`search_fields` is broken, and using the admin search raises an error.** It is
`search_fields = ["user_id", "properties__movie_id"]`:

- `user_id` is the foreign key's column attribute, not a field name, and Django's admin appends `__icontains` to every
  entry. Verified: loading `/admin/activity/activity/?q=550` as a superuser raises
  `FieldError: Unsupported lookup 'icontains' for ForeignKey or join on the field not permitted.`, so the Activity admin's
  search box produces an error page instead of results. The working form is `user__username` or `user__id`.
- `properties__movie_id` is a valid JSON key lookup that simply matches nothing: every producer stores `tmdb_id`
  (`media/views.py` passes `MediaSerializer.data`), `media_type`, `title`, or a serialized review. The working lookup is
  `properties__tmdb_id`.

The changelist itself (`/admin/activity/activity/`) loads normally (verified `200`); only the search path breaks.

## Data lifecycle

### The `Activity` log grows without bound and stores request PII

`log_with_req` writes one row per logged request with a `context` JSON blob containing `ip`, `user_agent`, `referrer`, and
`path`, plus the session key in `session`
(`backend/activity/services.py`). It is called from four apps, and **every `media` route is public** (no
`IsAuthenticated`), so anonymous traffic to `media/movies/<id>/`, `media/trending/`, and the media searches is logged with
an IP address attached to no user row (`user` is nullable). The movie/TV detail routes log the *entire serialized media
object* as `properties`, which also makes those rows the largest in the table.

There is **no retention, pruning, anonymization, or aggregation job**: no management command exists anywhere in the
project, and the two Celery tasks are the outbox drain and one batch delivery. The only indexes are
`(user, -timestamp)`, `(event_type, -timestamp)`, and the single-field `timestamp`/`session` indexes, so the table grows
monotonically in the same SQLite file the application reads and writes.

If you need a retention policy, the natural home is a new management command or a periodic Celery task in the `activity`
app, and it must decide what to do with the `user` FK (the row currently survives a user deletion only as a cascade
delete — `on_delete=CASCADE` means deleting a user removes their history).

### The `Media` cache is write-once

`get_or_create_movie`/`get_or_create_tv` return the cached row and never refresh it; nothing calls the mapper again for an
existing `(tmdb_id, media_type)`, no endpoint or command invalidates a row, and `Media.updated_at` is never read. A
title's `overview`, `genres`, `vote_average`, and artwork are therefore frozen at the moment of the first request. TMDB
metadata changes (and genre-list changes) will not appear until the row is deleted manually.

Deleting a `Media` row cascades to its `Review` rows (`on_delete=CASCADE`), so there is **no safe way to refresh catalog
data** through the admin or the ORM without destroying user reviews.

### The outbox is not observable or repairable

`ai_gateway.Interaction` rows in the terminal state (`delivered = False`, `attempts >= 5`) are excluded from
`drain_outbox` forever, and there is no dead-letter queue, no alert, no metric, and no admin page — see the delivery table
in [AI Interaction Delivery](../workflows/ai-interaction-delivery.md#delivery-guarantees).

The only way to inspect them today is the ORM:

```bash
cd backend
poetry run python manage.py shell -c "
from ai_gateway.models import Interaction
from django.db.models import Count
print(Interaction.objects.filter(delivered=False).values('attempts').annotate(n=Count('id')).order_by('attempts'))
"
```

Un-sticking a batch means either lowering `attempts` (they will be picked up on the next beat tick) or calling
`deliver_user_batch.delay(user_id, row_ids)` directly. Neither is exposed anywhere.

## Celery logging

`backend/core/settings.py` has a `LOGGING` block: the `trans` logger — used by the health views and middlewares —
writes JSON to `backend/logs/app.log` (rotating, 10 MB × 5 backups) and to the console; the `django` logger writes to
the file only. Levels follow `ENVIRONMENT`: `DEBUG` on dev, `INFO` on prod and stag.

The delivery tasks are **not** covered by that block: `ai_gateway.tasks` uses a module logger with no explicit
configuration, so it propagates to the root logger — inside a Celery worker that means the worker's console setup.
In practice:

- `logger.warning("AI delivery failed for user %s: %s", user_id, exc)` on every failed delivery → worker console only.
- `logger.info("Delivered %s interactions for user %s", …)` and `logger.info("Dispatched %s interactions across %s users", …)` → worker console only.
- Health and middleware records (`trans`) → persisted to `backend/logs/app.log` **and** console.

The AI service is the only party that can tell you an import actually landed; from the platform side the `delivered` flag is the only
record of success.

Because the drain is a beat task, the two operator-visible symptoms are: outbox rows accumulating with climbing
`attempts` (delivery broken — check `AI_SERVICE_URL`, the shared secret, and whether the AI service is up), and beat not
running at all (rows stay at `attempts = 0` forever).

## Database and runtime reality

| Concern | Reality |
|---|---|
| Configured database | **SQLite always.** `settings.py` sets `DATABASES = {}` and then assigns the SQLite block; the PostgreSQL block is commented out, and `DB_NAME`/`DB_USER`/`DB_PASSWD`/`DB_HOST`/`DB_PORT` are read by nobody. |
| Drivers present anyway | `psycopg` and `psycopg-binary` are in `pyproject.toml` and installed, but unused. |
| Dev database file | `backend/db.sqlite3` — present locally, git-ignored (`backend/.gitignore`), and the file the app writes to. SQLite serializes writers, so running the web server, a Celery worker, and beat against one file creates lock contention. |
| Application server | `WSGI_APPLICATION = "core.wsgi.application"` is set; **`ASGI_APPLICATION` is not**, although `core/asgi.py` exists. The README recommends `uvicorn core.asgi:application`, which works because uvicorn imports the module directly; Django's own tooling does not know about it. |
| Production server | `uvicorn` is pinned in `pyproject.toml`; **`gunicorn` is not present** although the README suggests `gunicorn -k uvicorn.workers.UvicornWorker`. |
| Containers | **No `Dockerfile`, no compose file, no Procfile, no `.dockerignore`** anywhere in the repository, despite the README's "Docker Notes" section. |
| Static files | `STATIC_URL = "static/"` is set but **`STATIC_ROOT` is not**, so `manage.py collectstatic` fails with `ImproperlyConfigured`. Admin CSS/JS therefore cannot be served by this configuration in a non-DEBUG deployment. |
| CORS | **Nothing.** No `django-cors-headers`, no CORS middleware, no `CORS_*` settings — a browser frontend on a different origin cannot call this API without a proxy. |
| CSRF / trusted origins | Default middleware only; no `CSRF_TRUSTED_ORIGINS`. JWT-bearing API calls are unaffected, but admin logins behind a proxy origin need it. |
| Rate limiting | **None.** No DRF `DEFAULT_THROTTLE_CLASSES`/`RATES`. Registration, token issuance, and password-reset requests are unlimited. |
| Health endpoint | Four unauthenticated routes under `/api/v1/health/` — `/` (static ok), `/detailed/` (DB check), `/live/` (process alive), `/ready/` (DB + migrations) — see [health](../apps/health.md). Use `ready/` for orchestrator probes. |
| Locale / timezone | `LANGUAGE_CODE = "en-us"`, `TIME_ZONE = "UTC"`, `USE_TZ = True`; `User.language` and `User.timezone` are per-user fields that no code reads. |
| Email | No email backend is configured, so the password-reset token is returned in the HTTP response instead of being sent (see [authentication lifecycle](../workflows/authentication-lifecycle.md#the-password-reset-token)). |

### `DEBUG` has two meanings

`DEBUG` (code default `False`; `.env.example` ships `FALSE`) controls Django's debug pages **and** the JWT access-token
lifetime (30 minutes when true, 5 minutes when false). Flipping it for production therefore also shortens every client's
session refresh cadence. `SECRET_KEY` and `ALLOWED_HOSTS` are both required with no defaults, so a missing `.env` fails at
import with `ImproperlyConfigured` rather than serving traffic.

### Request correlation is broken

The envelope's `meta.request_id` is the only correlation identifier the API emits, and it never reflects the caller's
`X-Request-Id` header: the renderer looks up `request.META["HTTP_X_Request_Id"]` while Django normalises headers to upper
case (`HTTP_X_REQUEST_ID`). Verified: `GET /api/v1/media/genres/` with `X-Request-Id: req-abc` still returned a generated
`uuid4`. Because nothing logs or stores `meta.request_id` either, correlating a client report with a server-side activity
row is currently done by timestamp and path. See
[API Response Conventions](../architecture/api-conventions.md#the-envelope).

## Migrations

```bash
cd backend
poetry run python manage.py migrate                    # local dev database
poetry run python manage.py makemigrations --check --dry-run   # currently reports pending work for social
```

The `social` model/migration state mismatch is described in
[Testing Reference](../reference/testing.md#there-is-no-ci-gate). It is state-only drift; do not assume the check passes in
CI, because no CI job runs it.

## Useful one-liners

```bash
cd backend
poetry run python manage.py check                      # system check, currently 0 issues
poetry run python manage.py showmigrations             # applied migration state per app
poetry run python manage.py shell                      # ORM shell for Activity/Interaction/Notification inspection
poetry run celery -A core worker -l info               # delivery worker (needs Redis + celery installed)
poetry run celery -A core beat -l info                 # the 10 s drain tick
```

## Related pages

- [Configuration and Runtime](../architecture/configuration-and-runtime.md) — settings, environment variables, and the dependency manifest drift.
- [activity](../apps/activity.md) — the model, event catalog, and admin detail behind the growth concern.
- [ai-gateway](../apps/ai-gateway.md) — the outbox and tasks behind the terminal-state concern.
- [AI Interaction Delivery](../workflows/ai-interaction-delivery.md) — the guarantees these operational gaps come from.
- [Testing Reference](../reference/testing.md) — what is and is not verified.
