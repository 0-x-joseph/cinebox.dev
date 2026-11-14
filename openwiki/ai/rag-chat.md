---
type: reference
title: AI RAG Chat Pipeline
description: Query expansion, history, embedding retrieval, the similarity-floor ladder, media intent, citation parsing/caps, provider failover, SSE generation, persistence, and fallback behavior for /ai/chat.
tags: [ai, rag, chat, llm, sse, retrieval, gemini, groq]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-4e14da615245b5582bd80380
    resource: repo://apps/ai/app/api/routes/chat.py
  - id: openwiki-source-965ed19aebf46dccd28be71d
    resource: repo://apps/ai/app/repositories/catalog.py
  - id: openwiki-source-d23f67ee097f805ad846c47e
    resource: repo://apps/ai/app/repositories/conversation.py
  - id: openwiki-source-371bdd310650204a73bba336
    resource: repo://apps/ai/app/services/llm.py
  - id: openwiki-source-3303c847a0d517a89b9b12d4
    resource: repo://apps/ai/app/services/rate_limiter.py
  - id: openwiki-source-61ab4ba56ce6a87a90c1548b
    resource: repo://apps/ai/tests/test_rag_retrieval_quality.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# AI RAG Chat Pipeline

`POST /ai/chat` is a streaming RAG endpoint. It expands the user's request, embeds it, retrieves a candidate pool from
pgvector, asks an LLM to cite a bounded subset, and streams the cited sources plus prose as Server-Sent Events. The route
persists both turns in the `conversations` table, but only for the verified internal user.

## Request and validation

The FastAPI model `ChatRequest` accepts:

| Field | Validation | Notes |
|---|---|---|
| `user_id` | optional string | Ignored for identity; the verified internal token wins |
| `message` | required, min length 1 | Route also rejects whitespace-only messages with 400 |
| `conversation_id` | optional string | Must parse as UUID after stripping; blank becomes `None` |

Authentication is `X-Internal-Auth` (HS256, `user_id`, 60-second TTL). The route then enforces a per-user fixed-window
rate limit of **10 requests per 60 seconds** through `RateLimiter.check_rate_limit`. On rejection it raises 429 with
`Retry-After` set to the remaining TTL. If Redis is unavailable the limiter fails open and increments the telemetry bypass
counter.

## Turn flow

```mermaid
sequenceDiagram
    participant C as Client
    participant R as /ai/chat
    participant RL as RateLimiter
    participant CR as ConversationRepository
    participant L as LLMService
    participant E as CatalogEmbedder
    participant DB as pgvector
    C->>R: POST {message, conversation_id?}
    R->>RL: 10/min per user
    R->>CR: get_history(conversation_id, user_id) last 10
    R->>L: prepare_search_expansion(message, history)
    L-->>R: descriptive search paragraph (or raw query)
    R->>E: embed expanded query (384-d)
    R->>DB: search_by_text(top_k, floor, content_type)
    DB-->>R: candidates
    R->>CR: add user message
    R->>L: stream_rag_response(message, candidates, history, cap)
    L-->>R: sources event + message tokens
    R-->>C: SSE conversation_id, sources, message...
    R->>CR: add assistant message after stream
```

### History

`ConversationRepository.get_history(conversation_id, user_id, limit=10)` selects the user's last 10 turns in reverse
chronological order and re-sorts them ascending. The route passes that list to both the expansion and RAG prompts; the LLM
service only includes the last **4** turns in each prompt (`history[-4:]`). History is scoped by both conversation id and
user id, so a colliding UUID cannot read another user's turns.

### Query expansion (HyDE)

`LLMService.prepare_search_expansion` uses `EXPANSION_PROMPT_TEMPLATE` and one non-streaming call at temperature 0. The
prompt tells the model to:

- expand short keywords into a 1–2 sentence plot/thematic synopsis,
- resolve references to prior turns (“what about something shorter?”, “who directed it?”),
- translate constraints like “shorter”, “darker”, “funny”, “animated” into narrative/genre descriptors,
- output only the descriptive paragraph.

Provider order follows `PRIMARY_LLM_PROVIDER`: Gemini then Groq, or Groq then Gemini. If every provider fails, the raw
user message is used. The expanded query is embedded with the same `all-MiniLM-L6-v2` model used for catalog documents.

