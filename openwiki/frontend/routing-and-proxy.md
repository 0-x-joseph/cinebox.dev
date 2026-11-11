---
type: reference
title: Frontend Routing and Proxy
description: Complete App Router map, server/client boundaries, same-origin /backend proxy behavior, cookie/OAuth/session handling, /media-image proxy, next.config rewrites, and build/runtime env caveats.
tags: [frontend, nextjs, app-router, proxy, cookies, oauth, routes]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T23:48:54.228Z
sources:
  - id: openwiki-source-6be4859da2e407b024535dfa
    resource: repo://front-end/app/backend/%5B...path%5D/route.ts
  - id: openwiki-source-d273996f6baa164e95382c5a
    resource: repo://front-end/app/discover/page.tsx
  - id: openwiki-source-e3237866ad37f4a88b97489a
    resource: repo://front-end/app/layout.tsx
  - id: openwiki-source-e833bddd25d81e1780ae2822
    resource: repo://front-end/app/media-image/%5B...path%5D/route.ts
  - id: openwiki-source-a8fc5a8047a7e0a4a11e830a
    resource: repo://front-end/app/media/%5BmediaType%5D/%5BtmdbId%5D/page.tsx
  - id: openwiki-source-33c4107d42f4386a1b6709c0
    resource: repo://front-end/app/page.tsx
  - id: openwiki-source-ba5c91819ee37e6597c79399
    resource: repo://front-end/app/users/%5Busername%5D/page.tsx
  - id: openwiki-source-ac0e0fca2e028f53c50116b5
    resource: repo://front-end/Dockerfile
  - id: openwiki-source-2288c53a0d0538b44a4f707e
    resource: repo://front-end/next.config.ts
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# Frontend Routing and Proxy

The Next.js App Router app serves pages and owns two route handlers: `/backend/[...path]` for API traffic and
`/media-image/[...path]` for TMDB images. All browser API calls are same-origin so HttpOnly cookies, CSRF, OAuth
redirects, and SSE work without CORS.

## Route table

| Route | Entry | Rendering | Auth expectation |
|---|---|---|---|
| `/` | `HomeExperience variant="landing"` | Client component under server page | Public; session-aware CTA |
| `/home` | `HomeExperience variant="home"` → `HomeDashboard` | Client | UI redirects guests to `/login`; API enforces |
| `/discover` | `DiscoverExperience` | Server page resolves `?q=`, client component | Public |
| `/for-you` | `redirect("/foryou")` | Server | Public redirect |
| `/foryou` | `ForYouExperience` | Client | Recommendations API requires session; UI gates |
| `/media/[mediaType]/[tmdbId]` | `MediaDetails` | Server validates params, client component | Public; ratings/actions vary |
| `/users/[username]` | `ProfilePage` → `SocialProfile` | Server resolves username, client component | Public; private requires auth |
| `/users/[username]/watchlists` | `WatchlistLibrary` | Server resolves username, client | Public/visible lists |
| `/watchlists` | `WatchlistLibrary` | Client | Guest sees public/trending; owner tools need auth |
| `/watchlists/[id]` | `WatchlistDetail` | Server validates numeric id, client | Read visibility; writes owner-only |
| `/profile` | `ProfilePage` → `AccountProfile` | Client | Auth required; UI handles 401 |
| `/profile/analytics` | `ProfileAnalytics` | Client | AI endpoint auth |
| `/chat` | `ChatPage` (ChatProvider) | Client | AI chat requires session |
| `/chat-user` | `MessagingExperience` | Client | User messaging requires session |
| `/login` | `AuthExperience` | Client | Public; redirects authenticated users |
| `/password-reset` | reset request form | Client | Public |
| `/password-reset/confirm/[uid]` | reset fallback | Client | Public |
| `/password-reset/confirm/[uid]/[token]` | reset confirm | Client | Public |
| `/email/confirm/[key]` | `AuthExperience initialMode="verify"` | Server resolves/decodes key, client | Public |
| `/privacy`, `/terms` | `LegalPage` | Server/client shell | Public |
| `/backend/[...path]` | route handler | Server | Forwards browser auth |
| `/media-image/[...path]` | route handler | Server | Public image proxy |

`app/layout.tsx` wraps everything in `ThemeProvider`, `LibraryProvider`, `ChatProvider`, `CineboxIntro`,
`AppNavigation`, and `SiteFooter`. `/chat` still renders inside the provider but uses the expanded workspace; other pages
show a floating AI chat launcher.

Server components resolve `params`/`searchParams` with `await params`, validate identifiers, and pass simple props to
client components. Auth is not enforced in server components; the UI handles 401/guest states and the API is
authoritative.

## `/backend` proxy

`app/backend/[...path]/route.ts` exports GET/POST/PUT/PATCH/DELETE. It reads `BACKEND_ORIGIN` at request time.

### Path normalization

- Strips leading/trailing `/` from the joined path.
- If the clean path starts with `api/`, backend path is `/<clean>/`.
- Otherwise backend path is `/api/v1/<clean>/`.
- Empty path → `/`.
- Query string is preserved.

