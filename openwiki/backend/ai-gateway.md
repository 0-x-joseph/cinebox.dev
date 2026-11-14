---
type: reference
title: AI Gateway Backend
description: Django ai_gateway internals — endpoint allowlist, serializers, internal JWT, SSE relay/cleanup, Interaction outbox, Activity mapping, drain/delivery leases, retries, and failure modes.
tags: [backend, ai-gateway, proxy, jwt, sse, outbox, celery]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-107abc639acd5b0493810901
    resource: repo://backend/apps/ai_gateway/client.py
  - id: openwiki-source-c2b6f3804df72bd944c57fe9
    resource: repo://backend/apps/ai_gateway/exceptions.py
  - id: openwiki-source-124b7ad60d1fd68b7e898653
    resource: repo://backend/apps/ai_gateway/mappers.py
  - id: openwiki-source-555ae95071efa260695b7326
    resource: repo://backend/apps/ai_gateway/models.py
  - id: openwiki-source-07640f2bf2964ae3c6e47607
    resource: repo://backend/apps/ai_gateway/services/chat.py
  - id: openwiki-source-97451c3bf53ad003853b355a
    resource: repo://backend/apps/ai_gateway/services/interactions.py
  - id: openwiki-source-9aabeaee17d04a67b1c4feca
    resource: repo://backend/apps/ai_gateway/services/proxy.py
  - id: openwiki-source-177256c5bccad490249fd36b
    resource: repo://backend/apps/ai_gateway/signals.py
  - id: openwiki-source-56a82d9aa0b2d57d6ab02bb4
    resource: repo://backend/apps/ai_gateway/test_delivery.py
  - id: openwiki-source-4c50456ce042003651a4b238
    resource: repo://backend/apps/ai_gateway/test_gateway.py
  - id: openwiki-source-2b84e37648dc40c7141deb6a
    resource: repo://backend/apps/ai_gateway/token.py
  - id: openwiki-source-b4f5a088702085bf2e781478
    resource: repo://backend/apps/ai_gateway/urls.py
  - id: openwiki-source-5336b6f28771ec0a92534b87
    resource: repo://backend/apps/ai_gateway/views.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# AI Gateway Backend

`apps.ai_gateway` is the only production caller of the FastAPI service. It exposes `/api/v1/ai/*`, authenticates the
browser user, validates an allowlisted request, mints a short-lived internal JWT, forwards to `AI_SERVICE_URL`, and
relays JSON or SSE. A separate Celery pipeline ships `Activity` rows to the AI service's `interactions` table.

## URL map and auth gates

`apps/ai_gateway/urls.py`:

| Django route | Methods | DRF auth | Upstream |
|---|---|---|---|
| `chat/` | POST | `IsAuthenticated` | `POST /ai/chat` |
| `interactions/` | POST | `IsAuthenticated` | `POST /ai/interactions` |
| `recommend/for-you/` | GET | `IsAuthenticated` | `GET /ai/recommend/for-you` |
| `recommend/by-description/` | POST | `AllowAny` | `POST /ai/recommend/by-description` |
| `recommend/by-cast/` | POST | `AllowAny` | `POST /ai/recommend/by-cast` |
| `recommend/by-covers/` | POST | `AllowAny` | `POST /ai/recommend/by-covers` |
| `analytics/catalog/` | GET | `IsAuthenticated` | `GET /ai/analytics/catalog` |
| `analytics/catalog/export/` | GET | `IsAuthenticated` | `GET /ai/analytics/catalog/export` |
| `analytics/operations/` | GET | `IsAuthenticated` | `GET /ai/analytics/operations` |
| `analytics/overview/` | GET | `IsAuthenticated` | `GET /ai/analytics/overview` |
| `analytics/users/me/` | GET | `IsAuthenticated` | `GET /ai/analytics/users/me` |
| `<path>` fallback | GET/POST/PUT/DELETE | `AllowAny` at DRF | allowlisted path only |

The fallback route is **not** an open proxy. `AIProxyService.resolve`:

- strips leading/trailing slashes,
- rejects percent-decoded changes, backslashes, empty segments, `.`/`..`, or any path not in `ENDPOINTS`, with 404,
- requires authentication for endpoints marked authenticated (returns 401 `"Authentication required for this AI endpoint"`),
- rejects the wrong method with 405 and an `Allow` header,
- returns the path plus its body/query serializers.

`ENDPOINTS` is the authoritative map:

```python
{
 "interactions": ("POST", True, ...),
 "recommend/for-you": ("GET", True, ...),
 "recommend/by-description": ("POST", False, ...),
 "recommend/by-cast": ("POST", False, ...),
 "recommend/by-covers": ("POST", False, ...),
 "analytics/catalog": ("GET", True, ...),
 "analytics/catalog/export": ("GET", True, ...),
 "analytics/operations": ("GET", True, ...),
 "analytics/overview": ("GET", True, ...),
 "analytics/users/me": ("GET", True, ...),
}
```

