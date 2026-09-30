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