So `/backend/users/me` → `${BACKEND_ORIGIN}/api/v1/users/me/`, and `/backend/api/v1/...` is passed through with the
trailing slash added.

### Request headers/body

- Copies request headers, removes `host`, `content-length`, `x-cinebox-session-probe`.
- Buffers the body with `arrayBuffer()` for non-GET/HEAD.
- `fetch` uses `cache: "no-store"` and forwards `request.signal`.
- Redirect mode is `manual` only for paths starting `api/v1/auth/social/`; everything else follows redirects.

### Response and cookies

- Auth responses get `cache-control: no-store`.
- `set-cookie` headers are removed and re-appended individually from `headers.getSetCookie()`.
- Cookie `Path` is rewritten: `/` stays `/`; any other path becomes `/backend<path>` (e.g.
  `/api/v1/auth/` → `/backend/api/v1/auth/`).
- Starting a fresh Google/42 login expires legacy `sessionid` cookies at `/` and `/api/v1/auth/` to avoid a stale
  duplicate shadowing the OAuth state.
- `content-length`, `content-encoding`, `transfer-encoding`, and `connection` are stripped after body handling.
- `text/event-stream` gets `cache-control: no-cache, no-transform` and `x-accel-buffering: no`; the body is streamed.
- Network errors → 502 JSON envelope; aborted requests → 499.

### OAuth redirects

For social login/callback paths:

- If the login response is non-OK and has no `Location`, return `303 /login?social=error`.
- On callback with a `Location`, inspect the destination path: `/signup` or `/email-verification-sent` become
  `/login?social=incomplete`; all other completions become `/login?social=callback`.
- This keeps provider callbacks on the frontend origin so cookies/session are retained.

### Session probes

If the request carries `X-Cinebox-Session-Probe: 1` and the response is 401 for either:

- `GET /api/v1/users/me/`
- `POST /api/v1/auth/token/refresh/`

the proxy consumes the body and returns `204` with `X-Cinebox-Session-State: guest`. This distinguishes “signed out”
from a real authorization/server failure. `lib/auth-session.ts` converts that 204 back into an internal 401 for session
logic.

A missing personal rating (`GET /api/v1/preferences/media/<id>/my-rate/` 404) is also converted to 204 as an optional
empty value. All other 404s remain 404.

## `/media-image` proxy

`app/media-image/[...path]/route.ts`:

- Allows only sizes `w300`, `w500`, `w780`, `w1280`, `original`.
- Requires the remaining path to match `^[a-zA-Z0-9/_-]+\.(jpg|jpeg|png|webp)$`.
- Fetches `https://image.tmdb.org/t/p/<size>/<path>` with `cache: "force-cache"`.
- Returns upstream content type, `Cache-Control: public, max-age=604800, stale-while-revalidate=86400`.
- Invalid paths → 400; upstream failure → upstream status or 502.

`lib/media-api.ts` rewrites TMDB/relative image URLs into this route. Non-TMDB absolute URLs are left unchanged.

## `next.config.ts`

```ts
output: "standalone"
skipTrailingSlashRedirect: true
```

Rewrites:

- `/ws/:path*` → `${BACKEND_WS_ORIGIN || BACKEND_ORIGIN}/ws/:path*/`
- `/avatars/:path*` → `${BACKEND_ORIGIN}/avatars/:path*`
- `/static/:path*` → `${BACKEND_ORIGIN}/static/:path*`

Remote image allowlist: `image.tmdb.org/t/p/**` and `cdn.slate.fr/uploads/store/**`.

### Build-time vs runtime

- The `/backend` route handler reads `BACKEND_ORIGIN` at **runtime**; the Docker build does not need it.
- `next.config.ts` evaluates its rewrites when Next builds/starts the config. The frontend Dockerfile passes no
  `BACKEND_ORIGIN`/`BACKEND_WS_ORIGIN` build args, so the standalone image built without them has no `/ws`, `/avatars`, or
  `/static` rewrites. In the root deployment nginx serves those paths directly, so this is fine; a standalone frontend
  deployment must set them at build time or front the app with nginx.
- There are no `NEXT_PUBLIC_*` variables in the app.

## Build and test commands

From `front-end/`:

```bash
npm ci
npm run dev        # next dev
npm run build      # next build
npm run start      # next start
npm run lint
npm run typecheck
npm run check      # format:check + lint + typecheck
npm run test:unit  # node --test scripts/*.test.mjs
npm run test:e2e:mocked
npm run test:e2e:live
```

Docker uses a multi-stage `node:22-bookworm-slim` build, `npm ci`, `npm run build`, then copies `.next/standalone`,
`.next/static`, and `public` into a non-root `node` runtime and runs `node server.js` on 3000. CI only runs lint/build;
unit/typecheck/E2E are local unless added. See [Testing and Quality Gates](../reference/testing.md).

## Related pages

- [Next.js Frontend Architecture](../architecture/frontend.md)
- [Frontend Session and API Clients](session-and-api-clients.md)
- [Authentication and Account Lifecycle](../workflows/authentication.md)
- [Configuration Reference](../reference/configuration.md)
