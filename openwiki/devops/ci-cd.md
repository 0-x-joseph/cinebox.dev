---
type: reference
title: CI, Security Gates, and Image Publishing
description: GitHub Actions workflows, triggers, job commands, Compose integration tests, Trivy scans, GHCR publishing, permissions, and known coverage gaps.
tags: [devops, ci, github-actions, security, trivy, ghcr]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-12b489f03196617a8a5adcc4
    resource: repo://.github/workflows/backend.ci.yml
  - id: openwiki-source-164e2da859b5277df81c7d94
    resource: repo://.github/workflows/ci.yml
  - id: openwiki-source-070c6307b3860e1806baf566
    resource: repo://backend/pyproject.toml
  - id: openwiki-source-115e267c60604e6c1c26de12
    resource: repo://backend/scripts/test-backend.sh
  - id: openwiki-source-7f38ac314ca8826ad4d1b878
    resource: repo://front-end/package.json
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# CI, Security Gates, and Image Publishing

The current working tree contains two application workflows: `.github/workflows/ci.yml` (top-level CI) and
`.github/workflows/backend.ci.yml` (reusable backend checks). The previously generated `openwiki-update.yml` is **not
present**, so there is no scheduled OpenWiki workflow in this tree.

## Workflow map

| Workflow | Triggers | Purpose |
|---|---|---|
| `ci.yml` | PR to `main`, push to `main` | Secret scan, backend CI, AI lint/security, frontend lint/build, Compose integration, GHCR publish |
| `backend.ci.yml` | `workflow_call`, `workflow_dispatch`, nightly 06:00 | Backend lint, security, tests/migrations |
| `openwiki-update.yml` | absent | Would regenerate the wiki and open a PR; not in this tree |

`ci.yml` declares `permissions: contents: read, pull-requests: read` and concurrency `ci-<workflow>-<ref>` with
`cancel-in-progress: true`.

## `ci.yml` jobs

### `secret-scan`

- `actions/checkout@v4` with `fetch-depth: 0`.
- `gitleaks/gitleaks-action@v2` with `GITHUB_TOKEN`.
- Fails on committed secrets across full history.

### `backend-ci`

Calls the reusable backend workflow with `checks: all`. See below.

### `ai-lint`

- Python 3.11, pip cache.
- `pip install ruff`.
- Working directory `apps/ai`, `ruff check .`.

It checks lint only; AI formatting is not checked in this job.

### `ai-security`

- Python 3.11.
- Installs `setuptools>=83`, `bandit`, `pip-audit`.
- `bandit -r apps/ai/ -ll -x "apps/ai/tests/"`.
- Installs CPU Torch and the AI package, then `pip-audit`.

### `frontend-quality`

- Node 22 with npm cache keyed by `front-end/package-lock.json`.
- `npm ci` in `front-end`.
- `npm run lint`.
- `npm run build`.

It does **not** run `npm run check` (format/typecheck), unit tests, or Playwright.

### `compose-test`

Needs `secret-scan`, `backend-ci`, `ai-lint`, `ai-security`, `frontend-quality`. Steps:

1. Write a CI `.env` with non-production values for Django, AI, S3, Grafana, and Elasticsearch.
2. Write `.secrets/discord_webhook_url` containing a CI-only webhook.
3. `docker compose config` validation.
4. `docker compose build api ai-api`.
5. `timeout 8m docker compose up -d --wait api ai-api`.
6. `docker compose ps -a`.
7. Health checks:
   - `api`: `urlopen('http://127.0.0.1:8000/api/v1/health/ready/') == 200`.
   - `ai-api`: `urlopen('http://127.0.0.1:8000/health/ready') == 200`.
8. `docker compose exec -T api python manage.py test`.
9. `docker compose exec -T ai-api python -m unittest discover -s tests`.
10. On failure, `docker compose logs --tail=200`.
11. Always `docker compose down -v`.

This is the only job that runs the AI tests and the backend suite inside the real Compose network/PostgreSQL.

### `publish-images`

Runs only on `main` pushes or `workflow_dispatch`, after `compose-test`. Permissions: `contents: read`, `packages: write`.
Uses `docker/setup-buildx-action@v3`, `docker/login-action@v3` to GHCR, and `docker/build-push-action@v6` with
`load: true, push: false` for each image, then scans with `aquasecurity/trivy-action@v0.36.0` and pushes on success.

| Image | Scan | Tag |
|---|---|---|
| `cinebox-api` | Trivy image, `vuln-type=os,library`, severity CRITICAL, `ignore-unfixed: true`, exit-code 1 | `ghcr.io/<owner>/cinebox-api:<sha>` |
| `cinebox-ai` | Trivy **fs** scan of `./apps/ai` (CRITICAL), then image build | `ghcr.io/<owner>/cinebox-ai:<sha>` |
| `cinebox-frontend` | Trivy image | `ghcr.io/<owner>/cinebox-frontend:<sha>` |
| `cinebox-nginx` | Trivy image | `ghcr.io/<owner>/cinebox-nginx:<sha>` |

