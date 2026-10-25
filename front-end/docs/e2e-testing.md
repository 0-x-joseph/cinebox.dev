# CineBox end-to-end tests

## Installation and commands

This repository uses npm (`package-lock.json`), Next.js 16.4.1 App Router and
React 19. Existing `scripts/*.smoke.mjs` and `scripts/*.test.mjs` remain intact.
The new runner is `@playwright/test` 1.63.0, matching the existing `playwright`
dependency. No application selectors or routes were added for these tests.

```sh
npm ci
npx playwright install chromium
npm run test:unit
npm run test:e2e:mocked
npm run test:e2e                 # Both suites; live tests skip unless enabled
npm run test:e2e:ui
npm run test:e2e:headed
npm run test:e2e:report
```

On a Linux machine without browser libraries, install them with:

```sh
npx playwright install --with-deps chromium
```

This may require sudo for system packages. Without sudo, ask an administrator to
run `npx playwright install-deps chromium`, use an installed compatible Chromium
via `BROWSER_PATH=/absolute/path/to/chromium`, or run in the version-matched
`mcr.microsoft.com/playwright:v1.63.0-noble` container with this repository mounted,
`npm ci`, and a reachable frontend/backend. An installed browser still needs its
Linux shared libraries. Headed/UI modes require a display (or `xvfb-run` on CI).
Do not disable the browser sandbox or TLS verification as a dependency workaround.

The normal install is already recorded in package.json/package-lock.json. The
one-time command used to add the runner was:

```sh
npm install --save-dev @playwright/test@1.63.0
```

## Frontend and backend

`TEST_BASE_URL` defaults to `http://localhost:3000`. Playwright's `webServer`
starts `npm run dev -- --hostname localhost --port 3000` (host/port follow that
URL) and reuses an existing server outside CI. CI has two retries; local runs
have none. Both suites run in desktop Chromium and a Pixel 7 Chromium mobile
viewport. Mobile tests exercise the actual dock and expandable search; there is
no hamburger menu in this UI. Tests are single-worker to limit backend load.

To use a separately started or remote frontend:

```sh
TEST_BASE_URL=http://localhost:3000 E2E_EXTERNAL_SERVER=1 npm run test:e2e
```

For production-mode testing, start `npm run build` then `npm start` separately
and use `E2E_EXTERNAL_SERVER=1`. Google font downloads are required by the build.
The existing dev command loads `certificates/backend-tls.crt` through
`NODE_EXTRA_CA_CERTS` when available; see the repository's backend TLS setup.

Mocked tests need only Next.js. All `/backend/api/v1/**` browser requests are
intercepted; unknown API endpoints fail the test rather than silently contacting
the backend. External artwork can still be fetched, but assertions do not depend
on its availability.

Live tests need the real backend started separately. Configure `BACKEND_ORIGIN`
in the frontend's existing `.env` (see `.env.example`), e.g.
`http://localhost:8000`. Next proxies `/backend/api/v1/...` to Django's
`/api/v1/...` and preserves session/CSRF cookies. Do not append `/api/v1` to the
origin. The backend must allow the frontend origin for CSRF/cookie authentication
and have working auth, users, media/TMDB, posts, watchlists and search endpoints.
Its database must be migrated and movie data/search available. Backend workers,
cache and other services must be started according to the backend deployment.
This checkout contains **only a frontend Compose service**, so there is no
backend startup command here to invoke reliably. See [DOCKER.md](../DOCKER.md)
for connecting the frontend to the backend team's Compose network (`api:8000`).

## Live configuration and data safety

Create `.env.e2e.local` in this directory; it is ignored by Git and loaded by the
runner. It is separate from the frontend's `.env`. Shell environment variables
take precedence. Available settings are also documented in `.env.example`.

```dotenv
TEST_BASE_URL=http://localhost:3000
E2E_REAL_BACKEND=1
E2E_USERNAME=
E2E_PASSWORD=
E2E_MOVIE_ID=550
E2E_MOVIE_TITLE=Fight Club
E2E_PUBLIC_USERNAME=
E2E_PUBLIC_WATCHLIST_ID=
E2E_PUBLIC_WATCHLIST_NAME=
```

Fill username/password with a dedicated, verified test account supporting
password login, without MFA. Provision its normal default watchlist beforehand;
the mutation test requires that existing default and never modifies it. Use a
non-production backend. The optional public fixture settings identify an existing
public member and public watchlist for **read-only** checks. Movie ID is a TMDB
ID, not a database primary key; the title must match backend search exactly and
identify the same movie. The default is movie 550, Fight Club.

```sh
E2E_REAL_BACKEND=1 npm run test:e2e:live
# Or, with .env.e2e.local configured:
npm run test:e2e:live
# Run a single project or flow:
npm run test:e2e -- --project=live-chromium --grep 'dedicated account'
```

Missing live enablement, credentials or public fixture settings generate explicit
skips, not passing substitutes. Wrong credentials, unavailable services and broken
API contracts fail enabled tests. Login uses the UI and verifies `/users/me/`;
no tokens are injected. Each test gets a new browser context; authenticated state
is not saved to disk. `playwright/.auth`, reports, traces and screenshots are
ignored. Reports/traces may contain private session information; do not commit or
publish them indiscriminately.

Watchlist tests create a UUID-named private list through the real API for setup,
then add and remove a movie **through the UI**, reloading after both changes.
They never toggle the account's default saved state. Comment tests create a
UUID-named post through the UI, edit it, reload, and delete it. Teardown deletes
only IDs returned by successful creations in that test. It runs after assertion
failures too, and fails loudly with IDs if cleanup fails. Post responses are
captured immediately to register cleanup before subsequent UI assertions.
An interrupted process or lost creation response can still leave an `e2e-UUID`
record: review the test account and run artifacts before manually removing those
specific records. Tests never sweep records by prefix or delete existing data.

