# Live local API penetration test: cycle 2

**Date:** 2026-10-17 · **Branch:** `security-hardening`
**API:** `http://127.0.0.1:18765` · **Transport:** real HTTP and WebSocket sockets

## Environment and scope

This run used the actual Django/DRF application served by Daphne, a fresh
PostgreSQL 16 container and a fresh Redis 7 container. Accounts, watchlists,
blocks, follows, conversations, notifications and exports were created through
the HTTP API. A real WebSocket sent a message; an actual generated export was
downloaded and decompressed. The only database seed was one synthetic movie.
No DRF test client or mocked view/service was used for the live probes.

The [live application model](live-model.yaml) extends the first assessment.
Scope was cross-user authorization and privacy-state transitions, with baseline
JWT/CSRF checks. The probe discovered 120 OpenAPI paths; that is discovery, **not
a claim that every path or parameter was tested**.

Isolation/configuration differences:

- All published services bind to loopback; the database/cache containers have
  unique names and disposable storage. No existing containers/volumes are used.
- `.env` loading is disabled. Only lab credentials, accounts and files are used.
- External OAuth is unconfigured; TMDB/AI point at an unreachable loopback port.
- Email goes to local files. Export/avatar storage is filesystem-backed, not S3.
- Celery export tasks execute eagerly; no scheduler/production worker is started.
- API traffic is plain local HTTP, so Secure cookies are disabled **in the lab
  only**. Deployment settings remain secure by default. No nginx/TLS claim is made.

## Findings

### SEC-004: Blocked users regain followers-only access — Medium

**Precondition:** a normal authenticated account that another user has blocked.

Observed live sequence, captured in `live-evidence.json`:

1. Owner creates followers-only watchlist `FOLLOWERS-SECRET-3734f3da` (ID 24).
2. Owner blocks attacker with `POST /api/v1/social/blocks/` → `201`.
3. Attacker sends `POST /api/v1/social/toggle-follow/396facb8-791a-4374-88e4-fcaa333336a9/`
   with `{}` and their own cookies/CSRF → `200`, `{"status":"followed"}`.
4. Attacker sends `GET /api/v1/watchlist/24/` → `200`, including
   `"name":"FOLLOWERS-SECRET-3734f3da"`.

The watchlist was never public or previously visible to that attacker. This is a
block/privacy bypass, not merely a stale copy of formerly public data.

**Cause:** follow creation ignored blocks; follower-only visibility trusted any
Follow row even if a block also existed; blocking retained old follows.

**Fix:** refuse new follows for blocked pairs, remove existing follows in both
directions on block, and check blocks in the watchlist visibility query itself.
Follow/block writes lock the same user rows in deterministic order. Reads also
handle legacy Follow+Block combinations, so existing inconsistent rows cannot
override a block. Public watchlists remain public, including to guests.

**Compatibility:** blocking now removes follows in both directions, updates their
counters, and prevents re-following until the block is removed. Unblocking does
not automatically restore past follows. No schema migration is required.

### SEC-005: Blocker notes disclosed to blocked accounts — Medium

1. Owner creates a block with `"reason":"PRIVATE-NOTE-3734f3da"`.
2. Blocked account sends `GET /api/v1/social/blocks/blockers/`.
3. Response is `200` and includes `"reason":"PRIVATE-NOTE-3734f3da"`.

**Impact:** another person's block note is returned to its subject. The existing
GDPR data policy already excludes these notes as other people's data; this fix
makes the REST boundary explicit too. Severity depends on what users put in the
note; this run proved disclosure of a synthetic note, not real-world PII theft.

**Fix:** use a separate blocker-list serializer that exposes identity/timestamp
metadata but no reason. The author retains their note in `/social/blocks/list/`.
The request schema now explicitly describes `reason` as private.

**Compatibility:** `reason` is removed from the **blockers** response only.

### SEC-006: Cached collections ignore visibility revocation — Low

1. Owner creates public watchlist 23, `REVOKED-3734f3da`, containing the lab movie.
2. Attacker warms `/watchlist/user/lab_owner_3734f3da/` and
   `/watchlist/by-media/990001_movie/`.
3. Owner sends `PATCH /api/v1/watchlist/23/` with `{"visibility":"private"}`.
   Response confirms `"visibility":"private"`.
4. Both attacker collection requests still return `200` with watchlist 23 marked
   `"visibility":"public"`, including its name and item count.

**Impact limit:** this proves stale, previously public metadata remains visible
after revocation (up to the five-minute collection TTL). It does **not** prove
access to newly private content or a private-list detail bypass. Low-priority
privacy hardening, not a high-severity data breach.

