## Code quality

Run these commands from `front-end/`:

```sh
npm run format       # Format source, styles, scripts, and documentation
npm run check        # Check formatting, ESLint, and strict TypeScript
npm run test:unit    # Run unit tests
```

Prettier owns formatting; ESLint checks code quality. TypeScript strict mode is enabled.
Use specific types or `unknown` with narrowing instead of `any`. Keep generated files,
secrets, dependencies, and static assets out of formatting (see `.prettierignore`).
JavaScript utility scripts are formatted and linted; they are not type-checked.

For VS Code, install the recommended Prettier and ESLint extensions. Workspace settings
format supported files on save with the project’s pinned Prettier version.

This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.

## Movie details

Discover posters open `/media/movie/{tmdb_id}` (or `/media/tv/{tmdb_id}` for series). Both galleries support opening titles; the circular gallery supports Enter on the centered poster. Details use the existing same-origin backend proxy and `GET /api/v1/media/movies/{tmdb_id}/`. The page displays artwork, synopsis, genres, release date, TMDB rating, director/creator, runtime, cast photos, a YouTube trailer, regional watch providers, languages, studios, and linked recommendations. Loading, retry, missing artwork, missing extras, and no regional availability are handled. Streaming availability defaults to Morocco and can be changed with the country selector; JustWatch attribution is displayed. Rich fields come from the Django backend in `/Users/taharaouf/Desktop/ft_transcendence/backend`, cached there for six hours without a database migration.

With the frontend on port 3000 and backend on port 8000, run the browser smoke check using an external Playwright installation:

```sh
PLAYWRIGHT_MODULE=/path/to/playwright node scripts/movie-details.smoke.mjs
```

`BROWSER_PATH` overrides the default macOS Chrome executable; `TEST_BASE_URL` overrides the frontend URL. The check uses live Fight Club details and deterministic Discover fixtures, and verifies rich metadata, provider country selection, trailer links, recommendations, responsive widths, error recovery, and gallery navigation. Set `CAPTURE_SCREENSHOTS=1` to save desktop and mobile screenshots in `/private/tmp`.

## Movie discussions

Movie and TV details end with a shadcn discussion timeline inspired by X. A single expanding composer uses the first line as the required title (up to 300 characters), with remaining lines as the body. Ctrl/Cmd+Enter submits. Guests can read; signed-in viewers can post, reply, and like. Heart likes toggle the existing +1 vote, show upvote counts immediately, and roll back on failure. The three-dot menu contains downvoting and author-only editing/deletion. Threads follow the backend’s parent/depth/path metadata, retain replies after deletion, and stop offering replies at depth 10. Trending, Top, and Latest use server ranking and offset pagination. Creating a post switches to Latest.

`lib/posts-api.ts` uses the existing `/backend/api/v1` proxy and shared token refresh. It sends the media detail’s backend ID (for example, `550_movie`), not the numeric TMDB ID. Keep `BACKEND_ORIGIN` in `front-end/.env.local` for local development. Failed submissions preserve the draft.

Run the isolated browser check (API writes are mocked; no real posts are created):

```sh
PLAYWRIGHT_MODULE=/path/to/playwright node scripts/posts.smoke.mjs
```

It checks session refresh, sorting/pagination, single-field title/body mapping, keyboard submission, creating/editing/deleting, nested replies, optimistic likes and rollback, downvotes, long-post expansion, error recovery, guest states, keyboard focus, and responsive widths. Screenshots are saved in `/private/tmp/cinebox-discussion-{desktop,mobile}.png`.

### Google and 42 sign-in

The login and registration forms start OAuth through `/backend/api/v1/auth/social/{google|42}/login/`. The backend keeps provider secrets, validates OAuth state, and establishes the session. The frontend proxy preserves redirects and separate session/CSRF cookies, then routes completed callbacks to `/login?social=callback`. The login page fetches a CSRF cookie and exchanges the session at `/auth/social/token/`, saving the returned tokens using the existing password-login storage convention.

Backend setup:

- Set real Google and 42 client credentials from the same provider applications where you register the callback URLs. After editing the backend `.env`, recreate the API container to load the new values; restarting an existing container does not update its environment.
- Register the exact callback URI emitted by each login endpoint with its provider. For local development, use `http://localhost:3000/backend/api/v1/auth/social/google/login/callback/` for Google and `http://localhost:3000/backend/api/v1/auth/social/42/login/callback/` for 42, including the trailing slash.
- Route callbacks through the frontend `/backend/` proxy so it can finish sign-in and retain cookies on the frontend host. Keep backend CSRF trusted origins consistent with the frontend origin, and use HTTPS with secure cookies in production.
- Use `localhost` consistently during local development; do not mix it with `127.0.0.1`. Start sign-in from the CineBox buttons so the backend creates the OAuth session and state before authorization.

Run `TEST_BASE_URL=http://localhost:3000 node scripts/auth-social.smoke.mjs` against the running frontend. This browser test covers buttons, mobile overflow, provider navigation, cancellation, incomplete registration, CSRF headers, session-exchange failure/success, token storage and the return destination with mocked provider/token responses. Actual provider consent requires valid backend credentials and a real account.

### Playwright Test runner

The maintained desktop/mobile E2E setup is documented in
[docs/e2e-testing.md](docs/e2e-testing.md). Run `npm run test:e2e:mocked` without a
backend, or configure a dedicated test account and run `npm run test:e2e:live`.
Use `npm run test:e2e:ui`, `npm run test:e2e:headed`, and
`npm run test:e2e:report` for interactive runs and reports. Existing standalone
smoke scripts remain separate; see the guide for their known limitations.

## shadcn components and styles

Components are maintained locally in `components/ui`. The shared Tailwind utilities
are copied unchanged from `shadcn@4.23.0/dist/tailwind.css` into
`app/shadcn-utilities.css`, with the upstream MIT notice preserved.

The shadcn CLI is intentionally not installed: its registry tooling brought in
the vulnerable `deepmerge` dependency (GHSA-gcqx-w48m-w2h4). Existing components
and builds do not require that CLI. When adding components manually, keep the
local CSS import. Before reintroducing CLI tooling, verify its dependency audit;
also review any generated changes that restore `shadcn/tailwind.css` or the
`shadcn` dependency.
