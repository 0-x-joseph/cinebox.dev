# Cinebox API — Postman Desktop tests

Executable API tests for **every endpoint** of the `ft_transcendence` backend,
run against the project's **real Docker Compose stack** with the values from the
repository `.env` (PostgreSQL, Redis x3, SeaweedFS S3, Daphne, nginx TLS,
Celery worker/beat, TMDB, the AI gateway, OAuth apps and SMTP).

No request is mocked and no test client is used. The collection is generated from
the application's own route inventory so it cannot silently drift.

## Files

| Path | Committed | Purpose |
| --- | --- | --- |
| `Cinebox.postman_collection.json` | yes | Collection v2.1, grouped and ordered (see `coverage.json` for the exact count) |
| `environments/Compose.example.postman_environment.json` | yes | Safe template (no secrets) for flags/paths |
| `environments/Compose.local.postman_environment.json` | **no** (gitignored) | Private fixture credentials, created by `prepare:fixtures` |
| `fixtures/avatar.png` | yes | 32x32 image for the real avatar upload/delete flow |
| `coverage.json` | yes | Every operation mapped to its requests, or an explicit boundary-only guard |
| `inventory.json` | yes | Route inventory dumped from the running API container |
| `scripts/*.js` | yes | Pre-request (cookies, CSRF, TOTP) and test (assertions) scripts |
| `tools/*.py`, `tools/run.cjs` | yes | Fixture/inventory/generation/CLI harness |

## Requirements

- `backend/.venv` (Python 3.14) for the three `tools/*.py` helpers; they only use
  the standard library plus `docker compose` and (for the avatar fixture) Pillow.
- Node 18+ with npm, for Newman (CLI runs) — not needed to import the collection.
- Postman Desktop (v10+) for the GUI runs.
- The Compose stack running and reachable at `{{base_url}}` (default
  `https://localhost`, self-signed certificate; Newman passes `--insecure`).

## Postman Desktop

1. Import `Cinebox.postman_collection.json` (drag it into Postman).
2. Import `environments/Compose.local.postman_environment.json`. If it does not
   exist yet, generate it first (below).
3. Open the environment selector (top-right) and choose **Cinebox — Compose
   local (private fixtures)**.
4. In Settings → General, turn **SSL certificate verification OFF** (the Compose
   nginx uses a self-signed dev certificate).
5. Run the **collection** (not a single folder). Requests execute in order, so
   login precedes protected calls and cleanup runs last.

