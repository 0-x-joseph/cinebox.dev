---
type: architecture
title: Next.js Frontend Architecture
description: Route structure, same-origin backend proxy, cookie-session handling, API client modules, component organization, and test setup of the Next.js App Router frontend under front-end/.
tags: [frontend, nextjs, react, proxy, authentication, cookies]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T22:11:38.356Z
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
generated: { by: "opencode", at: "2026-11-10T22:11:38.356Z" }
---

# Next.js Frontend Architecture

`front-end/` is the CineBox web client: a Next.js 16.4.1 App Router application on React 19 with strict TypeScript,
Tailwind CSS 4, and locally vendored shadcn-style primitives. It renders the public landing page, authenticated home,
discovery, media details and discussions, profiles, watchlists, AI chat, user messaging, analytics, and the auth flows.
The browser never talks to Django directly; every API call goes to a same-origin Next.js route handler that proxies the
request.

## Rendering and runtime shape

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart LR
    Browser["Browser"] -->|"HTTPS"| Next["Next.js :3000<br/>App Router"]
    Next -->|"/backend/[...path]"| Proxy["Route Handler<br/>same-origin API proxy"]
    Proxy -->|"BACKEND_ORIGIN"| Django["Django API :8000"]
    Next -->|"/media-image/[...path]"| TMDBProxy["TMDB image proxy"]
    TMDBProxy -->|"image.tmdb.org"| TMDB["TMDB"]
    Next -->|"rewrite /ws/*"| Django
    Next -->|"rewrite /avatars/*, /static/*"| Django
