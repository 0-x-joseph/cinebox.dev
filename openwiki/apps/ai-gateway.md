---
type: app-service
title: ai_gateway - Outbox Delivery, Celery Workers and AI Proxy
description: The Interaction outbox table, the post_save enqueue from activity, the Celery beat and per-user batch delivery tasks, internal JWT minting, and the HTTP proxy plus SSE chat relay to the AI service.
tags: [ai-gateway, outbox, celery, redis, sse, proxy, jwt]
---

# `ai_gateway` — Outbox Delivery, Celery Workers and AI Proxy

`ai_gateway` is the backend's entire boundary with the separate AI service. It has two independent responsibilities that
share one app:

1. **Behavioural data delivery** — a durable outbox (`Interaction`) fed by `Activity` rows, drained by Celery workers over
   a Redis broker, and pushed to the AI service in per-user batches.
2. **HTTP gateway** — a token-minting proxy that forwards requests to the AI service, including a server-sent-events relay
   for chat.

Files: `backend/ai_gateway/models.py`,
`backend/ai_gateway/mappers.py`,
`backend/ai_gateway/serializers.py`,
`backend/ai_gateway/signals.py`,
`backend/ai_gateway/tasks.py`,
`backend/ai_gateway/client.py`,
`backend/ai_gateway/token.py`,
`backend/ai_gateway/views.py`,
`backend/ai_gateway/urls.py`, and the Celery wiring in
`backend/core/celery.py` / `backend/core/__init__.py`.
The counterpart service is described in [AI Service Contract](../integrations/ai-service-contract.md).

