---
type: architecture
title: Next.js Frontend Architecture
description: Hub for the Next.js App Router client — routing, same-origin proxy, session model, component organization, styling, tests, and links to detailed frontend pages.
tags: [frontend, nextjs, react, architecture, proxy, cookies]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-6be4859da2e407b024535dfa
    resource: repo://front-end/app/backend/%5B...path%5D/route.ts
  - id: openwiki-source-6b213f6f85e7340b0668480f
    resource: repo://front-end/app/globals.css
  - id: openwiki-source-e3237866ad37f4a88b97489a
    resource: repo://front-end/app/layout.tsx
  - id: openwiki-source-e833bddd25d81e1780ae2822
    resource: repo://front-end/app/media-image/%5B...path%5D/route.ts
  - id: openwiki-source-a8fc5a8047a7e0a4a11e830a
    resource: repo://front-end/app/media/%5BmediaType%5D/%5BtmdbId%5D/page.tsx
  - id: openwiki-source-33c4107d42f4386a1b6709c0
    resource: repo://front-end/app/page.tsx
  - id: openwiki-source-8bc98b2070f71bf31f553043
    resource: repo://front-end/components.json
  - id: openwiki-source-5b94de6b464e6a68b9bb0add
    resource: repo://front-end/components/navigation/app-navigation.tsx
  - id: openwiki-source-a49e0a27ad074ecf4e1531e7
    resource: repo://front-end/components/ui/button.tsx
  - id: openwiki-source-7656f39c014d290eb282d913
    resource: repo://front-end/docs/e2e-testing.md
  - id: openwiki-source-b8b593e10d898f01bfbf5e07
    resource: repo://front-end/lib/auth-api.ts
  - id: openwiki-source-21cef7bd06f725a6e3215af7
    resource: repo://front-end/lib/auth-session.ts
  - id: openwiki-source-2288c53a0d0538b44a4f707e
    resource: repo://front-end/next.config.ts
  - id: openwiki-source-7f38ac314ca8826ad4d1b878
    resource: repo://front-end/package.json
  - id: openwiki-source-a52d471ee609ccbbb67c29e8
    resource: repo://front-end/playwright.config.ts
  - id: openwiki-source-a546fc6aa935d9140e11fad4
    resource: repo://front-end/tsconfig.json
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Next.js Frontend Architecture

`front-end/` is the CineBox web client: Next.js 16.4.1 App Router on React 19, strict TypeScript, Tailwind CSS 4, and
locally vendored shadcn-style primitives. It renders the landing page, authenticated home, discovery, media details and
discussions, profiles, watchlists, AI chat, user messaging, analytics, and auth flows. The browser never calls Django
directly; every API request goes through a same-origin Next.js route handler.

This page is the **hub**. Detailed behavior lives in:

| Area | Page |
|---|---|
| Route map, `/backend`, `/media-image`, OAuth redirects, rewrites | [Frontend Routing and Proxy](../frontend/routing-and-proxy.md) |
| cookieFetch, refresh, CSRF, every `lib/` client | [Frontend Session and API Clients](../frontend/session-and-api-clients.md) |
| Landing/home/discover/media/discussion UI | [Frontend Home, Discover, and Media Pages](../frontend/home-discover-media.md) |
| Profile, account security, analytics, watchlists | [Frontend Profile, Social, and Watchlists](../frontend/profile-social-watchlists.md) |
| AI chat vs user messaging, SSE/WebSocket UI | [Frontend Chat and Messaging UI](../frontend/chat-messaging-ui.md) |

## Runtime shape

```mermaid
flowchart LR
    Browser["Browser"] -->|"HTTPS"| Next["Next.js :3000 / App Router"]
    Next -->|"/backend/[...path]"| Proxy["Same-origin route handler"]
    Proxy -->|"BACKEND_ORIGIN"| Django["Django API :8000"]
    Next -->|"/media-image/[...path]"| TMDBProxy["TMDB image proxy"]
    TMDBProxy -->|"image.tmdb.org"| TMDB["TMDB"]
    Next -->|"rewrite /ws/*"| Django
    Next -->|"rewrite /avatars/*, /static/*"| Django
```

`next.config.ts` sets `output: "standalone"` and `skipTrailingSlashRedirect: true`, rewrites `/ws/*` to
`BACKEND_WS_ORIGIN` (falling back to `BACKEND_ORIGIN`), rewrites `/avatars/*` and `/static/*` to the backend/S3 origin, and
limits remote images to `image.tmdb.org` and `cdn.slate.fr`.

## Route map

| Route | Entry component | Purpose |
|---|---|---|
| `/` | `HomeExperience variant="landing"` | Public landing/intro |
| `/home` | `HomeExperience variant="home"` | Authenticated home |
| `/discover` | `DiscoverExperience` | Search/genre discovery (`?q=`) |
| `/for-you` | redirect | Alias to `/foryou` |
| `/foryou` | `ForYouExperience` | Personalized recommendations |
| `/media/[mediaType]/[tmdbId]` | `MediaDetails` | Details, providers, cast, ratings, discussion |
| `/users/[username]` | `ProfilePage` | Public/own profile |
| `/users/[username]/watchlists` | `WatchlistLibrary` | User lists |
| `/watchlists`, `/watchlists/[id]` | `WatchlistLibrary` / `WatchlistDetail` | Own lists / list detail |
| `/profile`, `/profile/analytics` | `ProfilePage` / `ProfileAnalytics` | Profile/account/security/exports; taste analytics |
| `/chat` | `ChatPage` | AI RAG chat |
| `/chat-user` | `MessagingExperience` | Direct/group user messaging |
| `/login` | `AuthExperience` | Login/register/MFA/passkeys/OAuth |
| `/password-reset`, `/password-reset/confirm/[uid]/[token]`, `/email/confirm/[key]` | auth/reset pages | Recovery and verification |
| `/privacy`, `/terms` | `LegalPage` | Legal copy |
| `/backend/[...path]`, `/media-image/[...path]` | route handlers | API and image proxies |

