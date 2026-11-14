---
type: workflow
title: Privacy and GDPR Data Exports
description: The ExportRequest lifecycle, private SeaweedFS archive storage, presigned email links, access checks, purge scheduling, and the separate AI-service data export/import contract.
tags: [gdpr, privacy, data-export, seaweedfs, presigned-urls, celery]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-fa83d3cd5ddfecf4cca77f3e
    resource: repo://apps/ai/app/api/routes/data_transfer.py
  - id: openwiki-source-208cf73a2e35f85c942730ed
    resource: repo://apps/ai/app/services/data_transfer.py
  - id: openwiki-source-8d54416d1ce5dff0463cf19d
    resource: repo://backend/apps/activity/services.py
  - id: openwiki-source-938b8c71f455f109611c72e1
    resource: repo://backend/apps/gdpr/exceptions.py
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
  - id: openwiki-source-97e04711b96681c627ec19a9
    resource: repo://backend/apps/users/management/commands/bootstrap_bucket_policy.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-169d4b19787cc046586f7313
    resource: repo://front-end/components/profile/data-exports.tsx
  - id: openwiki-source-b35bb237916f69d49b13f4cc
    resource: repo://front-end/lib/gdpr-api.ts
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---

# Privacy and GDPR Data Exports

CineBox has two related but separate export paths. The Django `apps.gdpr` app builds a private gzip-JSON archive of the
user's application data and stores it in SeaweedFS. The AI service exposes its own `/ai/data/export` and `/ai/data/import`
routes for interactions and conversations. The Django archive does **not** query the AI service, so it does not contain
AI chat history or AI interaction rows.

## ExportRequest lifecycle

`ExportRequest` has a UUID primary key, owner, `status` (`pending`, `ready`, `failed`), `storage_key`, `size_bytes`,
`expires_at`, `created_at`, `completed_at`, and `error`. Expiry is computed from `expires_at`; it is not a status value.

```mermaid
stateDiagram-v2
    [*] --> pending: POST /gdpr/
    pending --> ready: build succeeds
    pending --> failed: queue failure / build retries exhausted
    ready --> [*]: download / email link
    ready --> [*]: expires_at passes -> purge
    failed --> [*]: expires_at passes -> purge
    pending --> [*]: expires_at passes -> purge
    pending --> [*]: revoke
    ready --> [*]: revoke
    failed --> [*]: revoke
```

### Request

`POST /api/v1/gdpr/` (authenticated, no body):

1. Locks the user row (`select_for_update`) to serialize concurrent requests.
2. If an unexpired `pending` export exists, returns it instead of creating another.
3. Creates a `pending` row with `expires_at = now + GDPR_EXPORT_TTL_HOURS` (default 1 hour, measured from request time).
4. Logs `export_requested` and queues `build_export` on commit.
5. Returns `202` with metadata. If queueing fails, the row is marked failed and the response is `503`.

The archive’s lifetime starts when the request is created, not when the build completes. A slow build can therefore
finish with little time remaining; `build` fails an already-expired request.

### Build

`build_export` is a Celery task with `max_retries=3`, a 900-second hard limit, and an 840-second soft limit; retries use
`30 * 2**retries` seconds. `ExportService.build`:

1. Loads the request; missing → `{"status":"missing"}`, already ready → `already_ready`, failed → `failed`.
2. If expired before building, marks failed and returns `expired`.
3. `ExportStorageService.store` collects data, builds the gzip archive, and uploads it to the private
   `gdpr-private-data` prefix.
4. Re-locks the row and marks it ready only if it is still pending and unexpired; if another worker won or it expired,
   the uploaded object is discarded.

A DB failure after upload triggers `discard`, which attempts immediate deletion and falls back to the Celery
`delete_export_object` task.

