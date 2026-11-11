---
type: reference
title: Testing and Quality Gates
description: Commands, coverage boundaries, environment requirements, and CI mapping for the Django, FastAPI, and Next.js test suites, linting, security scans, and image scanning.
tags: [testing, ci, quality, playwright, unittest, django]
sources:
  - id: openwiki-source-12b489f03196617a8a5adcc4
    resource: repo://.github/workflows/backend.ci.yml
  - id: openwiki-source-164e2da859b5277df81c7d94
    resource: repo://.github/workflows/ci.yml
  - id: openwiki-source-de9136eb628004258137fa99
    resource: repo://apps/ai/app/core/db.py
  - id: openwiki-source-374c6a250af3012fde5a920c
    resource: repo://apps/ai/Makefile
  - id: openwiki-source-e33c8228ff5f0a50405d4d8e
    resource: repo://apps/ai/scripts/bootstrap_test_db.py
  - id: openwiki-source-6d241dbcb802a314093f99b2
    resource: repo://apps/ai/tests/test_catalog_repository.py
  - id: openwiki-source-23b1600b157c7f99ae6582bf
    resource: repo://apps/ai/tests/test_schema_initialization.py
  - id: openwiki-source-07d0639151bf78e91b37e4d4
    resource: repo://backend/apps/authentication/tests/test_auth_flows.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-160ffa31d0ab2dc7b617c27f
    resource: repo://backend/core/test_beat.py
  - id: openwiki-source-d8a64d521c25447804c1fab8
    resource: repo://backend/core/test_logging.py
  - id: openwiki-source-0d4eed42aed3da57d3a58cdd
    resource: repo://backend/core/tests.py
  - id: openwiki-source-7138f9ac9047424692a868e6
    resource: repo://backend/manage.py
  - id: openwiki-source-7656f39c014d290eb282d913
    resource: repo://front-end/docs/e2e-testing.md
  - id: openwiki-source-7f38ac314ca8826ad4d1b878
    resource: repo://front-end/package.json
  - id: openwiki-source-a52d471ee609ccbbb67c29e8
    resource: repo://front-end/playwright.config.ts
  - id: openwiki-source-1e7ef97746da9ae230113225
    resource: repo://front-end/scripts/auth-session.test.mjs
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T23:48:54.228Z
---

# Testing and Quality Gates

Tests are split by service: Django `manage.py test`, FastAPI `unittest discover`, and Next.js Node tests plus Playwright.
CI runs backend lint/security/tests, AI lint/security, a frontend lint/build, a full Compose health-and-test job, and
Trivy-scanned image publication. There is no single `make test` that covers the frontend.

Job-by-job CI detail (triggers, images, scans, cleanup) lives in
[CI, Security Gates, and Image Publishing](../devops/ci-cd.md). Behavior under test is documented in
[Backend Request Lifecycle](../backend/request-lifecycle.md), [AI Ingestion, Schema, and Seeds](../ai/ingestion-and-data.md),
and [Frontend Routing and Proxy](../frontend/routing-and-proxy.md).

## Backend (Django)

**Location:** `backend/`, 32 test modules and hundreds of test methods. Test discovery follows Django's normal
`test*.py` convention, including `apps/*/tests.py`, `apps/*/test_*.py`, and package-style `apps/*/tests/` directories.

```bash
cd backend
poetry install --with dev
poetry run python manage.py test
```

`manage.py test` overrides only the cache, channel layer, and logging in test mode (`LocMemCache`,
`InMemoryChannelLayer`, `logging.disable(CRITICAL)`). The database is whatever `DATABASES` selected: with `DB_HOST` empty
the suite runs on SQLite, while the Compose job sets `backend-db` and the suite runs on PostgreSQL. No Redis or S3 is
required for the local SQLite run.

Per-app and per-class runs:

```bash
poetry run python manage.py test apps.users
poetry run python manage.py test apps.authentication.tests.test_auth_flows
poetry run python manage.py test apps.watchlists.tests.WatchlistServiceTests
```

Coverage, as CI runs it:

```bash
poetry run coverage run manage.py test --noinput
poetry run coverage xml -o reports/coverage.xml
```

The backend suite includes cross-cutting modules: `core/tests.py` (envelope/renderer, pagination, request id),
`core/test_logging.py` (ECS fields and redaction), `core/test_cache.py`, `core/test_beat.py` (heartbeat/PID/broker checks),
and `apps/health/tests.py`. App suites generally assert pre-render `response.data`; envelope behavior is concentrated in
`core/tests.py`. Authentication tests cover MFA, passkeys, OAuth, email links, admin session, schema, and security
hardening in `apps/authentication/tests/`.

