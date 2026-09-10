---
type: runtime-workflow
title: AI Interaction Delivery - From HTTP Request to AI Service Import
description: The end-to-end path from a view call through the activity log, the Interaction outbox, the Celery beat drain and per-user batch import, with the exact delivery guarantees, silent drop paths, and design-doc divergences.
tags: [ai, outbox, celery, pipeline, delivery-guarantees, analytics]
---

# AI Interaction Delivery — From HTTP Request to AI Service Import

This is the only cross-system data pipeline in the repository. It exists so that the AI service can learn from first-party
behaviour without the web request ever waiting on it. The pipeline spans four apps and one external service, and its
guarantees are weaker than the design documents in `backend/docs/` suggest — this page states them precisely so that a
change to any stage can be reasoned about.

Owners: `backend/activity/services.py`,
`backend/ai_gateway/mappers.py`,
`backend/ai_gateway/signals.py`,
`backend/ai_gateway/tasks.py`,
`backend/ai_gateway/client.py`,
`backend/ai_gateway/token.py`, and `CELERY_BEAT_SCHEDULE` in
`backend/core/settings.py`.

## End-to-end flow

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant V as View
    participant AS as activity.services
    participant ACT as Activity table
    participant SG as ai_gateway signals
    participant MAP as ai_gateway mappers and serializer
    participant OUT as Interaction outbox
    participant BEAT as Celery beat
    participant W as deliver_user_batch
    participant AI as AI service

    C->>V: view a movie, submit a review, follow a user
    V->>V: perform the domain write
    V->>AS: log_with_req(request, EventType, properties)
    AS->>ACT: INSERT activity row with context and session
    ACT->>SG: post_save fires in the same request
    SG->>MAP: activity_to_interaction maps the event
    MAP-->>SG: interaction payload or None
    SG->>OUT: INSERT interaction row, delivered false
    V-->>C: 200 or 201, the client never waits for AI
    loop every 10 seconds
        BEAT->>OUT: select undelivered rows below the attempt cap
        BEAT->>W: one task per user with that user's row ids
    end
    W->>OUT: re-read undelivered rows
    W->>AI: POST /ai/data/import?format=json with a per-user internal token
    alt import accepted
        W->>OUT: mark rows delivered
    else failure
        W->>OUT: increment attempts for those rows
        W->>W: retry with exponential backoff
    end
