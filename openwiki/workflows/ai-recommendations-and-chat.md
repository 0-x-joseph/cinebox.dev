---
type: workflow
title: AI Gateway, Recommendations, and Chat
description: End-to-end Django-to-FastAPI integration for recommendations, SSE chat, analytics, internal authentication, and the Celery interaction outbox with its retry and failure semantics.
tags: [ai, gateway, recommendations, rag, sse, outbox, celery]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-4e14da615245b5582bd80380
    resource: repo://apps/ai/app/api/routes/chat.py
  - id: openwiki-source-4340059ae3aeedb03a4cb82f
    resource: repo://apps/ai/app/api/routes/recommendations.py
  - id: openwiki-source-0c6475ac3178a8e65415807d
    resource: repo://apps/ai/app/core/auth.py
  - id: openwiki-source-965ed19aebf46dccd28be71d
    resource: repo://apps/ai/app/repositories/catalog.py
  - id: openwiki-source-cb3269de4c526cf288b13ee9
    resource: repo://apps/ai/app/repositories/interaction.py
  - id: openwiki-source-159ff82e754ea6584d77349a
    resource: repo://apps/ai/app/services/interaction_weights.py
  - id: openwiki-source-371bdd310650204a73bba336
    resource: repo://apps/ai/app/services/llm.py
  - id: openwiki-source-349ca77a4db78b695540a59e
    resource: repo://apps/ai/app/services/recommender.py
  - id: openwiki-source-374c6a250af3012fde5a920c
    resource: repo://apps/ai/Makefile
  - id: openwiki-source-f26b2c9e25825c706f8b7591
    resource: repo://apps/ai/tools/weight_calibration/README.md
  - id: openwiki-source-107abc639acd5b0493810901
    resource: repo://backend/apps/ai_gateway/client.py
  - id: openwiki-source-124b7ad60d1fd68b7e898653
    resource: repo://backend/apps/ai_gateway/mappers.py
  - id: openwiki-source-97451c3bf53ad003853b355a
    resource: repo://backend/apps/ai_gateway/services/interactions.py
  - id: openwiki-source-9aabeaee17d04a67b1c4feca
    resource: repo://backend/apps/ai_gateway/services/proxy.py
  - id: openwiki-source-177256c5bccad490249fd36b
    resource: repo://backend/apps/ai_gateway/signals.py
  - id: openwiki-source-2b84e37648dc40c7141deb6a
    resource: repo://backend/apps/ai_gateway/token.py
  - id: openwiki-source-b4f5a088702085bf2e781478
    resource: repo://backend/apps/ai_gateway/urls.py
  - id: openwiki-source-5336b6f28771ec0a92534b87
    resource: repo://backend/apps/ai_gateway/views.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-6be4859da2e407b024535dfa
    resource: repo://front-end/app/backend/%5B...path%5D/route.ts
  - id: openwiki-source-2b349ce7bf71100e6c27ef83
    resource: repo://front-end/components/chat/chat-provider.tsx
  - id: openwiki-source-633a66929cefd61c854cbe5e
    resource: repo://front-end/lib/chat-api.ts
  - id: openwiki-source-09bacaa8fca4a9e188fc2bac
    resource: repo://front-end/lib/sse.ts
  - id: openwiki-source-00b3214d059d7a24dca31843
    resource: repo://infrastructure/nginx/nginx.conf
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# AI Gateway, Recommendations, and Chat

The Django `ai_gateway` app is the only production caller of the FastAPI AI service. It authenticates the browser user,
mints a short-lived internal JWT, validates request bodies against an allowlist, forwards the call, and either returns the
upstream JSON or relays an SSE stream chunk by chunk. A separate Celery pipeline ships user behavior from the Django
`Activity` log to the AI service's `interactions` table.

The AI implementation itself (embedding models, pgvector schema, retrieval, LLM failover) is covered in
[FastAPI AI Service Architecture](../architecture/ai-service.md). This page covers the contract between the services and
the user-visible behavior.

## Gateway routes and auth