## AI service (FastAPI)

**Location:** `apps/ai/tests/`, 38 modules, 49 test classes, 289 test methods.

Docker run (bootstraps a dedicated test database first):

```bash
cd apps/ai
make test
```

This runs `scripts/bootstrap_test_db.py` with `TEST_DB_URL=postgresql://postgres:postgres@ai-db:5432/cinebox_ai_test`,
then `python -m unittest discover -s tests` in the `ai-api` container. The bootstrap creates the database if missing,
enables pgvector, and initializes the catalog, interactions, conversations, and ingest-queue schemas.

Host run:

```bash
cd apps/ai
make test-local
# or
PYTHONPATH=. python -m unittest discover -s tests
```

Host DB integration tests skip when PostgreSQL is unavailable or `TEST_DB_URL` is unset; the suite is designed to remain
useful without infrastructure. Destructive DB tests call `validate_test_database()` and refuse any database whose name
does not end in `_test`.

Coverage groups include:

| Area | Representative modules |
|---|---|
| API routes | `test_api_chat`, `test_api_recommendations`, `test_api_interactions`, `test_api_data_transfer` |
| Repositories/schema | `test_catalog_repository`, `test_conversation_repository`, `test_interaction_repository`, `test_ingest_queue`, `test_schema_initialization` |
| Recommendations/RAG | `test_hybrid_recommender`, `test_jit_recommendations`, `test_rag_retrieval_quality`, `test_llm_service` |
| Embeddings/posters | `test_embedder`, `test_poster_service`, `test_poster_embeddings` |
| Ops/security | `test_auth`, `test_rate_limiter`, `test_prometheus`, `test_telemetry`, `test_logging`, `test_ops_hardening` |
| Ingestion/seeds | `test_build_id_queue`, `test_run_ingest`, `test_ingest_catalog`, `test_download_seed` |

## Frontend (Next.js)

**Location:** `front-end/`.

| Command | What it proves |
|---|---|
| `npm run check` | `prettier --check`, ESLint with `--max-warnings=0`, and strict TypeScript (`tsc --noEmit`) |
| `npm run test:unit` | Node test runner over `scripts/*.test.mjs` (10 files: auth session, SSE, chat API, form validation, watchlist API/item, post votes, messaging socket, media ratings, collection text) |
| `npm run test:e2e:mocked` | Playwright mocked desktop + Pixel 7 projects; route interception, no backend required |
| `npm run test:e2e:live` | Playwright live desktop + mobile projects against a running backend and dedicated test account |
| `npm run test:e2e` | Both mocked and live; live tests skip without the required enablement/credentials |
| `npm run test:e2e:ui` / `:headed` / `:report` | Interactive runs and HTML report |
| `npm run build` | Production build, including route compilation |
| `npm run lint` | ESLint only |

Playwright configuration: `testDir: ./tests/e2e`, one worker, fully parallel disabled, 60-second test timeout, 15-second
expect timeout, trace on first retry, screenshot on failure. Projects: `mocked-chromium`, `mocked-mobile` (Pixel 7),
`live-chromium`, `live-mobile`. Without `E2E_EXTERNAL_SERVER=1` the config starts `npm run dev` on `TEST_BASE_URL` (default
`http://localhost:3000`).

E2E files: `tests/e2e/mocked/application.spec.ts`, `form-validation.spec.ts`, `social-login.spec.ts`,
`watchlist-completion.spec.ts`, `tests/e2e/live/application.spec.ts`, plus `support/mock-api.ts` and `support/live.ts`.
The live suite requires `E2E_REAL_BACKEND=1`, `E2E_USERNAME`, `E2E_PASSWORD`, and optional public fixture variables; missing
configuration produces explicit skips rather than passing substitutes.

Legacy standalone checks remain: 27 `scripts/*.smoke.mjs` scripts and 2 `scripts/*.live.mjs` scripts. They are not part
of `npm run test:unit` or the Playwright projects.

## Commands by environment

| Command | Requires |
|---|---|
| `cd backend && poetry run python manage.py test` | Python/Poetry only (SQLite, locmem, in-memory channels) |
| `make test` | Running Compose stack (`api` and `ai-api` containers) |
| `cd apps/ai && make test` | Docker + `ai-db` + `ai-api` image |
| `cd apps/ai && make test-local` | Host venv; DB integration tests skip without PostgreSQL |
| `cd front-end && npm run test:unit` | Node 22+ and `npm ci` |
| `cd front-end && npm run test:e2e:mocked` | Node + Playwright browser; no backend |
| `cd front-end && npm run test:e2e:live` | Frontend + backend + dedicated test account |
| `cd front-end && npm run check` | Node + dependencies |

