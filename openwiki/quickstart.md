---
type: quickstart
title: Quickstart - Navigating This Wiki
description: Entry point for the ft_transcendence backend wiki - what the service is, the page map, a task-routing table from intent to source files, focused tests and the narrowest validation command, plus known gaps and a deferred backlog.
tags: [quickstart, navigation, task-routing, backend, ft-transcendence]
---

# Quickstart

This wiki documents the repository at its current working tree (branch `backend`). It contains exactly one deployable
service: a **Django 6 + Django REST Framework** project rooted at `backend/`, described by its own README as the "Planet
Movie Recommendation Platform API":

- user accounts with JWT auth (`users`),
- a locally cached TMDB catalog with search/discovery (`media`),
- reviews and ratings (`reviews`),
- a follow graph with denormalised counters (`social`),
- an append-only behavioural event log (`activity`),
- recipient-scoped notifications (`notifications`),
- and an outbox + Celery pipeline plus HTTP proxy to a separate AI service (`ai_gateway`).

The repository root also holds `AGENTS.md` / `CLAUDE.md` (OpenWiki markers) and
`.github/workflows/openwiki-update.yml` (scheduled wiki refresh — **not** a test job).

Two things to read before trusting anything here:

1. **The AI service is not in this branch.** It lives on `origin/main` under `apps/ai`. Every AI-side claim in this wiki is
   provenance-labelled — see [AI Service Contract](integrations/ai-service-contract.md).
2. **Source and tests beat this wiki.** Where a page and the code disagree, the code wins; each page cites its anchors so you
   can check quickly.

## Page map

| Page | Read it when you need |
|---|---|
| [architecture/overview](architecture/overview.md) | The runtime topology, layering, installed apps, and the complete cross-app import edges. Start here. |
| [architecture/api-conventions](architecture/api-conventions.md) | The `StandardJSONRenderer` success/error envelope, what falls outside it, and the two `meta.pagination` shapes. |
| [architecture/identity-and-authorization](architecture/identity-and-authorization.md) | The three identity planes (DRF JWT, reset token, internal AI token), the per-endpoint permission matrix, and what is *not* enforced. |
| [architecture/data-model](architecture/data-model.md) | All seven models, constraints, indexes, deletion behaviour, the migration inventory, and the one pending migration drift. |
| [architecture/configuration-and-runtime](architecture/configuration-and-runtime.md) | Settings, environment variables and their divergences, database reality, Celery wiring, entrypoints, bootstrap. |
| [apps/users](apps/users.md) | Accounts, the auth endpoints, the profile surfaces, and the avatar/file-storage contract. |
| [apps/media](apps/media.md) | The `TMDBClient`, the map→validate→save cache pipeline, search/discover/trending/genres, and TMDB-shaped paging. |
| [apps/reviews](apps/reviews.md) | Review CRUD, the duplicate-review invariant, author-only edit/delete. |
| [apps/social](apps/social.md) | `Follow`, `toggle-follow`, the counter signals, and their failure modes. |
| [apps/activity](apps/activity.md) | `log_with_req`, the 19-value `EventType` catalog and which values are actually produced, the queryset helpers, the admin. |
| [apps/notifications](apps/notifications.md) | The generic-target `Notification` model, the `notify()` service, its endpoints, and the fact that nothing calls it. |
| [apps/ai-gateway](apps/ai-gateway.md) | The `Interaction` outbox, the `post_save` enqueue, the mapper table, the Celery tasks, the internal token, and the proxy/SSE relay. |
| [workflows/authentication-lifecycle](workflows/authentication-lifecycle.md) | Token issue → use → refresh → logout, and the password-reset lifecycle end to end. |
| [workflows/ai-interaction-delivery](workflows/ai-interaction-delivery.md) | The cross-system pipeline from an HTTP request to an AI-service import, with the real delivery guarantees. |
| [integrations/ai-service-contract](integrations/ai-service-contract.md) | What the backend sends, what the AI service requires, and the divergences to reconcile. |
| [reference/endpoints](reference/endpoints.md) | Every route with its auth gate, envelope applicability and pagination shape. |
| [reference/testing](reference/testing.md) | Suite map, what layer each suite proves, gaps, and the narrowest proof per change area. |
| [reference/operations](reference/operations.md) | Admin inventory, data growth and PII, observability, database and deployment reality. |

## The five concepts that explain most of this codebase

1. **Everything is one function-based view plus a renderer.** Views return DRF `Response` objects; a single global renderer
   wraps them in `{success, status_code, message, data, errors, meta}`. Only `/admin/`, the schema/docs views, and the AI
   proxy/SSE routes escape it. See [API Response Conventions](architecture/api-conventions.md).