```

`next.config.ts` sets `output: "standalone"` for container builds and `skipTrailingSlashRedirect: true` so Django's
trailing-slash URLs are preserved without a 308 hop. It rewrites:

- `/ws/:path*` to `BACKEND_WS_ORIGIN` (falling back to `BACKEND_ORIGIN`) for the Channels WebSocket handshake.
- `/avatars/:path*` and `/static/:path*` to the backend/S3 origin so images and admin/Swagger assets resolve through the
  same public host.
- Remote images are limited to `image.tmdb.org` and `cdn.slate.fr` in `images.remotePatterns`.

`app/layout.tsx` wraps every page in `ThemeProvider` (system dark/light), `LibraryProvider` (watchlist/reaction state),
`ChatProvider` (AI chat state), `CineboxIntro` (landing sequence), `AppNavigation`, and `SiteFooter`. Fonts are Space
Grotesk and Geist Mono loaded through `next/font/google` with `preload: false`.

## The `/backend` proxy

`app/backend/[...path]/route.ts` exports GET, POST, PUT, PATCH, and DELETE and forwards to `${BACKEND_ORIGIN}`. Its
behavior is the core integration contract:

| Concern | Implementation |
|---|---|
| Path mapping | `foo/bar` → `/api/v1/foo/bar/`; paths already starting with `api/` are passed as `/<path>/`; empty path → `/` |
| Query and body | Query string preserved; body buffered for non-GET/HEAD methods; `host` and `content-length` stripped |
| Cookies | `Set-Cookie` is stripped and re-appended with `Path` rewritten to `/backend<original path>` (or `/`), keeping session/refresh/CSRF cookies scoped to the proxy |
| OAuth redirects | For `/api/v1/auth/social/*`, redirects use `redirect: "manual"`; callbacks are rewritten to `/login?social=callback`, incomplete signups to `/login?social=incomplete`, and provider failures to `/login?social=error` |
| Legacy session cookies | Starting a new Google/42 login expires stale root and `/api/v1/auth/` `sessionid` cookies that would otherwise shadow the OAuth state |
| Session probes | A request carrying `X-Cinebox-Session-Probe: 1` that receives 401 from `users/me/` or `auth/token/refresh/` is converted to a 204 with `X-Cinebox-Session-State: guest` |
| Optional 404s | A missing personal rating (`preferences/media/<id>/my-rate/`) becomes 204 instead of failing the page |
| SSE | `text/event-stream` responses get `cache-control: no-cache, no-transform` and `x-accel-buffering: no`; the body is streamed |
| Failures | Network errors return a 502 JSON envelope; aborted requests return 499 |

`app/media-image/[...path]/route.ts` is a separate allowlisted proxy for TMDB images. Only sizes `w300`, `w500`, `w780`,
`w1280`, and `original` are accepted, the remaining path must match `[a-zA-Z0-9/_-]+.(jpg|jpeg|png|webp)`, and successful
responses are cached for seven days with `stale-while-revalidate=86400`.

## Cookie sessions and CSRF

`lib/auth-session.ts` is the single session primitive. It deliberately does not expose a React context or store tokens:
the JWTs live in HttpOnly cookies and JavaScript only reads Django's `csrftoken` cookie.

- `cookieFetch(path, init, retry, sessionProbe)` calls `/backend/api/v1/<path>` with `credentials: "same-origin"` and
  `cache: "no-store"`.
- Unsafe methods get an `X-CSRFToken` header from `csrfHeaders()`. If the CSRF cookie is absent, `csrfHeaders()` first
  calls `/backend/api/v1/auth/account-confirm-email/` to make Django issue it.
- On a 401, `cookieFetch` performs one single-flight refresh through `auth/token/refresh/` (shared `refreshing` promise),
  retries the original request once, and otherwise returns a synthetic 401 with a "session expired" message.
- `getSession()` deduplicates concurrent `users/me/` probes through a shared promise and returns `null` for guests.
- `sessionChanged()` clears legacy local-storage tokens, writes an `auth-session-event` timestamp, and dispatches the
  `auth-session-changed` DOM event. Navigation, home, watchlist, chat, messaging, profile, and rating components subscribe
  to that event rather than sharing a global auth store.

`lib/auth-api.ts` wraps the auth endpoints (`token`, MFA verify, passkeys begin/complete, register, resend/verify email,
password reset, change password, logout) and parses the standard envelope into typed results. `exchangeSocialSession()`
posts to `auth/session/` after an OAuth callback.

## Route map

| Route | Entry component | Purpose |
|---|---|---|
| `/` | `HomeExperience variant="landing"` | Public landing page and intro |
| `/home` | `HomeExperience variant="home"` | Authenticated home dashboard |
| `/discover` | `DiscoverExperience` | Search and genre discovery; reads `?q=` |
| `/for-you` | redirect | 308-style alias to `/foryou` |
| `/foryou` | `ForYouExperience` | Personalized AI recommendation feed |
| `/media/[mediaType]/[tmdbId]` | `MediaDetails` | Movie/TV details, providers, cast, recommendations, discussion |
| `/users/[username]` | `ProfilePage` | Public or own profile |
| `/users/[username]/watchlists` | `WatchlistLibrary` | A user's public/visible lists |
| `/watchlists` | `WatchlistLibrary` | Signed-in user's lists |
| `/watchlists/[id]` | `WatchlistDetail` | List contents and item status |
| `/profile` | `ProfilePage` | Own profile and account settings |
| `/profile/analytics` | `ProfileAnalytics` | AI taste analytics dashboard |
| `/chat` | `ChatPage` (chat provider) | Conversational AI recommendation chat |
| `/chat-user` | `MessagingExperience` | Direct/group user messaging with WebSocket presence |
| `/login` | `AuthExperience` | Login, registration, MFA, passkeys, OAuth |
| `/password-reset` | reset request form | Password reset entry |
| `/password-reset/confirm/[uid]`, `.../[token]` | reset confirm | Token-based password reset |
| `/email/confirm/[key]` | `AuthExperience initialMode="verify"` | Email verification landing |
| `/privacy`, `/terms` | `LegalPage` | Legal copy |
| `/backend/[...path]` | route handler | API proxy |
| `/media-image/[...path]` | route handler | TMDB image proxy |

Server components handle route params (`await params`) and validate identifiers before rendering; for example, the media
page rejects non-`movie`/`tv` types and non-positive-integer TMDB ids with `notFound()`, and the watchlist page rejects
non-numeric ids. Search params are resolved similarly on `/discover`.

## API client modules

`lib/` holds one typed client per backend area. All of them build on `cookieFetch` or `authenticatedRequest`, so refresh,
CSRF, and error-envelope handling stay consistent.

| Module | Backend area |
|---|---|
| `auth-api`, `auth-session` | Login, registration, MFA, passkeys, OAuth exchange, refresh, session probe |
| `users-api`, `social-api` | Profiles, avatars, follow/block, followers/following |
| `media-api`, `media-ratings-api`, `library-api` | Details, search, discover, genres, ratings, reactions |
| `posts-api`, `community-api` | Discussion threads, votes, media reactions, ratings summary, blocks |
| `watchlist-api`, `watchlist-events` | Lists, items, statuses, visibility, change events |
| `preferences` via `media-ratings-api` | Per-user rating reads/writes |
| `notifications-api` | Inbox, unread count, read state |
| `messaging-api`, `messaging-socket` | Conversations, messages, WebSocket client |
| `chat-api`, `chat-markdown`, `sse` | AI chat history, SSE parsing, markdown normalization |
| `recommendations-api` | For-you feed and similar-title requests |
| `analytics-api`, `gdpr-api` | Taste profile and data export lifecycle |
| `form-validation` | Zod schemas shared by auth, profile, and passkey forms |

`lib/sse.ts` parses `event:`/`data:` frames; `lib/chat-api.ts` decodes the chat conversation history envelope and
normalizes citation sources. `lib/media-api.ts` centralizes TMDB image URL construction through the local
`/media-image/` proxy.

## Component organization

Components are grouped by feature rather than by generic type:

| Directory | Contents |
|---|---|
| `components/auth` | `AuthExperience`, field primitives, provider icons; owns login/register/reset/verify/MFA/passkey UI |
| `components/chat` | AI chat workspace, streaming response rendering, poster cards, chat provider |
| `components/messaging` | User-to-user conversation list, thread, composer, presence state |
| `components/discover` | Circular gallery, accordion gallery, masonry, depth carousel, genre menu, scroll stack |
| `components/home` | Landing/home dashboard, trending rails, discovery sections, for-you rail, bento and scroll animations |
| `components/media` | Details, community ratings, discussion thread, post composer, recommendations, personal rating |
| `components/for-you` | Personalized recommendation feed |
| `components/profile` | Profile editor, public profile, analytics, security, block controls, data exports, posts/ratings |
| `components/watchlist` | Library provider, list forms, dialogs, title actions, detail view |
| `components/navigation` | App navigation, notifications, profile menu, footer |
| `components/ui` | Vendored shadcn/base primitives and animation components (button, card, dialog, chart, tooltip, carousels, etc.) |
| `components/landing`, `components/legal` | Intro/landing effects and legal page shell |

Styling is CSS-first Tailwind 4 (`@import "tailwindcss"` in `app/globals.css`, no `tailwind.config`), with feature-scoped
CSS Modules for complex layouts. `components.json` records the shadcn `base-nova` style, neutral base color, CSS variables,
and `lucide` icons. `app/shadcn-utilities.css` is copied from shadcn 4.23.0 with its MIT notice; the shadcn CLI is
intentionally not installed because of a vulnerable transitive dependency. Motion comes from `framer-motion`, GSAP,
Lenis, Swiper, and OGL.

## Testing and quality

From `front-end/`:

| Command | Scope |
|---|---|
| `npm run format` / `format:check` | Prettier over source, styles, scripts, and docs |
| `npm run lint -- --max-warnings=0` | ESLint (Next config + Prettier compatibility) |
| `npm run typecheck` | `tsc --noEmit` with strict mode |
| `npm run check` | Format check, lint, and typecheck together |
| `npm run test:unit` | Node test runner over `scripts/*.test.mjs` |
| `npm run test:e2e:mocked` | Playwright mocked Chromium and Pixel 7 projects |
| `npm run test:e2e:live` | Playwright live projects against a configured test account |
| `npm run test:e2e:ui` / `:headed` / `:report` | Interactive runs and HTML report |

The Playwright config lives in `playwright.config.ts` (`testDir: ./tests/e2e`, one worker, mocked/live desktop and mobile
projects, automatic Next dev server unless `E2E_EXTERNAL_SERVER=1`). Older standalone `scripts/*.smoke.mjs` checks remain
for individual features. See [Testing and Quality Gates](../reference/testing.md) for the cross-service matrix.

## Related pages

- [Authentication and Account Lifecycle](../workflows/authentication.md) — the backend flows these clients drive.
- [Media Catalog, Discovery, Ratings, and Watchlists](../workflows/media-catalog-and-watchlists.md) — the media and list
  surfaces.
- [AI Gateway, Recommendations, and Chat](../workflows/ai-recommendations-and-chat.md) — SSE and recommendation contracts.
- [Configuration Reference](../reference/configuration.md) — `BACKEND_ORIGIN`, `BACKEND_WS_ORIGIN`, and frontend env.
