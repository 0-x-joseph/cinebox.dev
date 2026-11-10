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

## Completion checklist

- Guests can open `/watchlists`, shared public list links, and public user lists.
  Guests start on Community; signed-in members start on My watchlists. Creation
  requires sign-in, and management actions appear only for owners. The backend
  still decides access to private, followers-only and blocked-user collections.
- Movie and series detail pages show **Watchlisted** using
  `GET watchlist/by-media/{backend_media_id}/?page=N`. Cards show owner, title count,
  artwork and a collection link. Pagination follows the API's `next` response;
  loading, empty and persistent retry states are included.
- Community accepts limits of 20, 50 or 100. Trending additionally offers 7 or
  30 days. Filters reset the displayed results and preserve server ordering.
  Discovery search explicitly filters only loaded collections.
- Both the save chooser and Add titles allow a status for new entries, defaulting
  to `plan_to_watch`. The chosen status is also used when creating a list from the
  save chooser. Removing an entry still affects only the selected list.
- The optional global quick toggle is not exposed. Its API helper now accepts
  `watchlist_id` and `status` and returns `{ in_watchlist, item_id? }`, matching the
  backend. It must not be mistaken for a per-list removal: toggling off removes
  the title from all lists owned by the current user.
- Item paging/search/status filters reuse the already-loaded list metadata and
  totals. Artwork reuses loaded details, deduplicates concurrent card requests,
  and keeps at most 100 in-memory previews for 60 seconds. No private preview is
  persisted to local storage. Mutations (including uncertain failures), session
  changes, social access changes, storage events and window focus refresh views
  and invalidate artwork. Access denied responses clear loaded detail content.

### Remaining backend work

The public discovery view does not expose the service's `exclude_user` option;
there is no global discovery search or discovery pagination. The frontend does
not simulate these with incomplete filtering. The current by-media service also
caps its candidate collection set at 20 before pagination, so the page controls
cannot expose collections the backend omits.

### Blocked-user enforcement: backend action required

Verified in the running API container: `apps/watchlists/managers.py`,
`WatchlistQuerySet.visible_to()`, applies `~Exists(blocks)` only inside the
`followers_only` branch. The separate public branch still allows a blocked
signed-in viewer. Collection detail and by-media reads use this queryset.

To satisfy the blocked-user acceptance check, apply the block exclusion to the
entire non-owner visibility expression, for example:

```python
Q(user=viewer) | (
    (Q(visibility="public") | (Q(visibility="followers_only") & Q(Exists(follows))))
    & ~Q(Exists(blocks))
)
```

Public/trending discovery also needs viewer-aware filtering if blocked owners
must be excluded there. Do not implement a frontend-only block filter as a
substitute for enforcing access on the server. Browser permission tests below
verify that a backend denial is honored, not that the current backend produces
that denial for every role.

### Automated checks

`npm run test:unit` covers API parameters, status defaults, invalidation on failed
mutations and artwork reuse. `tests/e2e/mocked/watchlist-completion.spec.ts` covers
Community controls, guest/owner/follower/stranger/blocked response handling,
by-media pagination/retry, metadata request counts, selected status, and moves
across reloads. `application.spec.ts` covers creation, addition, removal and deletion.
These browser checks use mocked API responses; they do not establish the correctness
of backend permission enforcement with real accounts.

Read-only checks through the local frontend proxy returned HTTP 200 for public
discovery (`limit=20`), trending (`days=30&limit=50`), and
`by-media/550_movie/?page=1`, including its pagination envelope. Production build,
TypeScript, targeted ESLint, unit tests and 28 desktop/mobile watchlist browser
checks passed. No real-account mutation test was run.