```

The synchronous write path, the periodic drain, and the per-user delivery with its retry branch.

Stages, with the invariant each one owns:

| # | Stage | Owns |
|---|---|---|
| 1 | The view performs the domain write **first** | Ordering: the domain row is committed before any logging happens, so a create can never be lost to a logging failure — but the client can still see a `500` after a successful create. |
| 2 | [`log_with_req`](../apps/activity.md#the-log_with_req-write-api) | The frozen `properties` shape per event type. |
| 3 | `Activity` `post_save` → `enqueue_ai_interaction` | Deciding whether an event is AI-relevant, and writing the outbox row. |
| 4 | [`activity_to_interaction`](../apps/ai-gateway.md#mapping-events-to-interactions) | Event → interaction translation, including the 1–5 → 0–10 rating scale. |
| 5 | `InteractionSerializer` | Payload validity: rating range, and "rating only for `rate`". |
| 6 | `drain_outbox` | Fan-out: batching, per-user grouping, attempt cap. |
| 7 | `deliver_user_batch` | Single-user batch integrity, retry/backoff, marking delivered. |
| 8 | `bulk_forward_interactions` + `mint_internal_ai_token` | The wire contract: one user per call, `X-Internal-Auth` identity. |

## Contract with the mapper

The mapper reads keys out of `Activity.properties`, so the exact dict a view passes is a cross-service interface. These
key names are load-bearing and are **not** validated at the point of logging:

| Producer | Event | Keys the pipeline needs | Consumed by |
|---|---|---|---|
| [`media.get_movie`](../apps/media.md) | `MOVIE_VIEW` | `tmdb_id`, `media_type` | `view` interaction (movie) |
| [`media.get_tvshow`](../apps/media.md) | `TV_VIEW` | `tmdb_id`, `media_type` | `view` interaction (tv) |
| [`reviews.create_review`](../apps/reviews.md#activity-events) | `REVIEWED` | `media` (local `Media` pk), `rating` | `rate` interaction with `rating * 2.0` |

Every producer currently passes a whole serialized object, so the needed keys are present as a side effect of the
serializer shape rather than by contract. Renaming a serializer field, or switching a view to pass a hand-built dict, is a
silent break: `activity_to_interaction` returns `None` and the signal drops the event with no log line. When changing any
of those three call sites, run `venv/bin/python manage.py test ai_gateway` — `MapperTests` and `EnqueueSignalTests` are the
only guards on these key names.

## Delivery guarantees

| Property | Actual behaviour | Evidence |
|---|---|---|
| Durability | **Not transactional.** The `Activity` insert and the `Interaction` insert are two autocommit writes with no `transaction.atomic` and no `ATOMIC_REQUESTS`. A crash between them loses the event permanently. | `signals.py`; no `transaction.atomic` in the tree |
| Replay | **None.** No management command, no admin action, no backfill script. The `sync_ai_interactions` command named in the design documents does not exist. | `ai_gateway` has no `management/` directory |
| Completeness | **Best-effort.** Unmapped events, anonymous users, invalid payloads, and a whitelist of `None`-returning conditions are dropped silently with no counter or log. | `mappers.py`, `signals.py` |
| Delivery | **At-least-once, per user.** `delivered=True` is written only after the HTTP call returns, so a crash or timeout after the AI service accepted the batch re-sends the whole user batch. | `tasks.py` `deliver_user_batch` |
| Idempotency | **No key.** The AI import endpoint has no deduplication input from this client, so a re-send duplicates interactions on the AI side. | `client.py` payload has no request id |
| Latency | **Up to ~10 s + queue wait** from the event to the import, plus `30 * 2**retries` per failure. | `CELERY_BEAT_SCHEDULE`, `tasks.py` countdown |
| Ordering | **Per user, chronological within a batch** (`order_by("timestamp")`), but not globally, and a partial failure can reorder. | `drain_outbox`, `deliver_user_batch` |
| Terminal failure | **`attempts >= 5` is excluded from the drain forever.** No dead-letter queue, alert, task-result consumer, or admin page. | `tasks.py` drain filter, `MAX_ATTEMPTS = 5` |
| Concurrency | **The same rows can be dispatched twice.** Beat re-dispatches every 10 s, and a task in its retry chain keeps the same row ids, so an in-flight retry and a new dispatch can overlap. | `drain_outbox` vs `deliver_user_batch.retry` |

Two overlapping recovery mechanisms share the constant `MAX_ATTEMPTS = 5` but do not coordinate: the task's
`max_retries` bounds one retry chain, and the `attempts` column (incremented on every failure) is only consulted by the
drain. A retry chain can therefore still deliver a row that the drain would no longer select.

## Design docs versus implementation

`backend/docs/ai-data-delivery.mmd` (with a rendered `.svg` and a companion
`ai-data-delivery-sequence.mmd`) is a design sketch. Read it as intent,
not as description:

| Design document | Implementation |
|---|---|
| `InteractionOutbox` table, "same DB transaction" | `Interaction` model; two separate autocommit writes, no atomicity |
| Signal on `Review`/`Activity` captures behaviour | Signal on `Activity` only; reviews reach the outbox *through* their activity row |
| Enqueue to a Redis queue per event (`ai:interactions:outgoing`) | No per-event queue; rows are written to the database and drained by a periodic beat task |
| Consumer drains the queue **and** the outbox | Single drain path (the outbox), Redis is used only as the Celery broker |
| Retry with backoff **and a dead-letter queue** | Backoff only; saturated rows are silently abandoned |
| `sync_ai_interactions` backfill command for historical replay | Does not exist |
| `POST /ai/interactions` for a "live single signal" | `forward_interaction` exists in `client.py` but has **no caller** |
| Actions include `like`/`dislike`/`watchlist` | Only `view` and `rate` are producible; `ADDED_WATCHLIST` has a mapper entry but no producer, and `REMOVED_WATCHLIST`, `UPVOTE_COMMENT`, and `DOWNVOTE_COMMENT` are not mapped at all |

The diagram's own labels ("biggest load reduction", "nothing is ever lost") describe goals the code does not meet; do not
quote them as behaviour.

## Change recipes

**Adding a new behaviour event to the pipeline** (the seam is well-defined and small):

1. Add the value to [`EventType`](../apps/activity.md#eventtype-catalog) in `backend/activity/choices.py`. Note the column
   is `CharField(max_length=100, choices=...)`, so a new value needs a migration only if it exceeds the width.
2. Emit it from the owning view with `log_with_req(request, EventType.NEW, {"tmdb_id": …, "media_type": …})`, following the
   key names the mapper already reads.
3. Add a `_EVENT_ACTION` entry in `backend/ai_gateway/mappers.py` mapping it to one of `view | like | dislike | watchlist |
   rate` and declaring whether the content type is forced or taken from `properties["media_type"]`.
4. Reuse `InteractionSerializer`'s existing validation rules; only change them if the new action needs its own
   rating semantics.
5. Test at two levels: a producer-level HTTP test asserting the `Activity` row, and a mapper/signal test asserting the
   resulting `Interaction` — mirroring `MapperTests` and `EnqueueSignalTests`.
6. Check the AI service's request model accepts the action; `like`, `dislike`, and `watchlist` are already in its
   `Literal` set, so no counterpart change is needed for those three.

**Making delivery observable** requires adding what does not exist: an admin or command for `Interaction` (the app has no
`admin.py`), a count of saturated rows, and logging around the silent `return` paths in the signal. The Celery tasks
already log successes and failures via `logger.info`/`logger.warning`, but the project has no `LOGGING` configuration, so
those records only appear if the worker is started with default Django logging — see
[Operations](../reference/operations.md#celery-logging).

**Delivering on demand** (instead of waiting up to 10 s) would mean calling `deliver_user_batch.delay(user_id, row_ids)`
from the signal — which reintroduces a synchronous Redis dependency into the request path and needs care to avoid
dispatching the same rows twice.

## Validation

```bash
cd backend
venv/bin/python manage.py test ai_gateway                       # whole app: mapper, signal, tasks
venv/bin/python manage.py test ai_gateway.tests.EnqueueSignalTests
venv/bin/python manage.py test ai_gateway.tests.TaskTests
venv/bin/python manage.py test activity                          # the logging service itself
```

`TaskTests` is the closest thing to an end-to-end proof: it patches `ai_gateway.tasks.bulk_forward_interactions`, runs the
real tasks eagerly, and asserts both the HTTP payload and the row state afterwards. Nothing in the suite contacts a real
Redis, worker, or AI service, and there is no CI job that runs any of it.

To exercise the real path locally you need three processes: the Django server (or a shell that writes an `Activity`), a
Celery worker (`venv/bin/celery -A core worker -l info`), and the beat scheduler (`venv/bin/celery -A core beat -l info`),
plus a reachable Redis and a running AI service. Note that `celery` and `redis` are **not** in `requirements.txt`.

## Related pages

- [ai-gateway](../apps/ai-gateway.md) — the app that owns the outbox, tasks, and proxy.
- [activity](../apps/activity.md) — the event catalog and the `log_with_req` contract.
- [AI Service Contract](../integrations/ai-service-contract.md) — the receiving endpoints and token verification.
- [Data Model](../architecture/data-model.md#interaction) — the outbox table and its drain index.
- [Operations](../reference/operations.md#data-lifecycle) — how to inspect stuck rows today.