2. **Authentication is JWT-only and permission is opt-in.** There is no `DEFAULT_PERMISSION_CLASSES`, so DRF's default is
   `AllowAny`; each protected view adds `@permission_classes([IsAuthenticated])`. That is why every `media` route is public
   while every `social` route is not. See [Identity and Authorization](architecture/identity-and-authorization.md).
3. **`activity` is the analytics write path.** Every interesting view calls `activity.services.log_with_req`, which stores a
   request-context JSON blob and a caller-supplied `properties` payload. See [activity](apps/activity.md).
4. **`ai_gateway` turns activity rows into an outbox.** A `post_save` receiver on `Activity` maps a subset of events into
   `ai_gateway.Interaction` rows, and a Celery **beat** tick every 10 s drains them in per-user batches to the AI service.
   The pipeline is at-least-once and silently drops unmappable events. See
   [AI Interaction Delivery](workflows/ai-interaction-delivery.md).
5. **The event/properties shapes are a cross-service contract.** `properties["tmdb_id"]`, `["media_type"]`,
   `["media"]`, and `["rating"]` are read by the AI mapper; renaming them breaks delivery with no error.

## Task routing

| Intent | Page | Owning files and symbols | Focused tests | Narrowest validation |
|---|---|---|---|---|
| Add or change an API endpoint | [reference/endpoints](reference/endpoints.md), the owning app page | `<app>/urls.py` + `<app>/views.py`, then `core/urls.py` for a new prefix | the app's `tests.py` | `poetry run python manage.py test <app>`, then `poetry run python manage.py spectacular --validate --file /tmp/schema.yaml` to confirm the route reached the schema |
| Change the response envelope or pagination | [api-conventions](architecture/api-conventions.md) | `core/renderers.py::StandardJSONRenderer`, `core/responses.py`, `core/exceptions.py` | `core.tests.StandardJSONRendererTests`, `core.tests.RendererResponsesIntegrationTests` | `poetry run python manage.py test core` |
| Change auth, tokens, or logout | [authentication-lifecycle](workflows/authentication-lifecycle.md), [identity-and-authorization](architecture/identity-and-authorization.md) | `users/views/auth.py`, `SIMPLE_JWT` in `core/settings.py`, `users/views/auth.py::create_reset_token` | `users.tests.TokenAPITests`, `LogoutAPITests`, `PasswordResetAPITests` | `poetry run python manage.py test users` |
| Change a model or add a field | [data-model](architecture/data-model.md) | `<app>/models.py` + a new `<app>/migrations/000N_*.py` | the app's tests, plus `makemigrations --check` | `poetry run python manage.py makemigrations --check --dry-run` |
| Change TMDB fetching, mapping, or caching | [media](apps/media.md) | `media/clients.py::TMDBClient._get`, `media/mappers.py`, `media/services.py::get_or_create_movie` / `get_or_create_tv` | `media.tests.MediaServiceTests`, `TMDBClientTests`, `MapperTests`, `MediaAPITests` | `poetry run python manage.py test media` |
| Change review rules or ownership | [reviews](apps/reviews.md) | `reviews/views.py::create_review` / `review_detail`, `reviews/serializers.py` | `reviews.tests.ReviewAPITests` | `poetry run python manage.py test reviews` |
| Change follow/unfollow or the counters | [social](apps/social.md) | `social/views.py::toggle_follow`, `social/services.py`, `social/signals.py` | `social.tests.SocialAPITests` (counter + idempotency tests) | `poetry run python manage.py test social` |
| Add an event type or change what is logged | [activity](apps/activity.md) | `activity/choices.py::EventType`, the calling view, `activity/services.py::log_with_req` | `activity.tests.ActivityServiceTest` + the caller's tests | `poetry run python manage.py test activity <app>` |
| Make an event reach the AI service | [workflows/ai-interaction-delivery](workflows/ai-interaction-delivery.md) | `ai_gateway/mappers.py::_EVENT_ACTION` + `activity_to_interaction` | `ai_gateway.tests.MapperTests`, `EnqueueSignalTests` | `poetry run python manage.py test ai_gateway` |
| Change outbox delivery, retries, or batching | [ai-gateway](apps/ai-gateway.md) | `ai_gateway/tasks.py` (`drain_outbox`, `deliver_user_batch`), `ai_gateway/client.py`, Celery settings | `ai_gateway.tests.TaskTests` | `poetry run python manage.py test ai_gateway.tests.TaskTests` |
| Change the AI proxy or chat relay | [ai-gateway](apps/ai-gateway.md), [ai-service-contract](integrations/ai-service-contract.md) | `ai_gateway/views.py`, `ai_gateway/token.py` | **none — untested** | manual: `POST /api/v1/ai/interactions` anonymously → 401 |
| Add a notification trigger | [notifications](apps/notifications.md) | `notifications/services.py::notify`, the triggering view | `notifications.tests.NotifyServiceTests` | `poetry run python manage.py test notifications` |
| Change settings or environment handling | [configuration-and-runtime](architecture/configuration-and-runtime.md) | `core/settings.py`, `backend/.env.example` | `core.tests` + `manage.py check` | `poetry run python manage.py check` |
| Investigate a stuck production behaviour | [operations](reference/operations.md) | — | — | see the ORM one-liners in that page |

