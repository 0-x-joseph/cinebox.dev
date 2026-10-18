# Backend security assessment: cycle 1

**Date:** 2026-10-17 · **Branch:** `security-hardening`
**Starting commit:** `f5820fd` · **Target:** local `backend/`

This is an internal, source-assisted assessment, not a certification or a complete
penetration test. Testing used disposable Django test databases and synthetic
accounts. No deployed hosts, real users, live OAuth providers, mail recipients,
or storage objects were tested. Existing `.env`, `.secrets/`, `slides/`, and the
development database were not edited.

The [application model](application-model.yaml) records the boundaries and initial
hypotheses. The first domain was authentication lifecycle, cookie issuance, and
profile identity changes. Findings below have local request/state evidence, not
just scanner matches. Severity labels are internal priorities, not bounty ratings.

## Confirmed findings and fixes

### SEC-001: Old JWTs and open sockets survive password recovery — High

**Prerequisite:** attacker already possesses a valid victim JWT or authenticated
socket. This does not demonstrate how the original credential was stolen.

1. Sign in as synthetic user A; retain the original access/refresh cookies.
2. Change A's password through `POST /api/v1/auth/password/change/` with
   `old_password`, `new_password1`, and `new_password2`.
3. Replay the original access token against `GET /api/v1/users/me/`.
4. Replay the original refresh cookie against `POST /api/v1/auth/token/refresh/`;
   use the newly set access cookie against the same profile endpoint.
5. Separately, connect A and B to their chat, change A's password, and send a
   private message from B to the still-open A socket.

**Before:** profile requests returned A's identity, refresh restored access, and
the old socket received `"body": "Private after recovery"`. Changing the password
did not recover control of these authenticated channels.

**Cause:** JWTs were not password-bound; refresh did not check password revocation;
WebSocket authentication only ran on connection and used a separate user lookup.

**Fix:** enable SimpleJWT `CHECK_REVOKE_TOKEN`, apply its user/revocation checks to
refresh and WebSocket authentication, and revalidate sockets before inbound
frames and outbound events. Invalid credentials return `401` or close `4401`.
Tests additionally cover password reset, deleted/disabled accounts, legacy
tokens without the binding claim, and successful re-login after revocation.

### SEC-002: Credential-entry routes allow login CSRF — Medium

**Prerequisite:** attacker knows credentials for an account they control and
causes a browser to submit a cross-origin form to the API.

1. Obtain a refresh token for synthetic user B.
2. From a fresh CSRF-enforcing client, submit a multipart form to
   `POST /api/v1/auth/token/refresh/` with `refresh=<B's token>`,
   `Origin: https://attacker.invalid`, and no CSRF header/cookie.
3. Follow with `GET /api/v1/users/me/` using the response cookies.
4. Repeat against `POST /api/v1/auth/token/` with B's username/password and
   against registration with an attacker-chosen username/email/password pair.

**Before:** refresh and password login returned `200`, set an access cookie, and
the subsequent profile request identified B. Registration accepted the forged
request with `201` and a user response (registration uses allauth's Django session,
not the JWT cookie pair). Refresh also accepted a refresh cookie
without a CSRF header after the access cookie was removed.

**Impact:** account/session confusion: the victim can be placed in the attacker's
account and enter private activity/messages there. This is not demonstrated
victim-account takeover or a CORS response-reading vulnerability.

**Fix:** explicitly enforce Django's CSRF checks on cookie-issuing password login,
registration, refresh, MFA verification and passkey-login views, independently
of access-cookie authentication. Credential-entry views ignore stale JWTs and
instead validate submitted credentials. The existing session exchange retains
its session authentication and CSRF enforcement.

**Validation limit:** cross-origin form requests and cookie follow-up were tested
with DRF's CSRF-enforcing HTTP client, not an end-to-end browser/deployed proxy.
Passkey/MFA wrappers provide sibling-route protection; no separate WebAuthn
cryptographic bypass is claimed.

### SEC-003: Profile PATCH silently changes account email — Medium

**Prerequisite:** a normal authenticated account; no password, email proof or
special role is required for the PATCH.

1. Sign in as A, whose email is `user@test.dev`.
2. Send `PATCH /api/v1/users/me/` with
   `{"email":"attacker@example.invalid"}`.
3. Read the stored user email; repeat with B's verified email, `other@test.dev`.

**Before:** both requests returned `200` with
`{"message":"User updated successfully"}` and persisted the submitted email.
This violated the endpoint's already-documented read-only email contract and
bypassed the identity-management flow. Independent allauth email records were
not updated by this direct model write.