## CI mapping

### `.github/workflows/ci.yml`

Triggers on pull requests to `main` and pushes to `main`, with concurrency cancellation.

| Job | Commands / actions | Notes |
|---|---|---|
| `secret-scan` | `actions/checkout` full history + `gitleaks/gitleaks-action@v2` | Fails on committed secrets |
| `backend-ci` | Reuses `backend.ci.yml` with `checks: all` | Lint + security + tests |
| `ai-lint` | Python 3.11, `pip install ruff`, `ruff check .` in `apps/ai` | Formatting is not checked by this job |
| `ai-security` | `bandit -r apps/ai/ -ll -x "apps/ai/tests/"`; install package + CPU Torch; `pip-audit` | Dependency audit and source scan |
| `frontend-quality` | Node 22, `npm ci`, `npm run lint`, `npm run build` | **No** `format:check`, `typecheck`, unit tests, or E2E |
| `compose-test` | Writes CI `.env` and Discord secret, `docker compose config`, builds `api`/`ai-api`, waits, health-checks both, runs Django and AI tests in containers, dumps logs on failure, `down -v` | Depends on secret-scan, backend-ci, ai-lint, ai-security, frontend-quality |
| `publish-images` | Builds API, AI, frontend, nginx images; Trivy `vuln` scan (CRITICAL, ignore-unfixed); pushes to GHCR; cleans between builds | Only `main` push or dispatch, after `compose-test` |

### `.github/workflows/backend.ci.yml`

Reusable, manually dispatchable, and scheduled nightly at 06:00. Python 3.14, Poetry 2.5.1.

| Job | Trigger | Commands |
|---|---|---|
| `backend-lint` | non-schedule; `all`/`lint` | `poetry check --lock`, `poetry install --with dev --no-root`, `ruff check .`, `ruff format --check .` |
| `backend-security` | schedule; `all`/`security` | Bandit (`-ll`, JSON report), `poetry audit --json`, artifact upload |
| `backend-tests` | non-schedule; `all`/`tests` | PostgreSQL 16 service, `manage.py check`, `makemigrations --check --dry-run`, `migrate --noinput`, `coverage run manage.py test`, coverage XML artifact |

### `.github/workflows/openwiki-update.yml`

**Not present in the current working tree.** Older documentation described a daily 08:00 workflow that ran
`openwiki code --update --print` and opened an `openwiki/update` PR. No such workflow exists now, so there is no scheduled
OpenWiki regeneration in CI. The only application workflows are `ci.yml` and `backend.ci.yml`; do not assume wiki freshness
gates a PR.

## Known coverage gaps

- CI's `frontend-quality` does not run `npm run check`, `npm run test:unit`, or Playwright, even though those commands
  exist locally. A formatting or type error outside the ESLint/build path can reach `main`.
- The AI test suite is not a standalone CI job; it runs only inside `compose-test`, after images are built and healthchecks
  pass. A fast unit-only AI run is available locally via `make test-local`.
- Backend tests run twice in the full CI path: once in `backend-ci`/`backend-tests` and again in `compose-test`.
- Live Playwright tests skip unless `E2E_REAL_BACKEND=1` and a dedicated account are configured, so they do not protect
  the default PR path.
- Legacy `scripts/*.smoke.mjs` and `*.live.mjs` scripts are outside both the unit and Playwright runners.
- `manage.py test` uses SQLite and in-memory services; behavior that depends on PostgreSQL-specific constraints,
  `select_for_update`, or Redis semantics is better exercised by the Compose job than by the local suite.

## Related pages

- [CI, Security Gates, and Image Publishing](../devops/ci-cd.md) — workflow/job detail and image scans.
- [Backend Request Lifecycle](../backend/request-lifecycle.md) — envelope/pagination behavior under test.
- [AI Ingestion, Schema, and Seeds](../ai/ingestion-and-data.md) — AI pipeline and test database bootstrap.
- [Frontend Routing and Proxy](../frontend/routing-and-proxy.md) — proxy behavior covered by unit/E2E tests.
- [Django Backend Architecture](../architecture/backend.md) — test-sensitive middleware, settings, and Celery.
- [FastAPI AI Service Architecture](../architecture/ai-service.md) — AI module layout and test boundaries.
- [Next.js Frontend Architecture](../architecture/frontend.md) — route map and frontend commands.
- [Quickstart](../quickstart.md) — first-run setup and validation.
