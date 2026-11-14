---
type: reference
title: Frontend Home, Discover, and Media Pages
description: Route/component/data-client map for the landing page, authenticated home, discover/search, and media detail/discussion/ratings/recommendations UI.
tags: [frontend, home, discover, media, ratings, discussion, recommendations]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-e833bddd25d81e1780ae2822
    resource: repo://front-end/app/media-image/%5B...path%5D/route.ts
  - id: openwiki-source-a8fc5a8047a7e0a4a11e830a
    resource: repo://front-end/app/media/%5BmediaType%5D/%5BtmdbId%5D/page.tsx
  - id: openwiki-source-d3ba752de052024b96e7f9db
    resource: repo://front-end/components/discover/discover-experience.tsx
  - id: openwiki-source-92cc98520354e50c04a1106c
    resource: repo://front-end/components/discover/media-masonry.tsx
  - id: openwiki-source-07922d4bd8864507a5afbe67
    resource: repo://front-end/components/home/home-dashboard.tsx
  - id: openwiki-source-dcb6c77aa9d67af8174b1cca
    resource: repo://front-end/components/home/home-experience.tsx
  - id: openwiki-source-88cc7bc033b923fcd044c846
    resource: repo://front-end/components/media/community-rating.tsx
  - id: openwiki-source-aad89fd67a033375124801c0
    resource: repo://front-end/components/media/media-details.tsx
  - id: openwiki-source-f06565b5ca5969c7a5da22bf
    resource: repo://front-end/components/media/media-discussion.tsx
  - id: openwiki-source-9e7a6751ce6b2f57a4275ed7
    resource: repo://front-end/components/media/personal-rating.tsx
  - id: openwiki-source-c22df41530a972ef618ed4e0
    resource: repo://front-end/lib/media-api.ts
  - id: openwiki-source-87f46294d1968cea24080c28
    resource: repo://front-end/lib/posts-api.ts
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Frontend Home, Discover, and Media Pages

These are the discovery surfaces: `/` (landing), `/home` (authenticated dashboard), `/discover` (search/genre browse), and
`/media/[mediaType]/[tmdbId]` (details, ratings, discussion, recommendations). All pages are client-rendered except the
thin server route wrappers; API calls go through `cookieFetch` to the same-origin `/backend` proxy. Navigation and card
links use the shared `AppLink` wrapper (`next/link` with prefetch disabled by default) so route prefetches do not preload
unused CSS.

## Route → component → client

| Route | Component | Primary clients |
|---|---|---|
| `/` | `HomeExperience variant="landing"` | `getSession`, landing effects |
| `/home` | `HomeExperience variant="home"` → `HomeDashboard` | `mediaApi.trending`, `mediaApi.discoverMovies`, `withHomeArtwork` |
| `/discover` | `DiscoverExperience` | `mediaApi.genres`, `search`, `searchMovies`, `searchTv`, `discoverMovies`, `discoverTv` |
| `/media/[mediaType]/[tmdbId]` | `MediaDetails` | `mediaApi.movie/tv`, `communityApi`, `mediaRatingsApi`, `postsApi`, `recommendations-api` |

`app/media/[mediaType]/[tmdbId]/page.tsx` validates `mediaType` is `movie`/`tv` and `tmdbId` is a positive safe integer,
otherwise `notFound()`. `/discover` server-resolves `?q=` and keys `DiscoverExperience` by query.

## Landing (`/`)

`HomeExperience` checks `getSession()` and listens to `auth-session-changed`/`storage`. The landing variant:

- Always renders the cinematic intro (`DriftWall`, `MovieTypeWheel`, `StrokeText`, `SpecularButton`).
- CTA routes authenticated users to `/home`, guests to `/login`.
- Does **not** fetch trending/discover media; it uses static `movieWallItems`.
- Shows a blank loading surface while the session check is pending.

## Authenticated home (`/home`)

- Guests are redirected to `/login`; a blank “Redirecting” surface is rendered.
- On authenticated state, fetches in parallel with `Promise.allSettled`:
  - `mediaApi.trending()` (default week) → enrich missing artwork via `withHomeArtwork`.
  - `mediaApi.discoverMovies()` → enrich each result’s artwork.
- Trending: picks the first item with a backdrop, else the first item.
- Discover: filters items without posters, deduplicates by `tmdb_id`, sets the movie list.
- If discover fails, movies are emptied and an error is shown with retry; trending failure alone does not fail the page.
- `HomeDashboard` shows a featured/backdrop hero, a horizontal title rail with drag/arrow scrolling, `ForYou`, and
  `DiscoverySections`. Missing backdrops trigger a detail request for the active title.
- Responsive behavior uses CSS modules + Tailwind; rail scrolling respects `prefers-reduced-motion`.

## Discover (`/discover`)

State: genre lists, results, filter (`all`/`movie`/`tv`), active genre, page, `totalPages`, `hasNext`, `totalKnown`,
loading/updating/error, revision.

Loading:

1. Fetch genres once (`mediaApi.genres()`); failure is silent (empty genre menu).
2. On query/filter/genre/page changes, either:
   - search mode (`?q=`): call `search`, `searchMovies`, or `searchTv` for the selected filter; or
   - browse mode: call `discoverMovies` and `discoverTv` in parallel for `all`, otherwise the selected type.
3. If a genre is selected and the type lacks that genre, return an empty page.
4. Deduplicate by `${media_type}-${tmdb_id}`.
5. Search + genre: search does not support genres, so the page fetches details for at most 4 matches concurrently and
   verifies the genre is in the detail’s genre list. This filters only the current page.