| Django route | Auth | Upstream | Notes |
|---|---|---|---|
| `POST /api/v1/ai/chat/` | Authenticated | `POST /ai/chat` | SSE relay; validates nonblank message and UUID conversation id |
| `POST /api/v1/ai/interactions/` | Authenticated | `POST /ai/interactions` | Records one interaction |
| `GET /api/v1/ai/recommend/for-you/` | Authenticated | `GET /ai/recommend/for-you` | Personalized feed |
| `POST /api/v1/ai/recommend/by-description/` | Public | `POST /ai/recommend/by-description` | Similar plot/theme |
| `POST /api/v1/ai/recommend/by-cast/` | Public | `POST /ai/recommend/by-cast` | Shared cast/crew |
| `POST /api/v1/ai/recommend/by-covers/` | Public | `POST /ai/recommend/by-covers` | 1–3 poster seeds |
| `GET /api/v1/ai/analytics/catalog/` | Authenticated | `GET /ai/analytics/catalog` | Public upstream, gated at Django |
| `GET /api/v1/ai/analytics/catalog/export/` | Authenticated | same + `format=json|csv` | Gated at Django |
| `GET /api/v1/ai/analytics/operations/` | Authenticated | `GET /ai/analytics/operations` | Gated at Django |
| `GET /api/v1/ai/analytics/overview/` | Authenticated | `GET /ai/analytics/overview` | Gated at Django |
| `GET /api/v1/ai/analytics/users/me/` | Authenticated | `GET /ai/analytics/users/me` | Personal taste profile |
| `.../<path>/` fallback | `AllowAny` at DRF | allowlisted path only | Not an open proxy; see below |

`AIProxyService.ENDPOINTS` is the real allowlist. `resolve()` rejects percent-encoded separators, backslashes, `.`/`..`
segments, empty segments, and unknown paths with `404`; it rejects the wrong HTTP method with `405`; it validates body and
query serializers before forwarding. The catch-all route exists to keep the URL shape flexible, not to proxy arbitrary AI
paths.

## Internal authentication

For any call with a user, `AIClient.headers()` calls `mint_internal_ai_token(user_id)`:

```python
# apps/ai_gateway/token.py (behavior)
payload = {"user_id": str(user_id), "iat": now, "exp": now + 60s}
jwt.encode(payload, settings.AI_SERVICE_SECRET, algorithm="HS256")
# header: X-Internal-Auth: <token>
```

The FastAPI `get_current_user_id` dependency requires `X-Internal-Auth`, verifies HS256 with the same
`AI_SERVICE_SECRET`, rejects expired/invalid tokens or missing `user_id` with `401`, and returns only the verified
`user_id`. A `user_id` in the request body or query is ignored for identity.

Public recommendation calls (`by-description`, `by-cast`, `by-covers`) are forwarded without a token, matching the AI
service's public routes. `chat`, `for-you`, `interactions`, `analytics/users/me`, and `data/export|import` require the
token. Note that the AI README documents `sub`/`iss` claims; the implementation uses `user_id`/`iat`/`exp`.

## Recommendation strategies

### Similar by description

`POST /api/v1/ai/recommend/by-description/` takes `{tmdb_id, content_type, title?, overview?, genre_ids?, poster_path?,
release_date?}`.

- If the catalog lacks the seed, Django's AI service JIT-ingests it with one TMDB metadata fetch and a text embedding.
- If the caller provides an overview of at least 20 characters, the AI service builds the query document from genres +
  overview and omits the title, which avoids lexical title bias. Otherwise it uses the stored seed embedding.
- Cosine similarity filters at a 0.45 cutoff, sorts descending, then backfills missing slots with genre-popular and
  general-popular items (`match_type: "popularity"`).
- Response `source` is `content-based`; each item carries `score`, `reason` (`Similarity: N%` or `Popular in …`), and
  `match_type`.

### Similar by cast and covers

- **By cast:** JIT-ingests the seed if needed and ensures credits exist, then ranks titles sharing directors and cast.
  Directors carry weight 3, cast weight 1, normalized by the seed's maximum; returns shared names in `reason`.
- **By covers:** accepts 1–3 distinct seeds. With a warm CLIP model it embeds the seed poster synchronously within the
  request budget; with a cold model it schedules the embedding in `BackgroundTasks` and immediately falls back to popular
  titles. `JitRateLimitMiddleware` limits these three public POST routes to 30 requests per IP per minute by default
  (`JIT_RATE_LIMIT_PER_MINUTE`), returning `429` with `Retry-After` and failing open when Redis is unavailable.

### Personalized for-you

`GET /api/v1/ai/recommend/for-you/?limit=&offset=` requires the internal token.

`HybridRecommenderService` uses explicit guardrails:

| Condition | Result |
|---|---|
| Zero positive interactions | Popular items (`source: "popular-fallback"`, `match_type: "popularity"`) |
| 1–2 positive interactions, or platform under 50 positive interactions / 5 active users | Profile-embedding content-based (`source: "content-based"`) |
| At least 3 positive interactions and a sufficient platform | Hybrid of content and item co-occurrence (`source: "hybrid"`) |

Positive weights are action-based and defined in `app/services/interaction_weights.py`: like 3, watchlist 2, view 1,
rating ≥7 → 3, rating ≥5 → 1, rating <5 → -3, dislike -3; analytics actions → 0. Seen titles are excluded from results.
The behavior weight rises from 0 at 3 interactions to a cap of 0.7 at 10, then blends content and collaborative scores.
Co-occurrence requires support from at least two distinct users. If the blended list is empty, the service falls back to
popular.