## What the suites verify

- `mocked/application.spec.ts`: public homepage/dock/search, protected guest
  routes, movie detail and guest actions, create/edit/reply/delete discussion
  behavior, top-right expiring feedback, public profile collections, and
  watchlist create/add/remove/delete with reloads against per-test in-memory API
  fixtures. Reload assertions prove frontend re-fetch/render behavior, **not
  database persistence**. Fixtures reset for every test and cannot touch user data.
- `live/application.spec.ts`: real public navigation/movie response and guest
  protection; real cookie login and reload; isolated watchlist/comment persistence;
  read-only public member/list display while signed in. No API routes are mocked.
- `scripts/*.test.mjs`: existing Node tests for chat API, text normalization,
  votes, SSE and watchlist-item normalization (`npm run test:unit`).

Assertions use accessible roles/labels and automatic waiting, with no fixed
sleeps. HTML reports are in `playwright-report/`; screenshots are retained on
failure and traces on the first retry. To collect a local trace explicitly:

```sh
npm run test:e2e:mocked -- --trace on
```

## Known application limitations

Public watchlist detail URLs (`/watchlists/:id`) are currently gated by
`AppNavigation.requiresLogin`, even though public visibility says guests can view
them and the detail component has a guest rendering path. Public member profiles
also require `usersApi.me()` before displaying another user's profile. The mocked
tests explicitly document these restrictions; they do **not** claim anonymous
public profiles or public list details work. Live public fixture coverage runs
signed in. These application behaviors were not changed as part of test setup.

Existing standalone smoke scripts are not automatically included in the new
runner. Some contain platform-specific browser paths, fixed sleeps or obsolete
expectations (e.g. `posts.smoke.mjs` expects a deleted-post placeholder and inline
alerts, which the app no longer renders). They need separate modernization;
this setup preserves them rather than silently treating them as passing coverage.

## Verification recorded on 2026-10-25

Commands actually run in this workspace:

```sh
npm install --save-dev @playwright/test@1.63.0
npm run test:unit
npx tsc --noEmit
npx eslint playwright.config.ts tests/e2e eslint.config.mjs
E2E_REAL_BACKEND=1 npm run test:e2e
```

Final combined browser run: **26 passed, 8 skipped, 0 failed** (34.4 seconds).
This comprises 22 mocked cases and 4 real-backend read-only cases across desktop
and mobile Chromium. The real backend returned Fight Club and a genuine 401 for
the guest session check. The 8 skipped cases were login/reload, watchlist
persistence, comment persistence and signed-in public fixtures in both viewports:
`E2E_USERNAME`, `E2E_PASSWORD`, and public fixture values were not provided.
Consequently, real authenticated mutations and their teardown are implemented
but **not yet verified against the backend**. No real records were created or
changed during these runs.

All 5 existing Node test files passed. TypeScript and targeted ESLint checks
passed. Early browser runs exposed missing mock endpoints and a menu-closing
transition race in the tests; explicit mocks and an auto-wait for closed menus
resolved them. The final run used no retries.

Chromium and its Linux dependencies were already usable from the local
Playwright cache; no browser download or sudo dependency installation was needed.
The execution sandbox initially blocked localhost sockets (`connect EPERM
127.0.0.1:3000`); approved execution outside that sandbox allowed the tests to
run against the existing local frontend. This was a sandbox networking issue,
not a missing Linux library. HTML output from the combined run is available via
`npm run test:e2e:report` until the next run replaces it.

## Console and session regression coverage

Optional session checks now send `X-Cinebox-Session-Probe: 1`. The frontend proxy
maps a backend 401 to a no-store 204 with `X-Cinebox-Session-State: guest` **only**
for identity GETs and token-renewal POSTs. The client still performs renewal and
handles the signed-out state explicitly. Login failures, protected-resource
errors, 403s, rate limits and server failures retain their original status.
`usersApi.me()` and the chat provider share the session probe; notification calls
check the session first and stop after sign-out. Guest media pages do not request
private saved/reaction state.

Regression tests cover the proxy's status restrictions, shared probes, renewal,
notification shutdown, featured-image loading, and hydration/image warnings.
The previous recorded guest 401 expectation is now a 204 guest-probe expectation;
ordinary unauthorized requests still return 401.

The image fixes make featured artwork and duplicate instances of that same
artwork eager, while unrelated recommendation cards remain lazy. Avatar markup
is consistent between server and client, with CSS handling reduced motion. The
landing button does not start its animated WebGL surface when reduced motion is
requested. The trailer no longer requests the unsupported `web-share` permission.
No console methods are globally suppressed; genuine proxy failures remain logged.

The global development TLS bypass was removed. The ignored local
`certificates/backend-tls.crt` was refreshed from the configured loopback backend,
and a separate Node process successfully reached it with certificate validation
enabled. Restart an already-running `npm run dev` process to load that certificate
and clear the old process-wide TLS setting. Other developers need their own
trusted backend certificate; this machine's ignored certificate is not committed.

A fresh browser audit of `/`, `/discover`, `/media/movie/550` and `/login` reported
no console warnings/errors with reduced motion enabled. Authenticated production
accounts and every external service/browser combination were not audited.

Final follow-up run: `E2E_REAL_BACKEND=1 npm run test:e2e` completed with
**30 passed, 8 skipped, 0 failed** in 36.9 seconds. The skips still require live
credentials/public fixtures. All 6 Node test files, TypeScript, targeted ESLint
and `git diff --check` passed. Open the updated report with
`npm run test:e2e:report`.