Between images the workflow removes the local image, prunes buildx/buildkit caches, and prints `df -h`/`docker system df` to
avoid runner disk exhaustion. The AI build has an extra disk check before push. Images are built sequentially, not in a
matrix.

## `backend.ci.yml`

Permissions: `contents: read`. Environment: `POETRY_NO_INTERACTION=1`, `POETRY_VIRTUALENVS_IN_PROJECT=true`; default
working directory `backend`.

| Job | Condition | Steps |
|---|---|---|
| `backend-lint` | not schedule; `checks` all/lint | Python 3.14, `pipx install poetry==2.5.1`, `poetry check --lock`, `poetry install --with dev --no-root`, `ruff check .`, `ruff format --check .` |
| `backend-security` | schedule; all/security | install Poetry, `poetry check --lock`, install dev, Bandit `-c pyproject.toml -r apps core manage.py -ll -f json -o reports/bandit.json`, `poetry run poetry audit --json > reports/dependency-audit.json`, upload `backend-security` artifact (14 days) |
| `backend-tests` | not schedule; all/tests | Python 3.14, Poetry install, `TEST_CHECKS=1 TEST_COVERAGE=1 bash scripts/test-backend.sh --parallel 8`, `coverage combine`, `coverage xml -o reports/coverage.xml`, upload `backend-coverage` artifact (14 days) |

The test job no longer declares a PostgreSQL service or a workflow-level env block. `scripts/test-backend.sh` starts its
own disposable PostgreSQL 16 and Redis 7 containers on random loopback ports using host networking, labels them for
cleanup, and removes the containers/volumes on exit (including `--keepdb`). It requires Linux, Bash, Docker, `ss`,
`setsid`, and GNU coreutils.

`TEST_CHECKS=1` runs `manage.py check`, `makemigrations --check --dry-run`, and `migrate --noinput` before the suite.
`TEST_COVERAGE=1` erases old coverage data and collects parallel data files. All arguments are forwarded to
`manage.py test --noinput`; CI passes `--parallel 8`. The workflow then runs `coverage combine` before generating the XML
report. `tblib` is a dev dependency so parallel worker tracebacks stay readable.

Nightly schedule `0 6 * * *` runs only `backend-security` (the job conditions exclude lint/tests on scheduled events).

## Pinned actions and versions

Most actions in `ci.yml` are pinned to major/patch tags (`checkout@v4`, `setup-python@v5`, `setup-node@v4`,
`build-push-action@v6`, `trivy-action@v0.36.0`, `gitleaks-action@v2`), not commit SHAs. The absent OpenWiki workflow
previously used commit SHAs for checkout/setup/create-pull-request; that pattern is not present here.

Tool versions:

| Tool | Version |
|---|---|
| Backend Python | 3.14 |
| Backend Poetry | 2.5.1 (CI), 2.4.1 (Dockerfile) |
| AI Python | 3.11 |
| Frontend Node | 22 |
| Ruff | latest installed by pip in AI job; backend uses pinned dev dep |
| Trivy action | v0.36.0 |
| Test databases | disposable `postgres:16-alpine` + `redis:7-alpine` containers per backend test run |

## Local equivalents

```bash
# Backend
cd backend
poetry install --with dev
poetry run ruff check .
poetry run ruff format --check .
poetry run bandit -c pyproject.toml -r apps core manage.py -ll
poetry run poetry audit
TEST_CHECKS=1 TEST_COVERAGE=1 bash scripts/test-backend.sh --parallel 8
poetry run coverage combine
poetry run coverage xml -o reports/coverage.xml

# AI
cd apps/ai
ruff check .
bandit -r apps/ai/ -ll -x apps/ai/tests/
pip-audit
make test

# Frontend
cd front-end
npm ci
npm run lint
npm run build
npm run check          # CI does not run this
npm run test:unit      # CI does not run this
npm run test:e2e:mocked
```

## Known gaps

- CI does not run frontend `format:check`, `typecheck`, unit tests, or Playwright.
- AI tests run only in `compose-test`; there is no standalone AI unit-test job.
- Backend tests run twice in the full CI path (`backend-ci` and `compose-test`).
- Live Playwright tests require explicit enablement/credentials and are not part of the PR path.
- `secret-scan` runs on PR/push but not on the nightly backend schedule.
- There is no OpenWiki update workflow in this tree, despite references in older docs/plans.
- Image scans gate only CRITICAL vulnerabilities and ignore unfixed findings; they are not a full SBOM/policy gate.
- Compose test writes a CI `.env` inline; it does not exercise real S3/OAuth/email/AI provider integrations.

## Related pages

- [Testing and Quality Gates](../reference/testing.md) — test commands and coverage boundaries.
- [Deployment and Infrastructure](../architecture/infrastructure.md) — service topology.
- [Compose Topology and Startup](compose-topology.md) — what Compose test actually starts.
- [Runbooks, Backup, and Recovery](runbooks-and-backup.md) — recovery after a failed deploy.
