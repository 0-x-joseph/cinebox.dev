# CineBox AI chat

`ChatProvider` shares conversations, drafts, and the active stream between the
chat widget and `/chat`.

## Request flow

```text
Frontend → POST /backend/api/v1/ai/chat/
Next.js proxy → POST /api/v1/ai/chat/ on Django
Django → internal AI service
AI stream → Django → Next.js → frontend
```

The frontend sends `{ message, conversation_id? }` using HttpOnly authentication
cookies and the CSRF header. Django authenticates the user, generates the internal
JWT, and forwards it as `X-Internal-Auth`. The frontend does not call the AI service
directly or create internal credentials.

SSE `conversation_id` events retain the backend conversation ID; `message` events
append each `token`; `sources` events render validated movie/TV links. Stop aborts
the browser request and stream reader. A 401 uses the shared cookie-refresh flow
and retries once.

## Local service configuration

Next.js preserves trailing slashes (`skipTrailingSlashRedirect`) so the chat POST
reaches the proxy without a 308 redirect. Django uses an asynchronous HTTP client
under Daphne and sends an SSE `error` event if AI is unreachable, rejects the
request, or returns a non-stream response.

For the separate local Docker projects, the backend Compose override attaches
`api` to `ai_default` and sets `AI_SERVICE_URL=http://ai-api:8000`. Both services
must use the same `AI_SERVICE_SECRET`; keep it in server configuration only.
Start the AI Compose project first so its external network exists. The AI
database stays on that network without publishing host port 5432, avoiding a
conflict with locally installed PostgreSQL.

The AI service also needs a working LLM provider key. A streamed reply starting
with `[MOCK] No API key provided` is its fallback, not a frontend stream failure.

## History

Opening the widget or `/chat` does not request AI history or data export. Chats
are saved in browser storage under `cinebox:chat:v1:{userId}` after `/users/me/`
identifies the signed-in user. History is specific to that account and browser.
Sign-out or account changes clear visible conversations and cancel the active
request. If browser storage is unavailable, in-memory chat remains usable.

## Swagger assets

`http://localhost:8000/api/v1/docs/` is served through nginx, which proxies
API requests to Daphne and serves collected CSS/JavaScript from the shared
staticfiles volume. The HTTPS entrypoint remains available too. The frontend
can keep `BACKEND_ORIGIN=http://127.0.0.1:8000`. Nginx disables response buffering
so AI chat tokens arrive as they are generated.

## Checks

```sh
node --test scripts/sse.test.mjs scripts/chat-api.test.mjs
TEST_BASE_URL=http://localhost:3000 node scripts/chat.smoke.mjs
```

Tests cover streaming, continuation IDs, citations, local history/reload, cookie
refresh, rate limits, cancellation, mobile layouts, and sign-out isolation. The
browser suite rejects any AI request other than the backend chat endpoint.
Actual AI generation depends on the running backend and AI service.