## The same-origin model

`app/backend/[...path]/route.ts` maps paths to `/api/v1/<path>/` (adding the trailing slash), preserves query/body,
strips `host`/`content-length`, rewrites `Set-Cookie` paths to `/backend<path>`, handles OAuth redirects manually, expires
legacy `sessionid` cookies on fresh social login, converts optional 401 probes to 204, and preserves SSE with
`no-cache, no-transform` and `x-accel-buffering: no`. `app/media-image/[...path]/route.ts` accepts only the allowlisted
TMDB sizes `w300`, `w500`, `w780`, `w1280`, `original` and caches successful images for seven days.

`lib/auth-session.ts` is the session primitive:

- JWTs remain in HttpOnly cookies; JS reads only `csrftoken`.
- Unsafe methods get `X-CSRFToken`; the CSRF cookie is primed through `account-confirm-email/`.
- A 401 triggers one single-flight refresh through `auth/token/refresh/`, then one retry.
- `getSession()` deduplicates pending `users/me/` probes, and `sessionChanged()` broadcasts
  `auth-session-changed`.
- Each probe carries a `sessionVersion`. `sessionChanged()` increments it, drops the cached promise, and any in-flight
  probe from the previous version is discarded: its callers transparently receive the result of a fresh `getSession()`.
- Components do not share a global auth context; they subscribe to that event.

Full details: [Frontend Routing and Proxy](../frontend/routing-and-proxy.md) and
[Frontend Session and API Clients](../frontend/session-and-api-clients.md).

## Component organization

| Directory | Contents |
|---|---|
| `components/auth` | `AuthExperience`, fields, provider icons |
| `components/chat` | AI chat workspace/streaming, poster cards, provider |
| `components/messaging` | Conversation list, thread, composer, presence |
| `components/discover` | Circular/accordion galleries, masonry, depth carousel, genre menu |
| `components/home` | Landing/home dashboard, trending rails, discovery sections |
| `components/media` | Details, community/personal ratings, discussion, composer, recommendations |
| `components/profile` | Editor, public profile, analytics, security, blocks, exports, posts/ratings |
| `components/watchlist` | Library provider, list forms/dialogs, title actions |
| `components/navigation` | Nav, notifications, profile menu, footer |
| `components/ui` | Vendored shadcn/base primitives and animation components; `AppLink` wraps `next/link` with prefetch off by default |
| `components/landing`, `components/legal` | Intro effects and legal shell |

Tailwind 4 is CSS-first in `app/globals.css` (no `tailwind.config`); feature layouts use CSS Modules. `components.json`
records the shadcn `base-nova` style, neutral variables, and Lucide icons. The shadcn CLI is intentionally not installed
because of a vulnerable transitive dependency; `app/shadcn-utilities.css` is copied from shadcn 4.23.0. Motion uses
`framer-motion`, GSAP, Lenis, Swiper, and OGL.

## Feature surfaces

- **Home/discover:** `home-discovery.ts`, `media-api.ts`, galleries, search, detail normalization, `/media-image` URLs,
  ratings, discussion and recommendations. See [Home, Discover, and Media](../frontend/home-discover-media.md).
- **Profile/social/watchlists:** profile editing including first/last name, avatar upload or removal, account security
  (MFA/passkeys; the password form is hidden when `has_password` is false), analytics, data exports, follow/block,
  watchlist library/detail. See [Profile, Social, and Watchlists](../frontend/profile-social-watchlists.md).
- **Chat:** `/chat` consumes SSE (`conversation_id`, `sources`, `message`) and stores history in localStorage; `/chat-user`
  uses REST plus WebSocket with heartbeat, reconnect, optimistic sends, and presence. See
  [Chat and Messaging UI](../frontend/chat-messaging-ui.md).

## Tests and quality

| Command | Scope |
|---|---|
| `npm run check` | Prettier check, ESLint `--max-warnings=0`, strict `tsc --noEmit` |
| `npm run test:unit` | Node test runner over `scripts/*.test.mjs` |
| `npm run test:e2e:mocked` | Playwright mocked Chromium + Pixel 7 |
| `npm run test:e2e:live` | Playwright live projects; requires backend credentials |
| `npm run build` | Production build |
| `npm run lint` | ESLint only |

Playwright lives in `playwright.config.ts` (`testDir: ./tests/e2e`, one worker, mocked/live desktop/mobile projects,
automatic Next dev server unless `E2E_EXTERNAL_SERVER=1`). Legacy `scripts/*.smoke.mjs` checks remain separate. CI runs
only `npm run lint` and `npm run build`; the unit/typecheck/E2E commands are local. See
[Testing and Quality Gates](../reference/testing.md).

## Related pages

- [Frontend Routing and Proxy](../frontend/routing-and-proxy.md)
- [Frontend Session and API Clients](../frontend/session-and-api-clients.md)
- [Frontend Home, Discover, and Media Pages](../frontend/home-discover-media.md)
- [Frontend Profile, Social, and Watchlists](../frontend/profile-social-watchlists.md)
- [Frontend Chat and Messaging UI](../frontend/chat-messaging-ui.md)
- [Security and Authentication Model](security.md)
