---
type: integration-contract
title: AI Service Contract - What the Backend Sends and What the AI Service Expects
description: Provenance-labelled integration contract between the Django ai_gateway app and the FastAPI AI service, separating what is verifiable in this working tree from what was read out of the origin/main apps/ai tree.
tags: [integration, ai-service, contract, http, jwt, provenance]
---

# AI Service Contract — What the Backend Sends and What the AI Service Expects

`ai_gateway` talks to a **separate FastAPI service** over HTTP. This page is the boundary reference: the routes the
backend calls, the identity header it mints, the payload shapes it sends, and what the AI side requires.

## Provenance — read this first

The AI service is **not present in this working tree**. The checked-out branch (`backend`) contains only the Django
project; `apps/ai` exists on `origin/main` in this same repository. Nothing on this page can be executed locally against
the AI service, and the browser-visible state of any branch can change.

Every statement below is labelled:

- **Verified here** — read out of files in this working tree (and, where marked, executed).
- **From `origin/main`** — read out of the `apps/ai` tree with an explicit `git show` command, which is quoted so the
  claim can be re-checked or falsified.

Anything not carrying one of those labels is an inference and is marked as such.

## Verified here: what the backend sends

| Fact | Source |
|---|---|
| Base URL is `settings.AI_SERVICE_URL`, default `http://127.0.0.1:8001` | `core/settings.py` |
| Shared secret is `settings.AI_SERVICE_SECRET`, default `dev-internal-secret-change-me` | `core/settings.py` |
| Batch delivery: `POST {AI_SERVICE_URL}/ai/data/import?format=json`, 30 s timeout, body `{"user_id": str(id), "interactions": [...], "conversations": []}` | `ai_gateway/client.py` `bulk_forward_interactions` |
| Single delivery (dead code): `POST {AI_SERVICE_URL}/ai/interactions`, 10 s timeout, body `{"tmdb_id": int, "content_type", "action", "rating_value"}` | `ai_gateway/client.py` `forward_interaction` |
| Chat: `POST {AI_SERVICE_URL}/ai/chat` streamed with `httpx.Client(timeout=60.0)`, upstream bytes relayed verbatim | `ai_gateway/views.py` `ai_chat_relay` |
| Proxy: `{request.method} {AI_SERVICE_URL}/ai/{path.strip("/")}` with `params=request.GET`, `content=request.body`, 30 s timeout | `ai_gateway/views.py` `ai_proxy_view` |
| Header on every call: `X-Internal-Auth: <HS256 JWT>` plus `Content-Type: application/json` | `ai_gateway/token.py`, `ai_gateway/client.py` `_headers` |
| Token claims: `user_id` (string), `iat`, `exp`; lifetime 60 s; algorithm HS256; secret `AI_SERVICE_SECRET` (verified by decoding a minted token) | `ai_gateway/token.py` |
| Interaction payload fields sent per row: `tmdb_id`, `content_type`, `action`, `rating_value`, `created_at` as `"%Y-%m-%d %H:%M:%S"` | `ai_gateway/tasks.py` `deliver_user_batch` |
| Proxy enforces identity locally for paths starting with `interactions`, `recommend/for-you`, `data/export`, `data/import`; other paths are forwarded anonymously when the caller is unauthenticated (verified: `POST /api/v1/ai/interactions` with no credentials returns the proxy's `401`) | `ai_gateway/views.py` |

The binding constraint stated in the client's own docstring: **a batch must belong to a single user**, because the import
endpoint overrides each record's `user_id` with the identity from the token, which is why the delivery task mints one
per-user token per call.

## From `origin/main`: what the AI service requires

Read with `git show origin/main:apps/ai/<path>`. Repository root for all paths below is `apps/ai/`.

| Fact | Command used |
|---|---|
| The token is verified server-side: `get_current_user_id` reads the `X-Internal-Auth` header, decodes it with `settings.ai_service_secret` and `algorithms=["HS256"]`, rejects missing/expired/invalid tokens with `401`, and stores the value on `request.state.user_id` | `git show origin/main:apps/ai/app/core/auth.py` |
| A helper `create_internal_token(user_id, secret, expires_in_seconds=60, extra_claims=None)` mints the same claim set the backend mints (`user_id`, `iat`, `exp`) — the two implementations are symmetric | `git show origin/main:apps/ai/app/core/auth.py` |
| Route prefixes: `/ai/chat`, `/ai/interactions`, `/ai/data`, `/ai/recommend`, `/ai/analytics`, plus a health router; the app also serves `GET /` returning the service name and status | `git show origin/main:apps/ai/app/main.py`, `.../app/api/routes/*.py` |
| Routes that require the internal token: `POST /ai/chat`, `POST /ai/interactions`, `GET /ai/data/export`, `POST /ai/data/import`, `GET /ai/recommend/for-you` | `git show origin/main:apps/ai/app/api/routes/{chat,interactions,data_transfer,recommendations}.py` |
| Routes that do **not** depend on the token: `POST /ai/recommend/by-description`, `/by-cast`, `/by-covers`, and `GET /ai/analytics/catalog`, `/catalog/export`, `/operations`, `/overview` | same, grepped for `get_current_user_id` |
| `POST /ai/data/import` accepts `format` as a query parameter (`json`, `csv`, `xml`), takes the raw body, and returns `{"status", "imported_interactions", "imported_conversations"}`; identity comes from the token, so the body's `user_id` is overridden | `git show origin/main:apps/ai/app/api/routes/data_transfer.py` |
| `POST /ai/interactions` validates `tmdb_id > 0`, `content_type` in `movie`/`tv`, `action` in `view`/`like`/`dislike`/`watchlist`/`rate`, `rating_value` between 0 and 10, and enforces *"rating_value is required when action is 'rate'"* / *"rating_value is only allowed when action is not 'rate'"* — the same two rules `InteractionSerializer` enforces, so the platform's validated payload cannot be rejected on shape | `git show origin/main:apps/ai/app/api/routes/interactions.py` |
| `POST /ai/chat` is served by `sse-starlette`'s `EventSourceResponse` and takes `{"message", "conversation_id"}` with an optional `user_id` that is explicitly ignored in favour of the token identity | `git show origin/main:apps/ai/app/api/routes/chat.py` |
| Configuration keys: `AI_SERVICE_SECRET`, `DATABASE_URL`, `REDIS_URL`, `TMDB_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `PRIMARY_LLM_PROVIDER` | `git show origin/main:apps/ai/.env.example` |
| The AI service documents its own storage as PostgreSQL with pgvector, uses Redis for chat rate limiting (fail-open), and starts only PostgreSQL and Redis through `docker-compose.yml` | `git show origin/main:apps/ai/README.md` |

## Divergences and a reconciliation checklist

| Divergence | Detail |
|---|---|
| **Port** | The backend's `AI_SERVICE_URL` default is `http://127.0.0.1:8001`; the AI service's own README uses `http://127.0.0.1:8000` in every example. Nothing in either tree pins the port, so this is an environment convention to confirm before running both locally. Set `AI_SERVICE_URL` explicitly rather than relying on the default. |
| **Shared secret** | The backend defaults to the placeholder `dev-internal-secret-change-me` while the AI side's example file ships an empty placeholder. A mismatch produces `401` from every token-protected route with the error `Invalid internal authentication token` — the first thing to check when delivery fails silently in the outbox. |
| **Identity model** | The AI README's integration section still describes verified identity as a release blocker and asks for *either* a trusted header *or* a self-verified token. `app/core/auth.py` on `origin/main` implements the self-verified-token option, and the backend implements the matching producer, so the negotiated mechanism is the `X-Internal-Auth` JWT. Treat the README paragraph as superseded but not yet rewritten. |
| **Unauthenticated routes** | Recommendation-by-description/cast/covers and all analytics routes need no identity upstream, and the backend proxy forwards them anonymously. If those routes should be protected, the change belongs in the AI service; adding prefixes to `ai_proxy_view`'s list would only change the failure from upstream `401` to a local one. |
| **`format=json` only** | The backend only ever calls the JSON import path, although the AI route also accepts `csv` and `xml`. |

## What is not verified

- The AI service's database schema, ingestion jobs, embedding models, rate limits, and LLM provider fallback behaviour are
  outside this wiki's scope; only the HTTP surface the backend touches was inspected.
- No live request was made from the backend to an AI service during this documentation run, so the end-to-end handshake is
  inferred from symmetric implementations on both sides rather than observed.
- `apps/ai` was read at `origin/main` as of this run; the branch can move.

## Validation available today

There is no cross-service integration test. The closest checks are:

```bash
cd backend
poetry run python manage.py test ai_gateway.tests.TaskTests     # asserts the exact payload sent to /ai/data/import
poetry run python manage.py test ai_gateway                     # mapper, serializer, signal, tasks
```

`TaskTests` patches `bulk_forward_interactions`, so it pins the payload shape but not the handshake. To verify the
handshake locally, start both services with a shared `AI_SERVICE_SECRET`, reach a `view` or `rate` event, and watch the
outbox row's `delivered` flag: a `401` upstream leaves the row undelivered with `attempts` climbing.

## Related pages

- [ai-gateway](../apps/ai-gateway.md) — the producer side: outbox, tasks, proxy, token.
- [ai-interaction-delivery](../workflows/ai-interaction-delivery.md) — the pipeline and its delivery guarantees.
- [Configuration and Runtime](../architecture/configuration-and-runtime.md) — `AI_SERVICE_URL`, `AI_SERVICE_SECRET`, and the Celery settings.
- [Identity and Authorization](../architecture/identity-and-authorization.md#the-three-identity-planes) — the internal token plane in context.