6. `totalPages` is max(1, min(page totals, 500)); `hasNext` considers `next`/`total_pages`; `totalKnown` is false if any
   page lacks a trustworthy total.
7. Empty result shows “No media matches this selection”; error shows a retry button; loading/updating overlays the results.
8. Pagination is hidden for a single page or error; page buttons include 1, a window around the current page, and last.

Rendering:

- A circular gallery of the first 18 poster-bearing results (browse landing only; not shown for queries).
- `MediaMasonry` with deterministic varied heights, linking to `/media/<type>/<tmdb_id>`.
- `StaggeredGenreMenu` uses deduplicated movie/TV genres when filter is `all`.
- Filter buttons and genre menu reset page to 1 and set updating state.
- Changing page scrolls results into view; responsive layout uses Tailwind breakpoints and `overflow-x-hidden`.

## Media detail (`/media/[mediaType]/[tmdbId]`)

`MediaDetails`:

1. Scrolls to top on media id change.
2. Calls `mediaApi.movie(tmdbId, {view:true})` or `mediaApi.tv(...)`; `view=true` records the backend view activity.
3. Shows a skeleton while loading; on failure shows “This title couldn’t load” with retry.
4. Renders backdrop/poster (with graceful `opacity:0` on image error), title/year/type/runtime/adult badge,
   directors/creators, `MediaActions`, ratings, synopsis/genres, `MediaExtras`, `MediaCollections`, and the discussion.
5. If `extras_available === false`, shows an info alert with “Retry extra details”; the backend otherwise returns the
   stored basic row.
6. `WatchAvailability` defaults to Morocco (`MA`), lets the user choose another region, groups providers by
   stream/free/ads/rent/buy, shows a no-availability message, and links to TMDB/JustWatch attribution.
7. `MediaExtras` includes cast, trailers, providers, and recommendations; `MediaRecommendations` lets the user switch
   description/cast/covers and retries on failure.
8. `MediaCollections` asks `watchlistApi.byMedia(mediaId, page, 5)` for the public “appears in” lists, so each page is
   capped at five collections.

### Ratings

- `CommunityRating` now lives in `components/media/community-rating.tsx`; `community-ratings.tsx` retains
  `TopRatedTitles`. It calls `communityApi.stats(media.id)` (public 1–5 stats), renders average/count/distribution with a
  `<meter>`, shows an error with retry, and reloads on the `ratings-changed` event.
- `PersonalRating` checks `getSession()`, fetches `mediaRatingsApi.get(media.id)`, renders guest/sign-in, loading, error,
  and ready states. Save/remove calls the authenticated preference API, dispatches `ratings-changed`, refreshes on
  auth/storage events, and prevents double submission with a lock.
- Ratings are 1–5, not TMDB’s 0–10; the sidebar shows both separately (`TMDB rating` vs `CineBox community rating`).

### Discussion

`MediaDiscussion`:

- Resolves the session (`getSession` + `usersApi.me`) for the current username; session failure leaves a guest state with
  a sign-in hint.
- Fetches `postsApi.feed(media.id, sort, offset)` with `sort=hot|top|new`; page size is 10.
- Filters soft-deleted posts from the rendered feed, deduplicates appended pages, tracks count/`hasMore`, and uses a
  generation counter to ignore stale requests.
- Guests can read; composers/actions are shown only to signed-in users. Creating a post switches to `new` (or reloads),
  editing updates in place, deleting removes/filters and decrements count.
- `PostThread` handles nested replies, depth-limited reply action, vote buttons, edit/delete dialogs, and deleted-node
  hiding. See [Social Feed and Discussions](../workflows/social-feed-and-discussions.md).

### Recommendations

`MediaRecommendations` calls `getSimilarTitles(method, tmdbId, mediaType, signal)`:

- Methods: description, cast, covers.
- Aborts on unmount/method change; resets items/error/loading on method change.
- Empty state suggests another method; error has retry.
- Results link to `/media/<type>/<tmdb_id>` and use normalized poster URLs.

## Image normalization

`lib/media-api.ts::tmdbImage(value, size)`:

- Returns null for null/empty.
- Leaves `/media-image/` URLs untouched.
- For absolute TMDB URLs, extracts the path after `/t/p/<size>/` and returns `/media-image/<requested-size>/<path>`.
- For relative paths, strips leading slashes and returns the proxy URL.
- Non-TMDB/non-relative values are returned unchanged.

`normalizeItem` rewrites poster to w500 and backdrop to original; detail rewrites cast profile w500, provider logos w500,
backdrops original, and recommendation posters w500. The Next `/media-image` route validates sizes and extensions and
caches for seven days.

## Error/empty/guest states

| Area | Behavior |
|---|---|
| Home guest | Redirect to `/login` |
| Home discover failure | Empty movies + retry alert |
| Discover API failure | Empty results + retry alert |
| Discover empty | “No media matches this selection” |
| Detail failure | Error panel + retry |
| Detail extras failure | Basic detail + retry info alert |
| Ratings guest | Sign-in link |
| Ratings failure | Error + retry |
| Discussion guest | Read-only; sign-in to post |
| Discussion empty | Composer/empty feed state |
| Recommendations empty/failure | Message or retry |

## Related pages

- [Frontend Routing and Proxy](routing-and-proxy.md)
- [Frontend Session and API Clients](session-and-api-clients.md)
- [Media Catalog, Discovery, Ratings, and Watchlists](../workflows/media-catalog-and-watchlists.md)
- [Social Feed and Discussions](../workflows/social-feed-and-discussions.md)
- [Media Catalog Backend](../backend/media.md)