Note the Django-side auth gate is stricter than the AI service for catalog/operations/overview: those AI routes are
public, but Django requires a signed-in user.

## Request forwarding

`AIProxyService.proxy`:

1. Validates query serializers if defined (`limit`, `offset`, analytics filters, export format).
2. If `Content-Type` is JSON, validates the body serializer (if any) and forwards `{"json": payload}` to httpx.
3. Otherwise forwards the raw body as `{"content": request.body}`.
4. Builds query params preserving repeated keys (`request.query_params.lists()`).
5. Passes `user_id=request.user.pk` only when authenticated; `AIClient` mints the internal token.
6. Calls `httpx.Client(timeout=30.0).request(method, f"{base_url}/ai/{path}", ...)`.

`AIClient`:

- Base URL `AI_SERVICE_URL`, stripped of a trailing slash.
- `headers(user_id, content_type)` adds `X-Internal-Auth` only when `user_id` is not `None`.
- `request` uses a 30-second timeout.
- `bulk_forward_interactions` posts to `/ai/data/import?format=json` with a 30-second timeout.
- `forward_interaction` posts to `/ai/interactions` but is **unused** by the current outbox.
- `open_chat`/`aopen_chat` use 60-second clients and `Accept: text/event-stream`.

The client never forwards the browser `Authorization`/cookies; tests assert those headers are absent and the internal
token is not a forged `X-Internal-Auth` value.

## Internal token

`apps/ai_gateway/token.py`:

```python
payload = {"user_id": str(user_id), "iat": now, "exp": now + 60s}
jwt.encode(payload, settings.AI_SERVICE_SECRET, algorithm="HS256")
```

The AI service `get_current_user_id` verifies the signature/expiry and reads `user_id`. It does not accept `sub`/`iss`
despite the AI README’s older wording. Public recommendation calls are forwarded with no token.

## Response shapes

`_proxy` returns:

- up to two headers copied from upstream: `Content-Disposition` and `Retry-After`;
- upstream status and body;
- `Content-Type` from upstream (default `application/json`);
- `Cache-Control: private, no-store` when the request was authenticated.

Gateway errors are **bare JSON**, not the standard DRF envelope:

```json
{"detail": "Authentication required for this AI endpoint"}
```

This applies to `AIGatewayError` from `resolve`, upstream 4xx/5xx, and chat 429. DRF serializer validation errors
(`is_valid(raise_exception=True)`) still use `StandardJSONRenderer`. Do not assume every `/api/v1/ai/` error has
`success`/`errors`.

## Chat SSE relay

`ai_chat_relay`:

1. `AIChatRequestSerializer` validates `message` (nonblank) and `conversation_id` (UUID).
2. Merges `request.data` with validated data into the payload.
3. For an ASGI request, calls `AIChatService.aopen`; for WSGI, `AIChatService.open`.
4. Returns `StreamingHttpResponse(stream, content_type="text/event-stream")` with
   `Cache-Control: no-store` and `X-Accel-Buffering: no`.
5. Closes the upstream client/response on a `BaseException` while constructing the response.

`AIChatService.check_response`:

- Upstream 429 → `AIGatewayError("AI service rate limit exceeded.", 429, {"Retry-After": ...})`.
- Any other non-2xx → `raise_for_status()` → `AIGatewayError` 502.
- A 2xx response whose `Content-Type` is not exactly `text/event-stream` → `AIGatewayError` 502.

`_ChatStream` / `_AsyncChatStream` yield raw bytes from `iter_bytes`/`aiter_bytes`. On stream exception they log
`AI chat relay stream failed`; the generator then ends. `finally` closes both the upstream response and the httpx client.
`aclose` is idempotent, runs the close task once, and uses `asyncio.shield`; a cross-loop `close()` uses
`run_coroutine_threadsafe(..., timeout=10)`.

The relay does not emit its own error SSE event. A mid-stream failure simply ends the HTTP stream; the frontend may show
partial content or an error depending on what it received.

## Interaction outbox

`Interaction` (Django model) fields:

| Field | Purpose |
|---|---|
| `user_id` | Char(36) copy of the Django UUID, not an FK |
| `tmdb_id`, `content_type` | Target title identity |
| `action` | One of 7 outbox actions |
| `rating_value` | 0–10 for `rate` |
| `delivered` | Terminal success flag (indexed) |
| `attempts` | Retry count (max 5) |
| `available_at` | Next eligible time (indexed) |
| `claim_token`, `claimed_until`, `processing` | Lease/fencing state |
| `timestamp` | Creation order |

Outbox actions: `view`, `like`, `dislike`, `watchlist`, `rate`, `search_query`, `removed_watchlist`. The gateway’s
`AIInteractionRequestSerializer` accepts the broader 12-action AI vocabulary, but the Activity mapper only produces the
seven above.

### Enqueue

`apps/ai_gateway/signals.py` listens to `Activity.post_save` and ignores non-created/raw rows.
`mappers.activity_to_interaction`:

| Activity | Action | Details |
|---|---|---|
| `movie_view`, `tv_view` | `view` | content type forced |
| `watchlist_item_added`, `watchlist_created` | `watchlist` | |
| `watchlist_item_removed`, `watchlist_deleted` | `removed_watchlist` | |
| `like`, `dislike` | `like`, `dislike` | |
| `media_rated` | `rate` | rating doubled from 1–5 to 0–10 |
| anything else | — | dropped (`None`) |

The mapper can resolve a missing `tmdb_id`/`content_type` from `properties.media_id`/`media` by loading `Media`. Missing
user, non-dict properties, missing media, missing rating, invalid ints, or invalid serializer data drop the row. Enqueue
validation is logged as `AI interaction was invalid`.

## Drain and delivery

```mermaid
sequenceDiagram
    participant Beat as beat (10s)
    participant Drain as drain_outbox
    participant DB as backend-db
    participant Worker as deliver_user_batch
    participant AI as ai-api
    Beat->>Drain: enqueue
    Drain->>DB: select up to 500 eligible rows FOR UPDATE
    Drain->>DB: group by user, set claim_token + 120s lease
    Drain->>Worker: dispatch one task per user
    Worker->>DB: claim rows with matching token/lease
    Worker->>AI: POST /ai/data/import?format=json
    alt success
        AI-->>Worker: 200
        Worker->>DB: delivered=True, clear lease
    else failure
        Worker->>DB: attempts+1, available_at=now+30*2^attempts, clear lease
        Worker-->>Worker: raise
    end
```

Constants: `MAX_ATTEMPTS=5`, `BATCH_SIZE=500`, `CLAIM_TTL_SECONDS=120`.

`drain_outbox()`:

- `eligible(now)` = `delivered=False`, `attempts < 5`, `available_at <= now`, and claim absent or `claimed_until <= now`.
- Selects up to 500 with `select_for_update`, orders `timestamp, pk`.
- Groups rows by `user_id`; for each user creates a UUID token, updates `claim_token`, `claimed_until=now+120s`,
  `processing=False`, and schedules `deliver_user_batch.delay` on commit.
- If dispatch cannot be queued, clears the claim/lease for that user's rows and logs `AI delivery could not be queued`.

`deliver_user_batch(user_id, row_ids, claim_token)`:

- `claim()` selects the user's rows with `delivered=False`, `attempts<5`, `available_at<=now`; with a token it also
  requires `claim_token=token`, `processing=False`, `claimed_until>now`; without one it requires no active lease.
- Marks the claimed rows `processing=True`, refreshes the 120-second lease, and returns the token + rows.
- Payload: `tmdb_id`, `content_type`, `action`, `rating_value`, `created_at` formatted `%Y-%m-%d %H:%M:%S`.
- Calls `bulk_forward_interactions`; success updates only rows still owned by the same token/processing flag to
  `delivered=True`, clearing the lease.
- Failure updates each still-owned row with `attempts=F("attempts")+1`,
  `available_at=now+30*2**attempts` (using the pre-increment value), clears the lease, then raises.
- A duplicate/late job with a stale token returns `{"status":"already-delivered","count":0}`; it cannot mark another
  job's claimed row delivered. The tests explicitly cover expired-claim reassignment and late-success fencing.

After 5 attempts a row is permanently ineligible. There is no dead-letter queue, no admin page, and no alert for saturated
rows; an operator must reset `attempts`/lease fields manually. Delivery is at-least-once: if the AI import succeeds but
Django crashes before the `delivered` update, the batch can be re-sent.

## Failure behavior

| Failure | Result |
|---|---|
| Unknown/traversal AI path | 404 bare detail, upstream not called |
| Wrong HTTP method | 405 + `Allow` |
| Unauthenticated private route | 401 bare detail, upstream not called |
| Invalid body/query | DRF envelope 400, upstream not called |
| AI unreachable | 502 bare detail |
| AI 429 on chat | 429 bare detail + `Retry-After` |
| AI non-SSE success | 502 bare detail |
| Mid-stream AI failure | Stream ends; logged; no JSON envelope |
| Outbox dispatch failure | Claim cleared; retry on next drain |
| Outbox delivery failure | attempts/backoff; raise |
| attempts = 5 | Terminal, no automatic recovery |

## Tests

`test_gateway.py` covers auth gates, token claims, public calls not forwarding forged tokens, local validation,
repeated query parameters, response/status passthrough, and SSE behavior. `test_delivery.py` covers wire contracts, action
preservation, batch scoping, idempotency, lease fencing, expired claims, late success, and failure attempts.

## Related pages

- [AI Service Route Contracts](../ai/routes-and-contracts.md) — upstream contracts.
- [AI Gateway, Recommendations, and Chat](../workflows/ai-recommendations-and-chat.md) — user-facing flow.
- [Notifications and Activity Backend](notifications-and-activity.md) — Activity producers.
- [API Reference: Chat, AI Gateway, and GDPR](../reference/api-chat-ai-gdpr.md) — route table.