**Fix:** revalidate current database visibility and relationships before returning
cached per-user/by-media collection entries. Detail/items/stats/search share the
current visibility check. Cache entries are data, not an authorization decision.
This also covers unfollow/block revocation and old cached entries without a broad
cache flush. Ordinary non-security metadata may still follow its existing TTL.

## Proof and negative controls

Three complete pre-fix runs used fresh account triplets. Each completed **31
checks / 55 HTTP-or-WebSocket exchanges**, consistently failing the same five
assertions corresponding to the three issues above. The original unit regression
run also failed all eight newly added tests (12 failing assertions/subtests).

Durable, credential-redacted before/after request/response evidence:
[`live-evidence.json`](live-evidence.json). HTTP responses retain their original
request IDs and timestamps. Raw local captures are
`/tmp/opencode/live-api-before-{2,3,4}.json`.
Captured credentials are redacted, not real deployment secrets; the probe script
recreates all account/session setup and sends the exact requests over sockets.

Under the tested requests, the following unauthorized access was **not found**:

- Unsigned JWT, corrupt JWT and refresh-token-as-access attempts (`401`).
- Login/refresh without valid CSRF (`403`), retesting the previous cycle's fixes.
- Cross-user private-watchlist GET/PATCH/DELETE/items/stats/search/add (`403`).
- Cross-user chat history (`403`), with a working owner WebSocket/message control.
- Cross-user export detail/download/link/revoke (`404`), with a real owner download.
- Cross-user notification updates and legacy username-based inbox access (`404`).

These are bounded negative results, not proof that every variant is safe. No
SQLi, XSS, SSRF, OAuth-provider, S3-policy, MFA-brute-force, denial-of-service,
browser-engine, or deployed-proxy assessment is claimed here.

## Post-fix verification

- Restarted the actual API with the repaired code and fresh PostgreSQL/Redis.
- **Three post-fix live runs: 35/35 checks passed in each**, 61 HTTP/WebSocket
  exchanges per run. All original privacy failures were closed. Four additional
  checks covered password change on an open real WebSocket (`4401`), old access
  replay (`401`), old refresh replay with valid CSRF (`401`), and successful fresh
  login despite revoked browser cookies (`200`).
- **Full PostgreSQL suite: 621 tests passed, no skips**, including row-locking
  tests skipped on SQLite in cycle 1. Artifact:
  `/tmp/opencode/live-postgres-full-final.txt`.
- All eight new privacy regression tests pass. The social test package's custom
  `load_tests` hook was updated so these tests run in the full suite, not just
  when explicitly selected.
- Ruff lint/format and diff-whitespace checks passed. Bandit reported no
  medium/high findings or scan errors at the configured `-ll` threshold.

Current live instance (left running for local inspection):

```text
API:     http://127.0.0.1:18765/api/v1/health/live/
Schema:  http://127.0.0.1:18765/api/v1/schema/?format=json
Runtime: /tmp/opencode/cinebox-security-eyqc33s5/
Log:     /tmp/opencode/cinebox-security-lab-patched.log
```

The current synthetic instance can be stopped with:

```sh
kill -TERM "$(cat /tmp/opencode/cinebox-security-eyqc33s5/launcher.pid)"
```

Raw post-fix captures are `/tmp/opencode/live-api-after-{1,2,3}.json`. Earlier
partial probe attempts were corrected for response-envelope handling before the
three complete pre-fix runs; they are not counted as complete assessments.

## Reproduce locally

Prerequisites: the backend `.venv`, Docker access, and cached/downloadable
`postgres:16-alpine` and `redis:7-alpine` images. Run from `backend/`:

```sh
# Terminal 1: real loopback API; prints the private runtime directory
.venv/bin/python scripts/security_lab.py

# Terminal 2: create fresh accounts and execute the bounded live probe matrix
.venv/bin/python scripts/probe_security_api.py \
  --output /tmp/opencode/live-api-recheck.json

# Unit/API regressions (separate test databases, not the live lab database)
sh scripts/test-security.sh apps.social apps.watchlists --verbosity 1
```

Stop Terminal 1 with Ctrl-C, or send SIGTERM to the launcher PID recorded in its
runtime directory's `launcher.pid`. The launcher terminates its Daphne child and
stops **only its own** named containers. Synthetic runtime files remain for
inspection. Do not run this settings module on a deployment or expose the lab.

See [cycle 1](assessment.md) for earlier authentication findings and the broader
remaining backlog. No commit, push or deployment was performed in this cycle.