### Retrieval

`CatalogRepository.search_by_text(query_embedding, limit=CHAT_TOP_K, min_similarity=floor, content_type=intent)` runs:

```sql
SELECT tmdb_id, content_type, title, poster_path, text_document,
       1 - (text_embedding <=> %s::vector) AS score
FROM catalog_items
WHERE text_embedding IS NOT NULL
  [AND content_type = %s]
  [AND 1 - (text_embedding <=> %s::vector) >= %s]
ORDER BY text_embedding <=> %s::vector
LIMIT %s
```

The result is re-sorted by score descending in Python. `CHAT_TOP_K` defaults to 30.

#### Similarity-floor ladder

Starting from the configured `CHAT_MIN_SIMILARITY` (default 0.40), the route tries floors strictest-first:

```text
{configured, 0.45, 0.40, 0.35} sorted descending, then None (unfiltered)
```

With the default, that is `0.45 -> 0.40 -> 0.35 -> unfiltered`. It stops as soon as the candidate count reaches:

```python
min_pool = max(CHAT_MIN_POOL, citation_cap * 2)
```

`CHAT_MIN_POOL` defaults to 10. If a floor returns fewer than `min_pool`, the next floor is attempted; the unfiltered
search is always last. The chosen floor, pool-before/after counts, intent, and fallback flag are logged in
`Chat retrieval resolved`.

#### Media intent

`detect_media_intent` looks for movie/film words versus TV/show/series words:

- movie words only → `movie`
- TV words only → `tv`
- both or neither → `None`

The typed search runs first. If it returns fewer than `min_pool`, the route performs a mixed search and
`partition_by_intent` floats the requested type to the front, backfilling with the other type, capped at `CHAT_TOP_K`.
`retrieval.fallback_used` records this path.

#### Citation cap

`resolve_citation_cap(message, config)`:

- Defaults to `CHAT_MAX_CITATIONS` (5).
- If the message contains a media noun (`movie(s)`, `film(s)`, `title(s)`, `show(s)`, `series`, `suggestion(s)`,
  `recommendation(s)`) and a 1–2 digit number, the requested number replaces the default.
- The result is `min(max(default, requested), CHAT_TOP_K)`, so asking for 2 still permits 5, asking for 10 permits 10, and
  asking for 99 caps at 30.
- `min_pool` is recomputed from this cap before retrieval.

## LLM generation and citations

### Prompt contract

`stream_rag_response` builds a prompt with:

- a system-style preamble (“answer strictly from the catalog context”, “never call the list exhaustive”),
- an instruction to output **only a JSON array of citation keys on the first line**, e.g. `["movie:27205", "tv:1399"]`,
- at most `max_citations` entries,
- the retrieved context as `- <title> (citation_key: <type>:<tmdb_id>): <text_document or title>`,
- the last 4 history turns,
- the raw user question.

The model is asked to cite only context titles and to state clearly when the context has no answer rather than inventing.

### Streaming parse

`_parse_and_yield_stream` consumes provider tokens and:

1. Buffers until it finds `[` and its matching `]`.
2. Parses the array. String entries must match a `"<content_type>:<tmdb_id>"` context key. Integer entries are accepted
   only when that TMDB id maps to exactly one context item.
3. Deduplicates while preserving order.
4. Emits a `sources` event with public `tmdb_id`, `content_type`, and `title` fields, hard-truncated to the cap.
5. Emits any remaining text after `]` as `message` token events, then streams subsequent tokens directly.
6. If no closing `]` appears within 300 buffered characters or a blank line, it emits up to `max_citations` context sources
   and then the buffered text as a message token.
7. If the provider stream ends before a citation prefix, it emits the top context sources and any remaining buffer.

The hard cap is enforced even if the model emits more citations. Unknown citations are silently ignored.

### SSE events

The FastAPI route uses `sse_starlette.EventSourceResponse`:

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

The route emits `conversation_id` first, then the LLM service’s `sources`/`message` events. It does not emit a `done`
event; the stream simply ends. The frontend treats `[DONE]`/`event: done` defensively but the backend does not produce
them.

## Providers and failover

`LLMService` config:

| Provider | Model | Temperature | Notes |
|---|---|---|---|
| Gemini primary | `gemini-3.6-flash` | 0 expansion / 0.3 RAG | `generate_content` or `generate_content_stream` |
| Gemini fallback | `gemini-3.5-flash-lite` | same | Tried if primary fails |
| Groq | `openai/gpt-oss-120b` | same | Secondary vendor; `max_tokens=300` for expansion |

Gemini attempts each model twice with a 0.5 s base delay that grows 1.5× plus 0.1–0.2 s jitter. A `429` /
`RESOURCE_EXHAUSTED` breaks immediately to the fallback model or next vendor. A server-provided retry delay is used only
when it is ≤2 s.

`stream_rag_response` tries providers in order and tracks `llm.fallback_chain`. If a provider streams any token, the turn
is considered served and logged with `llm.provider`, `llm.model`, `llm.failed_over`, time-to-first-token, and total
milliseconds. If no provider produces any token:

- **No API keys at all** (`gemini_client` and `groq_client` both absent): emits top sources plus the exact token
  `[MOCK] No API key provided. Matching titles are shown above.`
- **Providers configured but all fail**: emits top sources plus a fixed “I found the relevant options … couldn’t generate
  a full AI summary” message.

## Persistence and failure timing

- The user turn is persisted **after** expansion/embedding/retrieval and **before** the LLM stream starts.
- The assistant turn is persisted **after** the generator completes, only if at least one prose token was accumulated.
- If the LLM stream raises mid-way, the error is logged and the generator ends; the user turn remains and the partial
  assistant text is not saved because the final persistence block is never reached.
- If the client disconnects, `EventSourceResponse`/Django relay cleanup stops iteration; the assistant turn may not be
  saved.
- `conversation_id` is generated with `uuid4()` when absent; the same id is returned so the client can continue.

## Knobs and observability

| Setting | Default | Effect |
|---|---|---|
| `CHAT_TOP_K` | 30 | Retrieval limit and absolute citation cap |
| `CHAT_MIN_SIMILARITY` | 0.40 | Starting floor |
| `CHAT_MIN_POOL` | 10 | Minimum candidates before stopping floor relaxation |
| `CHAT_MAX_CITATIONS` | 5 | Default citation cap |
| `PRIMARY_LLM_PROVIDER` | `gemini` | Provider order |
| `GEMINI_API_KEY`, `GROQ_API_KEY` | unset | Provider availability |
| `JIT_RATE_LIMIT_PER_MINUTE` | 30 | Not used by chat; applies to public JIT recommendation POSTs |

Root Compose forwards all four `CHAT_*` settings and defaults `PRIMARY_LLM_PROVIDER` to `gemini`; the shipped
`.env.example` explicitly sets `PRIMARY_LLM_PROVIDER=groq`, so a deployment using that file starts with Groq first.

Log events:

- `Chat retrieval resolved`: conversation id, history turns, message/expansion lengths, citation cap, `retrieval.k`,
  min pool, floor used, pool before/after, media intent, fallback flag.
- `Chat response completed`: citation count/ids, response length.
- `RAG response streamed`: provider/model, fallback chain, failed-over flag, first-token and total milliseconds.
- `All LLM providers failed`: fallback chain and total time.
- `No LLM API keys provided`: mock mode warning.

## Tests

`apps/ai/tests/test_api_chat.py` covers success, rate limits with dynamic `Retry-After`, empty messages, internal-token
auth, citation-cap parsing, intent detection, floor-ladder order/relaxation, mixed fallback, citation cap propagation, and
retrieval/citation logging. `test_rag_retrieval_quality.py` covers expansion fallbacks, fixture queries, source filtering,
citation truncation, provider/timing logs, and failover. `test_llm_service.py` covers provider generation/streaming and
fallback behavior.

## Related pages

- [AI Service Route Contracts](routes-and-contracts.md) — request/response schemas.
- [AI Recommendation Strategies](recommender.md) — the non-chat retrieval strategies.
- [Frontend Chat and Messaging UI](../frontend/chat-messaging-ui.md) — SSE consumer and chat state.
- [AI Gateway, Recommendations, and Chat](../workflows/ai-recommendations-and-chat.md) — Django relay and outbox.
