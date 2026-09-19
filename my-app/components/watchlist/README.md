# Watchlist experience

## Scope and acceptance

- Movie/TV details expose save, like and dislike controls; browsing cards link to details. Resolve TMDB IDs to the backend's database media ID before mutations.
- Save opens a chooser that adds/removes a title in individual lists and creates lists without leaving the movie.
- `/watchlists` shows personal, public and trending lists. `/watchlists/{id}` supports adding titles through movie/TV search, pagination, watch status, moving/removing items, editing, default selection and confirmed deletion.
- `/users/{username}/watchlists` shows only lists the backend permits the viewer to see. New lists default to private; owners can select public or followers-only.
- Authentication uses the existing request/refresh helper. No real preferences are stored only in the browser. Writes lock controls and refresh server state; uncertain toggles must be reconciled before retry.
- Native dialogs support Escape/focus restoration, status announcements and mobile layouts. Guests get a sign-in link with a safe return route.

Build order: API contracts → movie actions and list dialogs → library/detail screens → card/navigation integration → browser and real API verification.

Validation: `npm run build`, targeted ESLint, and the watchlist browser smoke script. Privacy checks must include owner, follower, non-follower and guest, including after visibility/follow changes.

## Backend integration

The frontend uses the existing backend endpoints:

- `GET /api/v1/reactions/media/{media_id}/state/` reads the current reaction.
- `POST /api/v1/reactions/media/{media_id}/` accepts `{ "kind": "like" | "dislike" }`.
  Posting the same kind clears it; posting the other kind switches it. This is a
  toggle, so failures must be reconciled by reading state, not blindly retried.
- `GET /api/v1/watchlist/toggle/{media_id}/` reads saved status without changing it.
- Media detail responses supply the backend media ID (e.g. `42_tv`), distinct from
  the numeric TMDB ID used in page URLs.

The shared provider loads state only for the current media detail route. Other
pages do not request a global library endpoint. Watchlist mutations refresh the
current media state. Neither `/media/library/` nor `/media/reactions/` is required.

Save always opens the watchlist chooser, including for already-saved titles. The
chooser uses targeted add/remove endpoints. Private is the default for new custom
lists. The backend remains the authority on ownership and visibility.

## Browser check

`PLAYWRIGHT_MODULE=/path/to/playwright WATCHLIST_FIXTURE=/path/to/fixture.json node scripts/watchlist.smoke.mjs`

Run with the frontend and backend available. The fixture must contain three
**isolated disposable accounts**: `users.owner`, `users.follower`, and
`users.stranger`, each with `username`, `access`, and `refresh`. The follower must
follow the owner. Include `media` with a real test database `id` and its `tmdb_id`,
`media_type`, `title`, artwork fields, `overview`, `genres`, `adult`, `release_date`,
and `vote_average`. The script only stubs upstream movie metadata/search; all list,
reaction and permission operations use the real API. It changes these accounts'
lists and preferences, so never run it with a personal account. Remove the fixtures
and their credentials after testing. Do not commit the fixture JSON.

Frontend contract check: `node scripts/library-api.smoke.mjs` (no backend writes).
