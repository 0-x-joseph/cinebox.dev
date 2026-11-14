---
type: reference
title: GDPR and Demo Data Backend
description: Implementation reference for the GDPR export lifecycle, archive collector, private storage/presigning, purge tasks, and the demo seed ledger/seed/cleanup commands.
tags: [backend, gdpr, privacy, exports, demo-data, seeding, celery]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-8d54416d1ce5dff0463cf19d
    resource: repo://backend/apps/activity/services.py
  - id: openwiki-source-b04a8add5659a0fc7a47dcdb
    resource: repo://backend/apps/demo_data/catalogue.py
  - id: openwiki-source-f28c4dc7613b0dc36454d42e
    resource: repo://backend/apps/demo_data/management/commands/cleanup_seed.py
  - id: openwiki-source-79d9ff6e716595ad62e1ed0b
    resource: repo://backend/apps/demo_data/management/commands/seed_demo.py
  - id: openwiki-source-8af7756e9d703930b86367f1
    resource: repo://backend/apps/demo_data/models.py
  - id: openwiki-source-f0ddb0a63dedefadc82f86a4
    resource: repo://backend/apps/demo_data/services.py
  - id: openwiki-source-5752076790712f5a9663e9d6
    resource: repo://backend/apps/demo_data/tests.py
  - id: openwiki-source-7c54f0a81b9e3581b0fb1716
    resource: repo://backend/apps/gdpr/models.py
  - id: openwiki-source-d04d960e389f9fc9306234b1
    resource: repo://backend/apps/gdpr/services/collector.py
  - id: openwiki-source-12caf5b148888694138675ad
    resource: repo://backend/apps/gdpr/services/exporter.py
  - id: openwiki-source-bc3fc35025ec93ceae59f5bb
    resource: repo://backend/apps/gdpr/services/exports.py
  - id: openwiki-source-87c8829ee0671ea56572dec9
    resource: repo://backend/apps/gdpr/tasks.py
  - id: openwiki-source-2afd0fd08a8b88fc010382b7
    resource: repo://backend/apps/gdpr/views.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-3641e44aef067384d4965781
    resource: repo://backend/docker-compose.yml
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# GDPR and Demo Data Backend

`apps.gdpr` owns personal-data exports; `apps.demo_data` owns labeled demo fixtures. They share no data path, but both are
batch-oriented and both deliberately avoid normal user-facing side effects in places.

## GDPR export model

`ExportRequest`:

| Field | Type |
|---|---|
| `id` | UUID primary key |
| `user` | FK to `users.User`, cascade |
| `status` | `pending`, `ready`, `failed` |
| `storage_key` | Char(500), blank default |
| `size_bytes` | BigInteger, nullable |
| `expires_at` | DateTime, indexed |
| `created_at` | auto |
| `completed_at` | nullable |
| `error` | Text, blank default |

Indexes: `status`, `expires_at`, `(user, status)`. `mark_ready` updates status/key/size/completed_at/error;
`mark_failed` updates status/error/completed_at. `is_expired` compares `now >= expires_at`; expiry is not a status.

```mermaid
stateDiagram-v2
    [*] --> pending: POST /gdpr/
    pending --> ready: build succeeds
    pending --> failed: queue failure or retries exhausted
    ready --> [*]: download/link
    ready --> [*]: expires_at -> purge
    failed --> [*]: expires_at -> purge
    pending --> [*]: expires_at -> purge
    pending --> [*]: revoke
    ready --> [*]: revoke
    failed --> [*]: revoke
```

## Export service

### Request

`ExportService.request_export(user)`:

1. `transaction.atomic`, lock the user row (`select_for_update`) to serialize concurrent requests.
2. If an unexpired `pending` export exists for the user, return it (no new row).
3. Create `pending` with `expires_at = now + GDPR_EXPORT_TTL_HOURS` (default 1 hour from request time).
4. Audit `EXPORT_REQUESTED`.
5. Queue `build_export` on commit.
6. If queueing raises, mark failed and raise `ExportUnavailable` (503).

The API returns 202. Polling `GET /<uuid>/` does not write activity.

### Build

`build_export` Celery task:

- `max_retries=3`, hard time limit 900 s, soft 840 s.
- Retry countdown `30 * 2**retries` (30, 60, 120 s).
- On final failure calls `ExportService.fail_build`.

`ExportService.build`:

1. Missing → `missing`; ready → `already_ready`; failed → `failed`.
2. Expired before build → `fail_build("Expired before the export could be built.")` and `expired`.
3. `ExportStorageService.store` builds the archive and uploads it.
4. Re-lock the row; mark ready only if still pending/unexpired.
5. If another worker won, it failed, or it expired, discard the uploaded object.

`ExportStorageService.discard` attempts immediate delete and falls back to the `delete_export_object` Celery task.

### Download

`open_download(user, export_id)`:

- `get_owned` scopes by user; another user’s id → 404.
- `ensure_ready`: failed → 409, pending → 202, expired → 410.
- `ExportStorageService.open(storage_key)` reads the private storage alias; missing file → 410.
- Audit `EXPORT_DOWNLOADED` only after the handle opens; on audit failure closes the handle and re-raises.
- View returns `FileResponse` as `personal-data-<user>-<export>.json.gz` with `Cache-Control: no-store`.

### Email link

`request_link(user, export_id)`:

1. Owner-scoped, ready, unexpired, and the user has an email.
2. `link_ttl = min(GDPR_PRESIGNED_URL_TTL, remaining export lifetime)`; zero/expired → 410.
3. Audit `EXPORT_LINK_REQUESTED`.
4. Queue `send_export_link_email(export_id, ttl)` on commit.
5. If queueing fails, audit `EXPORT_LINK_FAILED` and return 503.

`send_export_link_email` (3 retries):

1. Rechecks ready/unexpired/email.
2. Recomputes `link_ttl` against the export expiry.
3. Generates a presigned GET URL.
4. Sends the email with `DEFAULT_FROM_EMAIL`.
5. Audits `EXPORT_LINK_EMAILED` and queues `notify_export_link_emailed` (in-app notification, deduplicated per export).

The API never returns the URL. The URL is a bearer capability until its TTL expires or the object is deleted. A
completed download cannot be recalled.

### Revoke and purge

`revoke(user, export_id)`:

- Owner-scoped row lock; missing → 404.
- Deletes the stored object, then the row; audits `EXPORT_REVOKED`.
- A storage failure raises `ExportUnavailable` (503), leaving the row/key for retry.
- Works for pending/ready/failed; a build task that later runs finds the row missing and discards any object it uploaded.

`purge_expired_exports` runs every 300 s:

- Selects up to 100 rows with `expires_at <= now`.
- For each row, per-row transaction: lock, delete object, delete row.
- `ExportUnavailable` skips that row for the next run.
- `purge_expired_exports_for_user(user_id)` exists for user-scoped cleanup.

If the object delete succeeds but the DB delete fails, the row remains and a later purge retries the (idempotent) delete
before removing the row. If the object delete fails, the row is retained.

## Archive contents

`ExportStorageService.build_archive`:

```python
{
  "generated_at": now.isoformat(),
  "schema_version": 1,
  "data": ExportCollectorService.collect(user),
}
```

Then `gzip.compress(json.dumps(..., indent=2, sort_keys=True, default=str), compresslevel=9)`. Storage key:
`<first-16-hex-of-user-uuid>/<export-uuid>/<random-uuid>.json.gz` under the `gdpr_exports` alias
(`gdpr-private-data` prefix).

Collector sections:

| Section | Contents |
|---|---|
| `profile` | id, username, email, names, display name, bio, date of birth, language, timezone, is_private, verification, legacy avatar, date_joined, last_login, last_active, created_at/updated_at |
| `emails` | allauth email, verified, primary |
| `connected_accounts` | provider, uid, last_login, date_joined, allowlisted provider profile fields (`picture`, `avatar_url`, `image_url`, `logo_url`) |
| `linked_login_count` | Count of social tokens; no token values |
| `two_factor_devices` | method, name, created_at, last_used_at; no TOTP secret |
| `activity` | event type, timestamp, session id, properties, context |
| `posts` | post id, title, body (null if deleted), is_deleted, media id, timestamps |
| `messages` | conversations the user participates in, with only messages **sent by** the user |
| `notifications` | type, read, timestamp, actor username |
| `connections` | following/followers/blocked/blocked_by usernames and timestamps (no block reason) |
| `watchlists` | metadata + item media/status/added_at |
| `preferences` | media id, 1–5 rate, timestamps |
| `reactions` | media reactions and post votes |

Excluded: password hashes, raw OAuth tokens, TOTP secrets, Django sessions, AI interactions, AI conversations.
Activity `context` still includes IP, user agent, referrer, path, and session key stored by `log_with_req`.

