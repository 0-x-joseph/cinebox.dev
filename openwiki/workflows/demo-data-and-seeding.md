---
type: workflow
title: Demo Data and Catalog Seeding
description: Django demo batch seeding and cleanup, the SeedBatch/SeedRecord ownership ledger, idempotency and tombstones, and the small/full AI catalog seed restore and download path.
tags: [seeding, demo-data, catalog, postgres, snapshots, operations]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-aeb130751573f902b32af591
    resource: repo://apps/ai/data/seed/00_init_test_db.sql
  - id: openwiki-source-60ea4ceeb86c298babae3cb0
    resource: repo://apps/ai/docker-compose.yml
  - id: openwiki-source-374c6a250af3012fde5a920c
    resource: repo://apps/ai/Makefile
  - id: openwiki-source-0c4c333da8d34b1da3c497dc
    resource: repo://apps/ai/README.md
  - id: openwiki-source-c365aafa3492e4db935425c5
    resource: repo://apps/ai/scripts/download_seed.py
  - id: openwiki-source-f26b2c9e25825c706f8b7591
    resource: repo://apps/ai/tools/weight_calibration/README.md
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
  - id: openwiki-source-3641e44aef067384d4965781
    resource: repo://backend/docker-compose.yml
  - id: openwiki-source-54c42b3fc23534d2132942d3
    resource: repo://docker-compose.ai-full.yml
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
  - id: openwiki-source-2c3f3e04e6559b07f187ac33
    resource: repo://makefile
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Demo Data and Catalog Seeding

CineBox has two independent seeding systems. The backend's `demo_data` app creates users, media, watchlists, follows,
ratings, posts, chats, notifications, and activity for a labeled demo batch. The AI service ships a pre-embedded catalog
seed that PostgreSQL restores into an empty AI data directory. They do not share data or transactions.

## Backend demo seed

### Ledger and idempotency

`SeedBatch` is the batch record (`label` unique, `configuration` JSON, timestamps). `SeedRecord` is the ownership ledger:
one row per object created by the batch, with a generic `(content_type, object_id)` target and a unique constraint on
that pair. The docstring is explicit: **reused real records are never registered** as seed-owned.

`seed_demo(label, users, seed, password)` runs inside `transaction.atomic`:

1. `SeedBatch.objects.get_or_create(label=...)`, then `select_for_update` the row.
2. If the batch already exists:
   - `completed_at` or `cleaned_at` set → return `(batch, False)` and make no changes.
   - neither set → raise `CommandError("Batch ... is incomplete; clean it up before reseeding.")`.
3. Otherwise create the batch, run all fixture creation, set `completed_at`, and return `(batch, True)`.

This makes a rerun with the same label a no-op, not a duplicate. A cleaned batch keeps its tombstone (`cleaned_at`), so an
automatic startup seed will not recreate data an operator intentionally removed. To recreate with the same name you must
remove the `SeedBatch` row or choose a new label.

The `seed_demo` command validates the label with `[a-z0-9][a-z0-9_-]{0,31}` and `--users` between 2 and 1000. The random
seed defaults to 42. Password is optional; without it users get an unusable password (no login). `DEMO_USER_PASSWORD` is
read by the command as an alternative to `--password`. Demo accounts use `@demo.invalid` emails and are marked verified;
never reuse a demo password outside a demonstration environment.

### What gets created

`DemoSeeder` (in `services.py`) builds:

| Area | Contents |
|---|---|
| Users | `users` personas named `demo_<label>_<handle><suffix>`, display names/bios, DiceBear avatar URLs, birth dates, backdated `date_joined` |
| Media | 16 real TMDB titles from `catalogue.py`; existing `(tmdb_id, media_type)` rows are reused and not ledger-owned |
| Watchlists | Three lists per user: a private default “My Watchlist”, plus public “Worth a rewatch” and “Weekend picks”; 5–10 items each with random statuses |
| Follows | Each user follows 3–7 others; follower/following counters are recomputed in bulk |
| Ratings/reactions | 10 media per user, ratings from 2.5–5.0, like/dislike derived from the rating |
| Posts | Two top-level discussions per user plus three replies each; thread `path`/`root`/`depth` built manually |
| Votes/notifications | Random post votes, follow/reply notifications, read state randomized; every seeded vote creates an `upvote` or `downvote` alert matching its value |
| Chats | Groups of four and direct pairs with six messages each |
| Activity | Synthetic rows with `context={"seed_batch": ..., "synthetic": True}` |

Bulk writes intentionally bypass model signals: demo activity must not enter the AI outbox, send mail, or broadcast
WebSocket events. The seeder constructs the derived state manually (thread paths, counters, notifications, read markers).
Because of this, `bulk_create` users do not get the `watchlists.signals` default list; the seeder creates the three lists
itself.

### Cleanup

`cleanup_seed --label <label> [--dry-run] [--prune-media]`:

- Refuses an unknown label.
- Deletes follow edges in both directions first (including real users' follows of demo users) so the counter receivers do
  not depend on deleted users.
- Deletes notifications targeting demo posts, messages from demo users, then ledger-owned notifications, votes,
  reactions, ratings, watchlist items/lists, participants, messages, conversations, posts, activities, email addresses, and
  users.
- Retains media by default; `--prune-media` deletes only seed-owned media with no remaining references.
- Sets `cleaned_at` and leaves the batch tombstone.
- `--dry-run` prints ledger counts and changes nothing.

## AI catalog seeds

The AI service ships two catalog datasets:

| Mode | Seed location | Container data dir | Approx. catalog |
|---|---|---|---|
| Standard | `apps/ai/data/seed/cinebox_seed.sql.gz` | `./data/pgdata` | ~6,284 titles |
| Full | `apps/ai/data/seed-full/cinebox_seed_full.sql.gz` | `./data/pgdata-full` (root override) or `./data/pgdata` (standalone full override) | ~32,671 titles |

PostgreSQL's `docker-entrypoint-initdb.d` mechanism runs the files only when the data directory is empty. The seed folder
also contains `00_init_test_db.sql`, which creates `cinebox_ai_test` and enables pgvector there. The SQL dump excludes
`conversations` and `interactions` table data in the `dump-seed` targets, so the seed is catalog data, not user history.

`make weights-calibrate` (from `apps/ai`) is a separate offline experiment, not a seed workflow: it reads catalog
embeddings, generates synthetic interaction data, and writes under the Git-ignored `data/weight_calibration/` directory.
It never restores into PostgreSQL or changes the served catalog.

### Small mode

`make up` starts the standard stack with `./data/pgdata` and `./apps/ai/data/seed`. A fresh volume restores
`cinebox_seed.sql.gz` automatically. The AI healthcheck waits for `catalog_items` to be non-empty, so `ai-api` does not
start against an empty database.

### Full mode and download

Root `make up-full` first runs `make -C apps/ai seed-download`, then Compose with `docker-compose.ai-full.yml`, which
mounts `./data/pgdata-full` and `./apps/ai/data/seed-full`.

`apps/ai/scripts/download_seed.py`:

- Defaults: repo `bneayoub/ft_transcendence`, tag `ai-seed-v2`, asset `cinebox_seed_full.sql.gz`, destination
  `data/seed-full/cinebox_seed_full.sql.gz`, with a built-in SHA-256.
- Checks an existing file's SHA-256 first and returns “cache hit” when it matches.
- Tries an anonymous public release download; on 401/403/404 falls back to the GitHub API with `GITHUB_TOKEN`/`GH_TOKEN`,
  stripping Authorization headers on cross-host/signed redirects.
- Falls back to `gh release download`, then prints authentication instructions.
- Downloads to a `.tmp` file and atomically renames only after checksum verification.

The seed is not a backup of live AI data. Restoring it replaces the vector catalog and does not carry users'
interactions/conversations.

## Commands

| Command | Effect |
|---|---|
| `docker compose exec -T api python manage.py seed_demo --label launch-demo --users 24` | Create a demo batch |
| `docker compose exec -T api python manage.py seed_demo --label launch-demo --users 24 --password '<demo-only>'` | Create demo users with a shared login password |
| `docker compose exec -T api python manage.py cleanup_seed --label launch-demo --dry-run` | Count ledger-owned rows |
| `docker compose exec -T api python manage.py cleanup_seed --label launch-demo` | Delete the batch, retain media |
| `docker compose exec -T api python manage.py cleanup_seed --label launch-demo --prune-media` | Also delete unreferenced seed-owned media |
| `make catalog-status` | Count AI `catalog_items` (its SQL hardcodes `cinesphere_ai`) |
| `make seed-download` | Download/verify the full AI seed |
| `make up-full` | Full catalog mode |
| `apps/ai` `make db-init` | Initialize catalog + ingest queue schema via `scripts/init_db.py` |
| `apps/ai` `make dump-seed` / `dump-seed-full` | Export the current catalog to the small/full gzip |

## Startup wiring caveat

The root `docker-compose.yml` passes `SEED_DEMO_DATA`, `SEED_DEMO_LABEL`, `SEED_DEMO_USERS`, and `DEMO_USER_PASSWORD` in
the shared backend environment anchor, but the root `migrate` service only runs `migrate` and
`bootstrap_bucket_policy`. It does **not** call `seed_demo`. The separate `backend/docker-compose.yml` does conditionally
run `seed_demo` after migration. In the root stack, run `seed_demo` explicitly (or use the backend-local Compose file if
that is your intended workflow).

## Resetting safely

- Backend demo data: prefer `cleanup_seed` over deleting users or volumes. It preserves real users and reused media.
- AI catalog: a seed restore only happens into an empty data directory. To reset, stop the stack and remove the relevant
  `data/pgdata` or `data/pgdata-full` directory; `make reset-data` removes all Compose volumes and is far broader than a
  catalog reset.
- Never delete `data/pgdata*` while `ai-db` is running.
- Demo passwords and `.env` secrets are local-only; do not ship them to a shared environment.

## Related pages

- [Operations and Troubleshooting](../reference/operations.md) — reset and inspection commands.
- [Deployment and Infrastructure](../architecture/infrastructure.md) — Compose volumes and startup ordering.
- [FastAPI AI Service Architecture](../architecture/ai-service.md) — catalog schema and ingestion pipelines.
- [Data Model Reference](../reference/data-model.md) — `SeedBatch`/`SeedRecord` constraints.