Cookies are managed by the pre-request script (Postman's cookie jar is disabled),
so several independent actors (`owner`, `attacker`, `other`, `mfa`, `reset`,
`recovery`) each keep their own jar. CSRF is sent for cookie-authenticated
writes, matching the SPA. The scripts are **inlined into every request** (the
collection defines its own `prerequest`/`test` scripts), so nothing depends on a
script file being present at import time.

## CLI (same collection, same environment)

```bash
cd postman
npm install                 # once: Newman 6.x
npm run prepare:fixtures    # seeds marked accounts into the Compose DB, no secrets exported
npm run generate            # refresh collection + coverage from the live route inventory
npm run check:coverage      # fails if any operation lost coverage
npm test                    # executes the collection against {{base_url}}
npm test -- "01 — Authentication, sessions and email policy"   # one folder (triage only)
```

Folder runs skip the setup folders, so requests that depend on earlier captures
will be skipped or fail. Use them to investigate a specific area; run the whole
collection for a clean pass.

`npm run prepare:fixtures` creates seven clearly-marked accounts
(`pm_owner_*`, `pm_attacker_*`, `pm_other_*`, `pm_mfa_*`, `pm_reset_*`,
`pm_pending_*`, `pm_recovery_*`) in the Compose database, prints the generated
`reset` confirmation token and a `sessionid` for the session-bridge request, and
writes only those values into the gitignored environment file. `.env` values
(secrets, DB passwords, SMTP keys) are **never** copied into the collection or
environment. Re-running it adds a new batch; earlier `pm_*` users remain in the
Compose database.

## What the collection verifies

- **Bootstrap** — real health/readiness, OpenAPI JSON, Prometheus metrics,
  password logins for the actors each folder needs.
- **Auth/session** — HttpOnly cookie login with no token in the body, refresh,
  CSRF and untrusted-Origin denial, the real Django-session → JWT bridge,
  password-reset confirm with a live token, password change and revocation of the
  old access and refresh tokens.
- **Profiles** — public profile reads, protected `email`/`is_staff` fields,
  **real** avatar upload to SeaweedFS and deletion.
- **Media** — the configured TMDB integration (details, search, discover,
  trending, genres), with one real `media_id` captured for downstream flows.
- **Watchlists** — full lifecycle, cross-user 403 guards, and privacy-revocation
  checks on the previously cached per-user and by-media collections.
- **Posts/reactions/ratings** — create, edit, foreign-edit 403, reply, votes,
  media reactions, ratings (including invalid-rate 400).
- **Social/notifications** — follow, counts, inbox, cross-user 404s, block
  behavior (follow revocation, private note not leaked to the blocked user).
- **Chat** — direct/group creation, participant-only history (403 for others).
- **GDPR** — real Celery-built, S3-stored export download (attachment +
  `no-store`), foreign-export 404s, revoke.
- **TOTP** — enroll, challenge login, recovery codes (including a replay of the
  same code that must fail), deactivate. Passkey options/negative paths are
  executed; real WebAuthn completion is optional.
- **AI gateway** — anonymous `401` guard on every method, plus unreachable-upstream
  `502` behavior for both the REST proxy and the SSE chat relay.
- **AI proxy** — anonymous identity guard (`401`) on every method plus optional
  authenticated upstream calls.
- **OAuth** — real provider redirects and callback guard behavior.
- **Guards** — every remaining operation is still exercised with an
  unauthenticated/unknown-id request at its documented failure status, including
  optional slash aliases, so nothing is left untested.

## Conditional and interactive requests

Requests with a conditional flag are skipped (Postman shows "SKIPPED") unless the
environment flag is `true`; skipped requests do not fail the run.

| Flag | Default | What it needs |
| --- | --- | --- |
| `enable_tmdb_tests` | `true` | Working `TMDB_API_KEY` in `.env` |
| `enable_ai_upstream` | `false` | The **separate** AI service deployment must be running at `AI_SERVICE_URL`. It is not part of this Compose project, so upstream-success assertions are off by default; the always-on AI requests instead verify the anonymous `401` guard and the clean `502` for an unreachable upstream. |
| `enable_mail_tests` | `false` | `mail_test_recipient` you control; **sends real email** through the configured SMTP (Resend) |
| `enable_interactive_tests` | `false` | WebAuthn ceremony; supply `webauthn_registration_response` from a real browser |
| `enable_mfa_tests` | `true` | Nothing extra; off only if you want to skip the TOTP/passkey folder |

Regardless of the AI flags, these always run: the `401` identity guard for
`GET/POST/PUT/DELETE /api/v1/ai/analytics`, and the 502 boundary checks that
assert an unreachable upstream returns a generic `{"detail": "AI service proxy
error"}` without leaking `Errno`, traceback or internal hostnames.

Mail is never sent to an address the collection invents: set
`mail_test_recipient` to your own inbox or leave mail tests off.

## Known limits

- WebSockets (`/ws/chat/…`, `/ws/presence/`) are not HTTP endpoints and cannot
  run in Postman; they are verified by the backend test suite and the earlier
  live-assessment probes, not here.
- The Django admin and dj-control-room panels are only checked as
  unauthenticated redirect/403 boundaries; authenticated panel workflows require
  a staff session and are out of scope for these tests.
- The collection asserts response contract, status, privacy and performance
  bounds; it does not measure load or fuzz payloads.

## Latest verified result

Full run against the live Compose stack through `https://localhost`:

```text
requests:   535
assertions: 1521
failed:     0
```

Conditional requests that did not run in that pass (mail, interactive WebAuthn,
AI upstream success) are reported by Newman as `SKIPPED`, not as passes.

## Defects this collection found (and now guards)

Running against the real stack surfaced two application issues, both fixed and
covered by regression tests plus requests here:

1. **Slashless aliases skipped CSRF on cookie-issuing auth endpoints.**
   `POST /api/v1/auth/mfa/verify` (no trailing slash) resolved to the library's
   plain view instead of the project's CSRF-protected one. Reproduced on the
   Compose stack: valid MFA credentials + `Origin: https://attacker.invalid`
   + no CSRF header returned `200` and set authentication cookies. `mfa/verify`,
   `mfa/totp/activate` and the passkey login pair are now routed with
   slash-optional patterns so both spellings get the same policy. Guarded by
   `Alias guard POST /api/v1/auth/mfa/verify/` and the MFA folder.
2. **`/api/v1/ai/chat/` hung on an unreachable AI service.** The SSE relay
   committed to `200 text/event-stream` and raised inside the generator, so
   clients waited until timeout. It now connects before streaming and returns the
   same clean `502` as the REST proxy, and neither AI response leaks internal
   `Errno`/hostname detail. Covered by the AI folder's 502 boundary requests.

See `../docs/security/` for the earlier penetration-test findings this collection
also guards against (password-revocation, login CSRF, block/privacy revocation).