## Export API

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/api/v1/gdpr/` | Authenticated | List own metadata; no storage key/error |
| POST | `/api/v1/gdpr/` | Authenticated | Request/deduplicate; 202 |
| GET | `/api/v1/gdpr/<uuid>/` | Authenticated | Status; no audit |
| GET | `/api/v1/gdpr/<uuid>/download/` | Authenticated | Stream gzip; no-store |
| POST | `/api/v1/gdpr/<uuid>/link/` | Authenticated | Queue email; returns max TTL |
| DELETE | `/api/v1/gdpr/<uuid>/revoke/` | Authenticated | Delete object then row |

Errors: 202 pending, 409 failed/no email, 410 expired/missing, 503 storage/queue, 404 other user's UUID.
`ExportRequestSerializer` exposes id/status/size_bytes/expires_at/created_at/completed_at only.

## Demo data models

| Model | Fields | Constraints |
|---|---|---|
| `SeedBatch` | `label` slug(32), created_at, completed_at, cleaned_at, configuration JSON | `label` unique |
| `SeedRecord` | `batch` FK, generic `content_type` + `object_id`, target GFK | unique `(content_type, object_id)` |

`SeedRecord` is an ownership ledger: only objects created by the batch are registered. Reused real `Media` rows are not
claimed, so cleanup cannot delete a real title by mistake.

## seed_demo

`seed_demo(label, users=24, seed=42, password=None)`:

1. `SeedBatch.objects.get_or_create(label=...)`; lock the row.
2. If it already exists:
   - `completed_at` or `cleaned_at` set → return `(batch, False)` with no changes.
   - neither set → `CommandError("Batch ... is incomplete; clean it up before reseeding.")`.
3. Set `configuration={"users": users, "random_seed": seed, "version": 1}`.
4. Run `DemoSeeder`, set `completed_at` and save.

This makes reruns idempotent by label. A cleaned batch keeps a tombstone, so an automatic startup seed will not recreate
data an operator removed. To recreate the same label, delete the `SeedBatch` row or choose a new label.

`DemoSeeder`:

- **Users:** `users` personas named `demo_<label>_<handle><suffix>`, `@demo.invalid` emails, display names/bios, DiceBear
  avatar URLs, birth dates, backdated joins. Passwords are unusable unless `password`/`DEMO_USER_PASSWORD` is supplied;
  EmailAddress rows are marked verified.
- **Media:** 16 real TMDB titles from `catalogue.py`; existing `(tmdb_id, media_type)` rows are reused and not registered.
- **Watchlists:** three per user — private default “My Watchlist”, public “Worth a rewatch”, public “Weekend picks” — with
  5–10 random items each.
- **Follows:** 3–7 per user; counters recomputed manually.
- **Ratings/reactions:** 10 media per user with 2.5–5.0 ratings and like/dislike derived from the rating.
- **Posts:** 2 top-level posts per user, 3 replies each; paths/root/depth built manually.
- **Votes/notifications:** random votes plus follow/reply notifications with random read state. Every seeded `PostVote`
  also creates an `upvote` or `downvote` notification matching its value (both directions, not just upvotes).
- **Chats:** groups of 4 and direct pairs with six messages each.
- **Activity:** synthetic rows with `context={"seed_batch": label, "synthetic": True}`.

Bulk writes intentionally bypass signals: demo activity must not enter the AI outbox, send mail, or broadcast WebSocket
events. The seeder constructs thread paths, counters, notifications, read markers, and default lists explicitly.

Command:

```bash
python manage.py seed_demo --label launch-demo --users 24 --seed 42 [--password ...]
```

Label regex `[a-z0-9][a-z0-9_-]{0,31}`; users 2–1000.

## cleanup_seed

```bash
python manage.py cleanup_seed --label launch-demo [--dry-run] [--prune-media]
```

`cleanup_demo`:

1. Locks the `SeedBatch`; unknown label → CommandError.
2. Reads ledger records and groups object ids by model.
3. `--dry-run` returns counts and changes nothing.
4. Deletes follows in both directions involving seed users first (so the counter receiver does not depend on deleted
   users).
5. Deletes notifications targeting demo posts, messages sent by demo users, then ledger-owned notifications, PostVote,
   Reaction, MediaPreference, WatchlistItem, Watchlist, ConversationParticipant, Message, Conversation, Post, Activity,
   EmailAddress, User.
6. Media is retained by default. `--prune-media` deletes only seed-owned media with no remaining references.
7. Sets `cleaned_at` and keeps the batch tombstone.
8. Invalidates post/vote/rating/watchlist caches after commit, unless Redis is already unreachable.

Post-signal notification rows and SET_NULL message senders do not cascade automatically, which is why they are deleted
explicitly.

## Startup wiring

Root `docker-compose.yml` passes `SEED_DEMO_DATA`, `SEED_DEMO_LABEL`, `SEED_DEMO_USERS`, and `DEMO_USER_PASSWORD` in the
backend environment anchor, but its `migrate` command only runs `migrate` and `bootstrap_bucket_policy`. It does **not**
invoke `seed_demo`. The separate `backend/docker-compose.yml` conditionally runs `seed_demo` after migration. In the root
stack, seed explicitly.

## Tests

`apps/gdpr/tests.py` (~105 methods) covers request dedup, build success/expiry/failure/discard, download states, link
TTL/email/notification, revoke, purge, collector contents/exclusions, access control, and serializers.
`apps/demo_data/tests.py` covers batch creation/idempotency/tombstone, login password, cleanup/dry-run/prune-media, and
counts. Full commands: [Testing and Quality Gates](../reference/testing.md).

## Related pages

- [Privacy and GDPR Data Exports](../workflows/privacy-and-data-exports.md) — user-facing lifecycle.
- [Demo Data and Catalog Seeding](../workflows/demo-data-and-seeding.md) — commands and catalog seed modes.
- [Backend Core Runtime](core-runtime.md) — storage aliases and beat schedule.
- [Backend Data Model](../reference/data-model-backend.md) — ExportRequest/SeedBatch/SeedRecord constraints.