**Fix:** mark `email` read-only in `UserMeSerializer`. PATCH ignores it, consistent
with the existing API documentation, while other profile edits still work.
No email-change workflow was added. No OAuth/reset account-takeover chain is
claimed without a separate reproduction.

## Evidence and reproduction

Observed pre-fix markers and provenance are preserved in [evidence.yaml](evidence.yaml).
The original six REST probes were reproduced in three fresh test runs. The
login/registration sibling and open-socket probes were also captured before
their corresponding fixes. Tests assert the **secure** behavior, so the original
code fails them and the hardened code must pass.

From `backend/`, with the existing `.venv` installed:

```sh
# Focused authentication-boundary and WebSocket tests
sh scripts/test-security.sh

# Entire application/core test suite, also using disposable SQLite databases
sh scripts/test-security.sh apps core --parallel 4 --verbosity 1

.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/bandit -c pyproject.toml -r apps core manage.py -ll
poetry audit --json
```

The runner supplies non-deployment credentials, disables the PostgreSQL host,
uses unreachable loopback service URLs, and invokes Django's test runner. The
test database is created/destroyed separately from `db.sqlite3`; test cache and
channel layers are in memory. This is test isolation, not an OS network sandbox.

### Verification results

- Full application/core suite: **613 tests, OK (2 skipped)** on disposable
  SQLite databases with four workers. The skipped tests require PostgreSQL's
  `SELECT ... FOR UPDATE`; PostgreSQL concurrency behavior remains unverified.
- Focused regression suite: **37 tests passed**, including 18 new HTTP boundary
  tests and three new WebSocket revocation tests.
- Complete authentication suite: 114 passed; profile/export suites: 58 passed.
- Ruff lint and formatting: passed.
- Bandit at the repository's `-ll` threshold: no medium/high findings or scan
  errors. Low-severity observations are outside that threshold, not dismissed
  as proven safe.
- `poetry audit --json`: returned `"vulnerabilities": []`; the lock was fresh and
  unchanged. This is the scanner's result, not proof that every dependency is safe.
- YAML evidence/model parsing and shell-script syntax checks: passed.

Test/scanner output remains under `/tmp/opencode/security-hardening-*`. The
passing full-suite artifact is `security-hardening-full-final.txt`; earlier
serial runs were superseded (two hit a 120-second tool limit, and one was stopped
after a registration-test assertion was corrected). Upstream registration creates
an allauth session, not an access cookie; the corrected positive test verifies
that session can be exchanged for JWT cookies with valid CSRF.

## Deployment / client compatibility

- Existing JWTs lack the password-binding claim and become invalid. Users must
  sign in again after deployment. No schema migration or secret rotation needed.
- Before login, registration, MFA/passkey login or refresh, obtain the CSRF
  cookie (e.g. `GET /api/v1/health/live/`) and echo it as `X-CSRFToken`.
  Continue to send credentials with browser requests. A bearer header does not
  exempt a cookie-issuing endpoint from CSRF.
- Refresh still works with an expired/revoked access cookie, provided the refresh
  token is current and CSRF is valid. Password recovery invalidates both tokens.
- An open chat/presence socket closes `4401` on its next activity after credential
  expiry/revocation. Refresh and reconnect; cookies on an established connection
  do not change when the browser refreshes them. There is no proactive idle-socket
  shutdown timer. Each frame/event now incurs an authentication database lookup.
- Profile PATCH can no longer change email, matching the documented contract.
- No deployment, commit, or push was performed by this assessment.

## Remaining assessment backlog (not confirmed vulnerabilities)

1. MFA challenge replay, single-use semantics, recovery-code management and
   throttling across password, MFA, passkey and reset routes.
2. Multi-account ownership/privacy matrix for chat, exports, notifications,
   watchlists and private profiles, including cache invalidation and blocks.
3. AI proxy path normalization, endpoint allowlists, upstream identity scoping
   and handling of upstream errors. No upstream AI service was assessed.
4. Avatar/file parser limits, storage policies, export-link lifetimes and
   revocation, and deployment-only proxy/origin/storage exposure.
5. PostgreSQL/Redis integration, concurrency, browser/proxy CSRF checks, frontend
   reconnect behavior and load impact of WebSocket revalidation.

No SQL injection, XSS, SSRF, OAuth account takeover, or full authorization audit
is claimed by this cycle. Passing tests/scanners do not prove their absence.