## Running the service

```bash
cd backend
poetry run python manage.py migrate
poetry run python manage.py runserver                 # or: poetry run uvicorn core.asgi:application --reload
poetry run celery -A core worker -l info              # delivery worker (needs Redis; celery comes from pyproject.toml)
poetry run celery -A core beat -l info                # the 10 s drain tick — without it, nothing is delivered
```

`SECRET_KEY`, `ALLOWED_HOSTS`, `TMDB_API_KEY`, and `TMDB_BASE_URL` are required at import time; copy
`backend/.env.example` to `backend/.env` and fill them. The database is hardcoded SQLite (`backend/db.sqlite3`) — the
PostgreSQL block is commented out. Details and divergences: [Configuration and Runtime](architecture/configuration-and-runtime.md).

## Full validation

```bash
cd backend && poetry run python manage.py test          # 188 tests, ~45 s, all green at the time of writing
```

There is **no CI test job** — the only workflow regenerates this wiki. Per-module counts, what each suite actually proves,
and the gaps: [Testing Reference](reference/testing.md).

## Known gaps and traps

These are verified behaviours, not speculation, and each is documented where it matters:

- **No CORS configuration at all** (no `django-cors-headers`), so a browser frontend on another origin cannot call this API
  directly. See [Operations](reference/operations.md).
- **`X-Request-Id` is never echoed**; `meta.request_id` is always a fresh `uuid4` because the `META` key casing is wrong.
  See [API Response Conventions](architecture/api-conventions.md).
- **`notify()` has no caller**, so following someone or reviewing a title creates no notification.
  See [notifications](apps/notifications.md).
- **`like`, `dislike`, and `watchlist` are unreachable** interaction actions: the AI mapper maps them, nothing emits them.
  See [apps/ai-gateway](apps/ai-gateway.md).
- **The outbox has no operator surface** — no admin, no command, no dead-letter queue; rows saturate at 5 attempts and are
  skipped forever. See [Operations](reference/operations.md).
- **The Activity admin's search errors out** (`FieldError` from `search_fields = ["user_id", …]`).
- **The OpenAPI schema omits nine endpoints' bodies.** `social`, `notifications`, and `ai_gateway` never use
  `@extend_schema`, so `/api/v1/docs/` shows those routes with no request or response shape. See
  [Endpoint Reference](reference/endpoints.md#what-the-generated-openapi-document-actually-covers).
- **Dependencies come from `backend/pyproject.toml`** (pinned in `backend/poetry.lock`, installed via `poetry install`) — including `celery[redis]`, so the worker commands above work out of the box.
- **One pending migration drift in `social`** (related-name mismatch) — `makemigrations --check` fails.
- **`backend/docs/*.mmd`** describes an architecture that was not implemented (Redis queue name, `Review`-triggered signal,
  DLQ, `sync_ai_interactions` backfill). The fidelity table is in
  [AI Interaction Delivery](workflows/ai-interaction-delivery.md#design-docs-versus-implementation).
- **`users/views/` has no `__init__.py`** — an implicit namespace package, which works but surprises tooling.

## Backlog (deferred areas)

Nothing substantial was deferred: every app, endpoint family, model, pipeline stage, and test suite in this repository is
covered above. The items below are documented as **out of scope for this repository**, not as unwritten pages:

| Deferred area | Reason | Source anchor |
|---|---|---|
| The AI service implementation (`apps/ai`: FastAPI routes, pgvector catalog, embedders, recommenders, analytics) | Not present in this working tree. Only the boundary the backend consumes is documented, from `origin/main` evidence. | `git show origin/main:apps/ai/app/main.py`; [AI Service Contract](integrations/ai-service-contract.md) |
| The frontend / UI | No UI code exists in this repository or on `origin/main`; the product's UI is a separate deliverable. | repository root listing (no UI directory); `apps/ai/README.md` refers to a frontend team |
| `backend/.venv/` contents | Poetry-managed virtualenv, ignored by git. (The pre-Poetry `backend/venv/` it replaced was documented only as evidence for the celery/redis drift, now closed.) | `backend/.gitignore:106` |
| `backend/db.sqlite3` contents | Local git-ignored development database. | `backend/.gitignore:6` |
| Tooling directories `skills/`, `conversation_history/` | Supplied by the wiki tooling at generation time, not service code; the transcript there concerns a different project. | repository root listing |
