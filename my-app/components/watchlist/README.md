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

The active backend checkout is `/Users/taharaouf/backend/ft_transcendence/backend`
(served by `backend-api-1`). The integration adds:

- `GET /api/v1/media/library/`: the current user's saved media keys and reactions
  in one request, so a grid does not make a status request for every poster.
- `GET/PUT /api/v1/media/reactions/`: authenticated reactions. PUT accepts
  `{ "media_id": 123, "reaction": "like" | "dislike" | null }`. Setting an
  explicit value is idempotent; null clears it. The database permits one reaction
  per user/title. It never modifies a written review or star rating.
- Migration `apps/media/migrations/0004_media_reactions.py` creates the reaction
  table. Run `python manage.py migrate` when deploying that backend source.
- Watchlist items now include read-only `media_tmdb_id` and `media_type` for links.
- Permission-filtered user and containing-list summaries query current visibility
  rather than retaining access decisions in cached viewer-specific results.

These backend changes live in that separate repository and must ship with the
frontend. They were applied to the local API container for verification; rebuilding
its image from the updated source is required for a durable deployment.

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

Backend regression checks: `python manage.py test apps.media.tests_library --settings=core.test_settings`.