### Download and email link

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/v1/gdpr/` | List own exports (metadata only, no storage key/error) |
| POST | `/api/v1/gdpr/` | Request/deduplicate a pending export |
| GET | `/api/v1/gdpr/<uuid>/` | Status; polling does not write activity |
| GET | `/api/v1/gdpr/<uuid>/download/` | Stream archive as `personal-data-<user>-<export>.json.gz`; `Cache-Control: no-store` |
| POST | `/api/v1/gdpr/<uuid>/link/` | Queue an email with a presigned URL; returns max TTL |
| DELETE | `/api/v1/gdpr/<uuid>/revoke/` | Delete object then row |

Errors: pending download/link → `202`; failed → `409`; expired or missing file → `410`; no account email → `409`;
storage/task failure → `503`; another user's UUID → `404` (not `403`, so existence is not leaked).

`request_link` requires the export ready and unexpired, an account email, and computes
`min(GDPR_PRESIGNED_URL_TTL, remaining export lifetime)`. It logs `export_link_requested`, queues
`send_export_link_email` after commit, and returns the maximum TTL. The worker:

1. Rechecks ready/unexpired/email.
2. Recomputes the TTL (so the link cannot outlive the export).
3. Generates a presigned GET URL.
4. Sends the email with a warning that the link grants full access.
5. Logs `export_link_emailed` and queues a deduplicated in-app notification.

The URL is never returned by the API. Anyone holding it can download until it expires or the object is deleted. Email
delivery failures retry up to 3 times with backoff; notification retries do not resend the email.

## Archive format

`ExportStorageService.build_archive` produces gzip-compressed JSON:

```json
{
  "generated_at": "2026-11-10T…",
  "schema_version": 1,
  "data": {
    "profile": {},
    "emails": [],
    "connected_accounts": [],
    "linked_login_count": 0,
    "two_factor_devices": [],
    "activity": [],
    "posts": [],
    "messages": [],
    "notifications": [],
    "connections": {},
    "watchlists": [],
    "preferences": [],
    "reactions": {}
  }
}
```

`ExportCollectorService` includes:

| Section | Contents |
|---|---|
| `profile` | id, username, email, names, display name, bio, date of birth, language, timezone, privacy flag, verification, legacy avatar URL, date_joined, last_login, last_active, timestamps |
| `emails` | allauth email addresses with verified/primary flags |
| `connected_accounts` | provider, uid, login/join timestamps, allowlisted provider profile fields (`picture`, `avatar_url`, `image_url`, `logo_url`) |
| `linked_login_count` | Count of social tokens; token values are not exported |
| `two_factor_devices` | Method, name, created/last-used timestamps; no TOTP secrets |
| `activity` | Event type, timestamp, session id, properties, context |
| `posts` | Post id, title, body (null when soft-deleted), media id, timestamps |
| `messages` | Conversations the user participates in, with only messages **sent by that user** |
| `notifications` | Type, read state, timestamp, actor username |
| `connections` | Following/followers/blocked/blocked-by usernames and timestamps (no block reason) |
| `watchlists` | List metadata plus item media id/status/added_at |
| `preferences` | Per-media rating (1–5) and timestamps |
| `reactions` | Media reactions and post votes |

It intentionally does not export password hashes, raw OAuth tokens, TOTP secrets, Django sessions, AI interactions, or AI
conversations. Activity `context` does include stored request metadata (IP, user agent, referrer, path, session key).

## Private storage and presigning

`STORAGES["gdpr_exports"]` points at the same SeaweedFS bucket under `location="gdpr-private-data"`, with
`querystring_auth=True` and a 3600-second query expiry. Objects are named
`<first-16-hex-of-user-uuid>/<export-uuid>/<random>.json.gz`.

The bucket policy grants anonymous reads only on `avatars/*` and `static/*`; `gdpr-private-data/*` is excluded. Access is
only through:

- the authenticated `download` view (server-side storage read), or
- a presigned GET URL generated by `ExportStorageService.presigned_url`, which uses boto3 against
  `SEAWEEDFS_PUBLIC_URL`, path-style addressing, and the application S3 credentials.

The URL is a bearer capability for its TTL. Revoking the export deletes the object, so an unexpired URL stops working; a
download already in progress cannot be recalled.

## Purge and orphan behavior

`purge_expired_exports` runs every 300 seconds (`CELERY_BEAT_SCHEDULE`), deletes up to 100 expired rows per run, and
deletes the object before the row. `_purge` catches `ExportUnavailable` and skips that row, so a storage outage leaves the
row for the next run. If object deletion succeeds but the DB delete fails, the row remains and a later purge retries the
(now idempotent) object delete before removing the row. A failure to build after the export object was uploaded discards
the object.

`DELETE /revoke/` is available for any status and deletes the object then the row immediately. It is not a recall of a
completed download.

## Frontend

`components/profile/data-exports.tsx` (inside `/profile`) uses `lib/gdpr-api.ts`:

- Lists exports and polls every 5 seconds while any is pending.
- “Request data export” calls `POST /gdpr/` and disables while a pending export exists.
- “Download archive” fetches the authenticated endpoint and saves a blob as `cinebox-export-<id>.json.gz`.
- “Email download link” calls the link endpoint; the UI only says the email was queued.
- “Delete export” requires confirmation and calls revoke.
- Expired rows are labeled Expired and Download/Email are disabled; failed rows show a retry message.

## AI-service data transfer (separate)

The FastAPI service has its own per-user routes, authenticated by `X-Internal-Auth` and scoped to the verified token
subject:

| Method | Path | Behavior |
|---|---|---|
| GET | `/ai/data/export?data_type=all|interactions|conversations&format=json|csv|xml` | Returns an attachment of up to 1000 interactions and/or 1000 conversation rows |
| POST | `/ai/data/import?format=json|csv|xml` | Validates and bulk-inserts interactions/conversations for the verified user |

- Import overrides every row's `user_id` with the token's user id (`target_user_id`), so a caller cannot import data for
  another user; a `user_id` field is still required by validation.
- Validation accepts only `movie`/`tv`, known interaction actions, ratings 0–10 only for `rate`, UUID conversation ids,
  and roles `user`/`assistant`/`system`.
- Export is capped at 1000 rows per data type; there is no pagination.
- These AI exports are not merged into the Django GDPR archive. A complete personal-data request currently requires the
  Django export plus a separate AI `/ai/data/export` call (typically through the gateway/operator tooling).

## Related pages

- [Security and Authentication Model](../architecture/security.md) — private storage and access rules.
- [Operations and Troubleshooting](../reference/operations.md) — purge/requeue commands.
- [API Endpoint Reference](../reference/api-endpoints.md) — GDPR and AI data routes.
- [Data Model Reference](../reference/data-model.md) — `ExportRequest` fields/indexes.