#### Offline weight calibration

`apps/ai/tools/weight_calibration/` validates the seven bucket weights on synthetic users and unseen future candidates,
comparing production, learned, and uniform policies with Recall@10 and NDCG@10. It writes datasets/artifacts under the
Git-ignored `data/weight_calibration/` directory and is not imported by the runtime. No `WeightPolicy` loader is wired in:
the heuristic above remains production, and a synthetic artifact is never promoted automatically. A future real-data
artifact must be validated and explicitly promoted before it can change scoring.

`reason` tells the user what seeded the result (`Because you liked X`, `Because you rated X 8.5`, `Because X is on your
watchlist`, `Because you viewed X`). The frontend `/foryou` page requests pages of up to 50 (default 24), advances by the
number of returned backend rows, and labels the engine from `source`.

## Conversational RAG chat

### Request and validation

`POST /api/v1/ai/chat/` requires authentication and a JSON body:

```json
{"message": "mind-bending sci-fi about dreams", "conversation_id": "optional-uuid"}
```

Django's `AIChatRequestSerializer` rejects a blank message and malforms UUIDs. It merges the validated fields into the
payload and calls `AIClient.aopen_chat` with `X-Internal-Auth` and `Accept: text/event-stream`.

### AI pipeline

1. `ChatRequest` validates `conversation_id`.
2. `RateLimiter` allows 10 messages per user per 60 seconds; excess returns `429` with `Retry-After`.
3. Load the last turns for that conversation and user.
4. `LLMService.prepare_search_expansion` resolves multi-turn context and writes a descriptive HyDE-style query; provider
   order follows `PRIMARY_LLM_PROVIDER` (Gemini then Groq, or the reverse), then raw-query fallback.
5. Embed the expanded query with `all-MiniLM-L6-v2` and call `CatalogRepository.search_by_text` with a relaxing floor
   ladder: configured floor (0.40) plus 0.45/0.40/0.35, then unfiltered, stopping once the pool reaches
   `max(CHAT_MIN_POOL, citation_cap * 2)`.
6. Detect movie vs TV intent from words like “movie/film” and “show/series”. If the typed pool is too small, search mixed
   and float the requested type to the front.
7. `LLMService.stream_rag_response` prompts the model to prefix a JSON array of citation keys (for example
   `["movie:27205"]`), parses that prefix, emits the `sources` event, then streams prose tokens. Citations are clamped to
   the turn cap (default 5, widened by an explicit count, never above `CHAT_TOP_K=30`).
8. Persist the user turn before streaming and the assistant turn after the stream completes.

If neither Gemini nor Groq has a key, the service emits a deterministic `[MOCK]` message plus the top sources. If all
providers fail, it emits the top sources and a graceful catalog fallback message. In both cases the SSE shape stays valid.

### SSE protocol

AI emits `sse_starlette` events:

```text
event: conversation_id
data: {"conversation_id":"7a9a51f8-…"}

event: sources
data: [{"tmdb_id":27205,"content_type":"movie","title":"Inception"}]

event: message
data: {"token":"Inception "}

event: message
data: {"token":"explores layered realities…"}
```

Django wraps the upstream iterator in `StreamingHttpResponse` with `Content-Type: text/event-stream`,
`Cache-Control: no-store`, and `X-Accel-Buffering: no`. Nginx disables `proxy_buffering` and `proxy_cache` for
`/api/v1/ai/`, and the Next.js proxy reasserts `cache-control: no-cache, no-transform` plus `x-accel-buffering: no` on
`text/event-stream`. This is what makes token-by-token delivery work through three hops.

`AIChatService.check_response` maps an upstream `429` (with `Retry-After`) to a gateway `429`; any non-SSE success or
other upstream error becomes a generic `502` envelope. A failure mid-stream is logged and closes the stream; the client
shows what it received. Django cleans up the HTTP client and upstream response in `_ChatStream`/`_AsyncChatStream`.

The frontend (`lib/sse.ts`, `lib/chat-api.ts`) decodes UTF-8 across chunk boundaries and handles
`conversation_id`, `sources`, `message`, and an optional `error` event. Chat history is stored in `localStorage` under a
per-user key; the UI labels it “Chats saved on this browser.” The AI service persists turns in its `conversations` table
for export/analytics, but the frontend does not fetch server-side history.

## Interaction outbox

### Enqueue

`apps.ai_gateway.signals.enqueue_ai_interaction` listens to `Activity.post_save`; only newly created, non-raw rows are
considered. `mappers.activity_to_interaction` maps a subset of event types:

| Activity event | AI action | Notes |
|---|---|---|
| `movie_view`, `tv_view` | `view` | Content type forced to movie/TV |
| `watchlist_item_added`, `watchlist_created` | `watchlist` | |
| `watchlist_item_removed`, `watchlist_deleted` | `removed_watchlist` | |
| `like`, `dislike` | `like`, `dislike` | |
| `media_rated` | `rate` | `rating` is doubled from the 1–5 preference scale to 0–10 |
| Everything else | — | Returns `None`; the event is dropped |

The mapper resolves a missing `tmdb_id`/`content_type` from `properties.media_id` (or `media`) by loading the `Media`
row. Missing user, unknown event, non-dict properties, invalid media, or missing rating produce `None`. Invalid
serializer data logs “AI interaction was invalid” and drops the row. `search_query` and review/comment/follow actions are
accepted by the AI interaction API but are **not** produced by this mapper.

A valid event creates an `Interaction` row with `delivered=False`, `attempts=0`, `available_at=now`.

### Drain and deliver

```mermaid
sequenceDiagram
    participant Beat as Celery beat (10s)
    participant Drain as drain_outbox
    participant DB as backend-db
    participant Worker as deliver_user_batch
    participant AI as ai-api
    Beat->>Drain: enqueue
    Drain->>DB: select up to 500 eligible rows FOR UPDATE
    Drain->>DB: group by user_id, set claim_token + 120s lease
    Drain->>Worker: dispatch one task per user
    Worker->>DB: claim rows (lease must still be valid)
    Worker->>AI: POST /ai/data/import?format=json
    alt success
        AI-->>Worker: 200
        Worker->>DB: delivered=True, clear lease
    else failure
        Worker->>DB: attempts+1, available_at=now+30*2^attempts, clear lease
        Worker-->>Worker: task fails (Celery retry policy applies)
    end
```

- `drain_outbox` runs every 10 seconds (`CELERY_BEAT_SCHEDULE`), selects at most 500 eligible rows
  (`delivered=False`, `attempts<5`, `available_at<=now`, claim absent or expired), groups them by `user_id`, and sets a
  random UUID claim with a 120-second lease.
- `deliver_user_batch` re-claims the rows, builds the interaction payload (`tmdb_id`, `content_type`, `action`,
  `rating_value`, `created_at`), and calls `AIClient.bulk_forward_interactions` → `POST /ai/data/import?format=json` with
  an internal JWT for that user.
- Success marks exactly the claimed rows `delivered=True` and clears the lease. The mark happens **after** the upstream
  call, so a crash between the AI commit and the Django update can re-send the batch (at-least-once).
- Failure increments `attempts`, schedules `available_at = now + 30 * 2**attempts` seconds, and clears the lease. At 5
  attempts the row never becomes eligible again. There is no dead-letter queue, admin surface, or alert for saturated
  rows; an operator must reset `attempts` manually (see [Operations and Troubleshooting](../reference/operations.md)).
- `AIClient.forward_interaction` exists but is unused; all delivery goes through the bulk import path.
- `Delivery` order is by `timestamp, pk`, but grouping by user means a user's rows are delivered in the order of the
  initial selection; per-user order is preserved within the batch.

## Analytics

`apps/ai_gateway` also proxies catalog/operations/overview analytics. They are public on the AI service but require
authentication at the Django gateway. `analytics/users/me` is protected on both sides and returns the taste profile
(persona, critic divergence, genres, rating distribution, decades, format split, temporal habits, engagement metrics).
See [AI Analytics and Data Transfer](../ai/analytics-and-data-transfer.md) for the shape and the frontend analytics page.

## Failure modes at a glance

| Failure | User sees | Operator signal |
|---|---|---|
| AI service down | Gateway `502` envelope; chat fails before SSE | `AIServiceDown` alert, nginx/api logs |
| AI provider quota/outage | Chat falls back to the other vendor, then a grounded catalog message | `llm.failed_over`, `llm.fallback_chain` logs |
| No AI keys configured | `[MOCK]` chat message plus sources | `No LLM API keys provided` warning |
| Chat rate limit | `429` with `Retry-After` | AI rate-limit log; Redis counter |
| Outbox AI import failure | No immediate user impact; recommendations lag | `AI delivery failed` warning, `attempts` rising |
| Outbox attempts reach 5 | Interaction never reaches AI | Rows with `delivered=False, attempts>=5` |
| Cold CLIP on cover seed | Popular-title fallback while embedding happens in background | `recommend.cold_model_bypass: true` |

## Related pages

- [FastAPI AI Service Architecture](../architecture/ai-service.md) — retrieval, embeddings, schema, and service internals.
- [Security and Authentication Model](../architecture/security.md) — internal JWT and gateway allowlist.
- [Notifications and Activity](notifications-and-activity.md) — the Activity events that feed the outbox.
- [API Endpoint Reference](../reference/api-endpoints.md) — full route tables.