The app has **no `admin.py`**, so `Interaction` rows have no operator surface at all — see
[Operations](../reference/operations.md#data-lifecycle).

## Endpoints

All paths are prefixed with `/api/v1/ai/`.

| Method | Path | View | Auth |
|---|---|---|---|
| POST | `/api/v1/ai/chat/` | `ai_chat_relay` | `IsAuthenticated`; always mints an internal token |
| ANY | `/api/v1/ai/<path>` | `ai_proxy_view` | `AllowAny`; identity enforced per prefix, token attached when authenticated |

`backend/ai_gateway/urls.py` registers `chat/` first and then
`re_path(r"^(?P<path>.*)$", ai_proxy_view)`, a catch-all that claims every other path under the prefix — including the
empty path (`/api/v1/ai/`), which proxies to `{AI_SERVICE_URL}/ai/`.

## The `Interaction` outbox

```python
# abridged: see backend/ai_gateway/models.py for the exact declarations
class Interaction(models.Model):
    class Action(models.TextChoices):
        VIEW = "view", "View"
        LIKE = "like", "Like"
        DISLIKE = "dislike", "Dislike"
        WATCHLIST = "watchlist", "Watchlist"
        RATE = "rate", "Rate"
    user_id = models.CharField(max_length=20)      # no FK, by design
    tmdb_id = models.BigIntegerField()
    content_type = models.CharField(max_length=10, choices=ContentType.choices)  # movie | tv
    action = models.CharField(max_length=50, choices=Action.choices)
    rating_value = models.FloatField(null=True, blank=True)
    delivered = models.BooleanField(default=False, db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    timestamp = models.DateTimeField(auto_now_add=True)
```

Design points that constrain any change:

- **`user_id` is a `CharField`, not a foreign key.** The outbox intentionally keeps no referential dependency on `users`,
  so a payload can be delivered even if the user row is deleted, and the table can be drained without joining `users`.
  The cost: deleting a user leaves orphaned outbox rows carrying a stale id, and the type is a string everywhere
  (`mint_internal_ai_token` is called with it, and the AI service treats it as an opaque identifier).
- **`ContentType` and `Action` are the AI service's vocabulary, not the platform's.** `content_type` is `movie|tv` and
  `action` is `view|like|dislike|watchlist|rate` — a different set from
  [activity's](../apps/activity.md#eventtype-catalog) `EventType`. The mapper is the only place that translates between
  them, which is why it is the single place to edit when adding an interaction kind.
- **`delivered` + `attempts` are the delivery state machine.** `delivered=False, attempts<5` is the drain predicate, and
  `models.Index(fields=["delivered", "timestamp"])` supports exactly that scan.
- **`Meta.ordering = ["timestamp"]`** means the drain is oldest-first and a batch is chronologically ordered.
- **`rating_value` is unconstrained at the column level**; the 0–10 range and the "only for `rate`" rule live in
  `InteractionSerializer` and in the AI service's own request validator.

## Enqueue: the `post_save` receiver

`backend/ai_gateway/signals.py`, imported by `AIGatewayConfig.ready()`, is the only
producer:

```python
@receiver(post_save, sender=Activity)
def enqueue_ai_interaction(sender, instance, created, **kwargs):
    if not created:
        return
    event = activity_to_interaction(instance)
    if event is None:
        return
    serializer = InteractionSerializer(data=event)
    if serializer.is_valid():
        Interaction.objects.create(**serializer.validated_data)
```

Three consequences worth stating plainly:

- **This is not a transactional outbox.** There is no `transaction.atomic` anywhere in the project and `ATOMIC_REQUESTS`
  is not set, so the `Activity` INSERT made by the view and the `Interaction` INSERT made here are two separate
  autocommit writes. A process or database failure between them loses the event permanently: nothing replays it, because
  there is no backfill command (the `sync_ai_interactions` command drawn in
  `backend/docs/ai-data-delivery.mmd` does not exist) and no admin action.
- **Every non-enqueue is silent.** An unmapped event, an anonymous activity, or a payload that fails serializer
  validation simply `return`s. `is_valid()` without `raise_exception` means a schema bug produces zero rows and zero log
  lines.
- **`created` guards against re-enqueue.** Editing an `Activity` row does not create a second interaction
  (`EnqueueSignalTests.test_activity_update_does_not_enqueue_twice`).

## Mapping events to interactions

`backend/ai_gateway/mappers.py` holds the whole translation table:

| `EventType` | Mapped `action` | `content_type` source | Extra requirement |
|---|---|---|---|
| `MOVIE_VIEW` | `view` | forced `movie` | `properties["tmdb_id"]` |
| `TV_VIEW` | `view` | forced `tv` | `properties["tmdb_id"]` |
| `ADDED_WATCHLIST` | `watchlist` | `properties["media_type"]` | **Unreachable** — nothing emits this event |
| `REVIEWED` | `rate` | looked up from the `Media` row | `properties["media"]` (local pk) and `properties["rating"]`; rating is scaled **×2.0** |
| anything else | — | — | returns `None` (dropped) |

- **Anonymous activities are dropped**: `if activity.user is None: return None`, so public catalog traffic never reaches
  the AI service.
- **`REVIEWED` performs a database lookup**: `Media.objects.filter(pk=props.get("media")).first()`. It therefore depends
  on the key names the [reviews app](../apps/reviews.md#activity-events) puts in `properties`; if that key is renamed or
  the rating is omitted, ratings silently stop flowing.
- **Rating scale conversion happens here.** The platform stores 1–5; the AI service expects 0–10, so `float(rating) * 2.0`.
  One review event becomes `{"action": "rate", "rating_value": 8.0}` for a 4-star review.
- **Only `view` and `rate` are ever produced on this branch.** `like`, `dislike`, and `watchlist` exist in both the model
  and the AI contract but have no reachable producer, so the AI service's personalization receives views and ratings only.

`InteractionSerializer` validates the mapped payload: `rating_value` must be within `0.0–10.0`, `rate` requires it, and
any other action rejects it.

## Delivery: tasks, broker, and the guarantees

```mermaid
sequenceDiagram
    autonumber
    participant Beat as Celery beat
    participant Drain as drain_outbox
    participant DB as Interaction outbox
    participant Worker as deliver_user_batch
    participant Client as ai_gateway.client
    participant AI as AI service

    Beat->>Drain: every 10 seconds
    Drain->>DB: filter delivered=False, attempts less than 5, order by timestamp, limit 500
    Drain->>Drain: group row ids by user_id
    loop one task per user
        Drain->>Worker: delay(user_id, row_ids)
    end
    Worker->>DB: re-query rows where delivered=False
    Worker->>Client: bulk_forward_interactions(user_id, payload)
    Client->>AI: POST /ai/data/import?format=json with X-Internal-Auth
    alt upstream accepted
        AI-->>Client: 200 imported_interactions
        Worker->>DB: set delivered=True for those rows
    else upstream failed
        AI-->>Client: error or network failure
        Worker->>DB: attempts = attempts + 1
        Worker->>Worker: retry with countdown 30 times 2 to the power of retries
    end
```

The drain-and-deliver cycle, including the retry branch and the single-user-per-call constraint.

```mermaid
stateDiagram-v2
    [*] --> Pending : Activity post_save maps to an interaction
    Pending --> Delivered : bulk import returns and delivered is set true
    Pending --> Retrying : bulk_forward_interactions raises
    Retrying --> Delivered : a later attempt succeeds
    Retrying --> Abandoned : attempts reaches MAX_ATTEMPTS
    Delivered --> [*]
    Abandoned --> [*]
```

The outbox row lifecycle. `Abandoned` is a state only in effect: nothing marks the row, the drain filter simply stops
selecting it.

Delivery semantics, stated precisely:

- **At-least-once, per user.** `deliver_user_batch` marks `delivered=True` **after** the HTTP call returns, so a crash or a
  timeout after the AI service accepted the batch re-sends the same rows on the next cycle. There is no idempotency key in
  the payload, and the receiving side has no dedupe for interactions: `git show origin/main:apps/ai/app/repositories/interaction.py`
  shows `record_interaction` / `bulk_insert_interactions` performing a plain `INSERT` and `executemany` with **no**
  `ON CONFLICT` clause, so a re-sent batch becomes duplicate rows. This is the opposite of the sibling catalog path in the
  same directory, where `catalog.py._upsert_item` *does* use `ON CONFLICT(tmdb_id, content_type) DO UPDATE` and is therefore
  idempotent. The `interactions` table's DDL is **not** in that repository (no schema or migration files exist under
  `apps/ai`), so the table's constraints — and hence whether the database could ever reject a duplicate — cannot be verified
  from source; only the statement shape above can. The only natural key available to the backend is the per-user batch.
- **One user per call is a hard constraint, not a preference.** See the docstring in
  `client.py`: the AI import endpoint overrides every record's `user_id` with the
  identity from the token, so a batch must belong to a single user and each call mints a **per-user** token.
- **Batching happens in the drain, capped at 500 rows** (`BATCH_SIZE`) ordered by `timestamp`. There is no time-window
  coalescing and no size-aware batching.
- **Two overlapping retry mechanisms share `MAX_ATTEMPTS = 5`.** The task's `max_retries` limits a single task chain, with
  `countdown = 30 * 2**retries` (30 s, 60 s, 120 s, 240 s, 480 s). The `attempts` column, incremented on every failure, is
  what `drain_outbox` filters on. Because beat re-dispatches undelivered rows every 10 seconds, a row can be in a retry
  chain and be re-dispatched concurrently, which is another path to duplicate delivery. The retry path itself ignores
  `attempts`, so a retry can still deliver a row that the drain would no longer select.
- **`Abandoned` means permanent.** Once `attempts >= 5`, `drain_outbox` never selects the row again. There is no
  dead-letter queue, no alert, and no admin page, so a saturated row is only discoverable by querying the table directly.
- **`CELERY_TASK_TIME_LIMIT = 60`** bounds a task, which is shorter than `bulk_forward_interactions`'s own 30 s HTTP
  timeout plus retry scheduling.
- **Redis is the only broker.** `CELERY_BROKER_URL` defaults to `redis://localhost:6379/1`, and
  `CELERY_RESULT_BACKEND` reads that same env key (see
  [Configuration](../architecture/configuration-and-runtime.md#celery-wiring)). Celery and Redis come from
  `pyproject.toml` (`celery[redis]`).

Beat schedule, from `backend/core/settings.py`:

```python
CELERY_BEAT_SCHEDULE = {"drain-ai-outbox": {"task": "ai_gateway.tasks.drain_outbox", "schedule": 10.0}}
```

## Client and internal token

`backend/ai_gateway/client.py` has two functions, only one of which is used:

| Symbol | Endpoint | Status |
|---|---|---|
| `bulk_forward_interactions(user_id, interactions)` | `POST {AI_SERVICE_URL}/ai/data/import?format=json` | Called by `deliver_user_batch`; 30 s timeout; wraps the payload as `{"user_id", "interactions", "conversations": []}` |
| `forward_interaction(user_id, *, action, tmdb_id, content_type, rating_value=None)` | `POST {AI_SERVICE_URL}/ai/interactions` | **Dead code** — no caller anywhere in the tree; 10 s timeout |

Both attach `_headers(user_id)` = `X-Internal-Auth` + `Content-Type: application/json` and call `raise_for_status()`.

`backend/ai_gateway/token.py` mints the header value:

```python
def mint_internal_ai_token(user_id: int | str, expires_in_seconds: int = 60) -> str:
    payload = {"user_id": str(user_id), "iat": now, "exp": now + timedelta(seconds=expires_in_seconds)}
    return jwt.encode(payload, settings.AI_SERVICE_SECRET, algorithm="HS256")
```

- **Symmetric HS256 with a shared secret** (`AI_SERVICE_SECRET`), not asymmetric signing or a JWKS handshake. Both sides
  must have byte-identical secrets; the backend's default when the env var is missing is the placeholder
  `dev-internal-secret-change-me`.
- **60-second lifetime and no `iss`/`aud`/`jti`.** The token is transport-only identity: it authorizes one request and
  carries no revocation or replay protection.
- **The identity is asserted by the backend, not the client.** Nothing in the request body influences the token, so a
  client cannot claim another user's id through the proxy path — this is the mechanism that closes the "`user_id` in the
  body is not authentication" gap the AI service documents.

## HTTP gateway

### `ai_proxy_view` — universal proxy

```python
clean_path = path.strip("/")
target_url = f"{settings.AI_SERVICE_URL}/ai/{clean_path}"
identity_required = any(clean_path.startswith(prefix)
                        for prefix in ["interactions", "recommend/for-you", "data/export", "data/import"])
if identity_required and not authenticated:
    return HttpResponse(json.dumps({"detail": "Authentication required for this AI endpoint"}), status=401, ...)
```

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant P as ai_proxy_view
    participant T as ai_gateway.token
    participant AI as AI service

    C->>P: any method /api/v1/ai/<path> with Bearer access token
    P->>P: strip slashes and build target URL
    alt path needs identity and caller is anonymous
        P-->>C: 401 detail Authentication required for this AI endpoint
    else
        opt caller authenticated
            P->>T: mint_internal_ai_token(user.id, 60s)
            T-->>P: HS256 JWT
        end
        P->>AI: same method, query string verbatim, raw body, X-Internal-Auth when present
        AI-->>P: status, content-type, body
        P-->>C: same status, content-type and body, not enveloped
    end
```

The proxy's identity decision and pass-through behaviour.

Properties to preserve when touching this view:

- **It bypasses `StandardJSONRenderer`.** The response is a raw `HttpResponse` echoing the upstream body, status, and
  content type, so proxy responses (including its own `401` and `502` `{"detail": …}` bodies) are **not** wrapped in the
  success/error envelope. See
  [API Response Conventions](../architecture/api-conventions.md#scope-of-the-envelope).
- **The four-prefix allowlist is a local fast path, not the security boundary.** It mirrors the AI routes that verify the
  internal token. Upstream also has routes without that dependency (`/ai/recommend/by-description`, `/by-cast`,
  `/by-covers`, `/ai/analytics/*`), which the proxy forwards anonymously by design. Verified:
  `POST /api/v1/ai/interactions` with no credentials returns the proxy's own `401`.
- **It is buffering, not streaming.** `client.request(...)` reads the whole upstream body, so a streaming or large AI
  response is materialised in the worker's memory. Only `/ai/chat/` streams.
- **Headers are not forwarded** except `Content-Type` and the minted `X-Internal-Auth`; response headers other than
  `content-type` are dropped. 30 s timeout; any exception becomes `502 {"detail": "AI service proxy error: …"}`.

### `ai_chat_relay` — SSE relay

```python
token = mint_internal_ai_token(request.user.id)
def event_stream():
    with httpx.Client(timeout=60.0) as client:
        with client.stream("POST", f"{settings.AI_SERVICE_URL}/ai/chat", json=payload, headers=headers) as r:
            for chunk in r.iter_raw():
                yield chunk
return StreamingHttpResponse(event_stream(), content_type="text/event-stream")
```

- Requires authentication, so chat always carries a verified identity.
- **Raw byte pass-through**: chunks are forwarded unmodified, so the upstream's SSE framing (`data:` lines) reaches the
  client as-is, and the AI service's own event schema is the contract.
- **The upstream status is never checked** — no `raise_for_status` — so an upstream error body is streamed to the client
  as if it were an event stream. Only the transport `Content-Type` on the response is forced to `text/event-stream`.
- `payload` is the parsed request body when it is a dict, otherwise the raw body re-parsed as JSON.
- The `httpx.Client` is created inside the generator, so the connection opens on first iteration, and its 60 s timeout
  applies to the whole stream — a chat answer that takes longer than 60 s is cut off by the backend even if the AI service
  would still be producing tokens.

## Focused tests

`backend/ai_gateway/tests.py` — 290 lines, five classes, 21 tests. Note that **no test touches
the HTTP views**; the proxy and SSE relay are untested.

| Class | What it pins |
|---|---|
| `InteractionModelTests` | Defaults (`delivered=False`, `attempts=0`, `rating_value=None`, `timestamp` set) and `__str__`. |
| `MapperTests` | `MOVIE_VIEW`/`TV_VIEW` → `view` with the right `content_type`; `REVIEWED` → `rate` with `rating_value == 8.0` for a 4-star review and `content_type` resolved from the `Media` row; `SEARCH_QUERY` → `None`; anonymous → `None`; a payload without `tmdb_id` → `None`. |
| `InteractionSerializerTests` | Valid `rate`; `rate` without `rating_value` invalid; non-`rate` **with** `rating_value` invalid; `rating_value=11.0` invalid; `view` without rating valid. |
| `EnqueueSignalTests` | Creating a mappable `Activity` creates exactly one unpublished `Interaction`; unmapped and anonymous activities create none; re-saving an activity does not enqueue twice. |
| `TaskTests` | With `CELERY_TASK_ALWAYS_EAGER` and `CELERY_TASK_EAGER_PROPAGATES` (via `override_settings`) and `bulk_forward_interactions` patched: a successful delivery marks rows delivered and returns `{"status": "delivered"}` with the expected payload; a failure increments `attempts` and leaves `delivered=False`; `drain_outbox` groups rows by user and dispatches one task per user with the right id lists; already-delivered rows are skipped entirely. |

`TaskTests` calls `deliver_user_batch.run(...)` / `drain_outbox.run()` directly rather than `.delay(...)`, which is the
pattern to copy for new task tests, and it asserts the **payload sent to the AI service** (`payload[0]["tmdb_id"]`,
`["action"]`, `["rating_value"]`) — that is the closest thing to a cross-service contract test in the repo.

## Validation

```bash
cd backend
poetry run python manage.py test ai_gateway
poetry run python manage.py test ai_gateway.tests.TaskTests                 # delivery + retry semantics
poetry run python manage.py test ai_gateway.tests.EnqueueSignalTests        # activity -> outbox
```

Worker and beat are started separately from the web process:

```bash
cd backend
poetry run celery -A core worker -l info
poetry run celery -A core beat  -l info
```

`-A core` resolves because `core/__init__.py` re-exports the Celery app as `celery_app`. Verified without a broker:
`celery.app.utils.find_app("core")` reports app name `ft_transcendence` and broker `redis://localhost:6379/1`, and after
`app.loader.import_default_modules()` both `ai_gateway.tasks.drain_outbox` and `ai_gateway.tasks.deliver_user_batch` are
registered — i.e. `autodiscover_tasks()` does find them.

Neither command is exercised by CI (there is no CI test job) and both need a reachable Redis. See
[Configuration and Runtime](../architecture/configuration-and-runtime.md#dependency-manifest) for
the missing `celery`/`redis` pins.

## Scope boundaries

- **No live single-interaction endpoint on the platform side.** `forward_interaction` exists but is never called; all
  delivery is through the batched import path.
- **No replay, backfill, or admin tooling.** No management command, no admin registration, no DLQ.
- **No `like`/`dislike`/`watchlist` producer**, so three of the five interaction actions are unreachable.
- **No recommendation or analytics endpoints in Django.** They are reached only through the proxy path, and the
  frontend-facing recommendation contract lives in the AI service.
- **No conversation or chat-history ownership model** in Django; chat state is entirely owned by the AI service.
- **The design documents in `backend/docs/` are not a description of this
  implementation.** They describe a Redis queue per event (`ai:interactions:outgoing`), a `Review`-triggered signal, a
  dead-letter queue, and a `sync_ai_interactions` backfill command. The implemented system uses a database outbox plus a
  periodic Celery beat drain, and none of the three named components exists. See the fidelity table in
  [AI Interaction Delivery](../workflows/ai-interaction-delivery.md#design-docs-versus-implementation).

## Related pages

- [ai-interaction-delivery](../workflows/ai-interaction-delivery.md) — the end-to-end pipeline and its guarantees.
- [AI Service Contract](../integrations/ai-service-contract.md) — the AI-side routes, token verification, and configuration.
- [activity](../apps/activity.md) — the producer of every enqueued event.
- [Data Model](../architecture/data-model.md#interaction) — the outbox columns and index.
- [Configuration and Runtime](../architecture/configuration-and-runtime.md#celery-wiring) — Celery settings and their caveats.
- [Operations](../reference/operations.md) — how to inspect and unstick outbox rows.
