---
type: reference
title: Frontend Session and API Clients
description: cookieFetch/CSRF/refresh/session state machine, error normalization, and the per-domain API clients for users, media, watchlists, posts, messaging, chat, recommendations, analytics, and GDPR.
tags: [frontend, session, api, csrf, refresh, clients, sse]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-3452bd6cf47103d61eefdfc3
    resource: repo://front-end/lib/analytics-api.ts
  - id: openwiki-source-21cef7bd06f725a6e3215af7
    resource: repo://front-end/lib/auth-session.ts
  - id: openwiki-source-633a66929cefd61c854cbe5e
    resource: repo://front-end/lib/chat-api.ts
  - id: openwiki-source-01b39eb36ab171690a0a08f8
    resource: repo://front-end/lib/form-validation.ts
  - id: openwiki-source-b35bb237916f69d49b13f4cc
    resource: repo://front-end/lib/gdpr-api.ts
  - id: openwiki-source-c22df41530a972ef618ed4e0
    resource: repo://front-end/lib/media-api.ts
  - id: openwiki-source-d92a3f9339907da814df59d3
    resource: repo://front-end/lib/messaging-api.ts
  - id: openwiki-source-d112bcd20e4607c36f11a079
    resource: repo://front-end/lib/messaging-socket.ts
  - id: openwiki-source-ab47d94143b3c3f2f31fa0bb
    resource: repo://front-end/lib/notifications-api.ts
  - id: openwiki-source-87f46294d1968cea24080c28
    resource: repo://front-end/lib/posts-api.ts
  - id: openwiki-source-02b7eade3ecfd315687900aa
    resource: repo://front-end/lib/recommendations-api.ts
  - id: openwiki-source-09bacaa8fca4a9e188fc2bac
    resource: repo://front-end/lib/sse.ts
  - id: openwiki-source-95ba2fcb3c4825f4079105f9
    resource: repo://front-end/lib/users-api.ts
  - id: openwiki-source-3fd38b9c6a715df0f3fa6805
    resource: repo://front-end/lib/watchlist-api.ts
  - id: openwiki-source-1e7ef97746da9ae230113225
    resource: repo://front-end/scripts/auth-session.test.mjs
  - id: openwiki-source-7b9a390f712d28e971ef60e2
    resource: repo://front-end/scripts/form-validation.test.mjs
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Frontend Session and API Clients

`lib/` is the frontend data layer. Browser code calls same-origin `/backend/api/v1/...`; `cookieFetch` owns cookies, CSRF,
single-flight refresh, and optional session probes. Domain clients wrap it with typed errors, envelope unwrapping, and
pagination normalization.

## `auth-session.ts`

### `cookieFetch(path, init, retry, sessionProbe)`

1. Builds `/backend/api/v1/${path}`.
2. For unsafe methods (not GET/HEAD/OPTIONS), reads the CSRF cookie. If absent, fetches
   `/backend/api/v1/auth/account-confirm-email/` once (single shared promise) to make Django issue `csrftoken`, then sends
   `X-CSRFToken`.
3. If `sessionProbe`, adds `X-Cinebox-Session-Probe: 1`.
4. Calls `fetch` with `credentials: "same-origin"` and `cache: "no-store"`.
5. If a probe returns 204 + `X-Cinebox-Session-State: guest`, converts it to an internal 401.
6. On 401 with retry enabled:
   - starts/reuses the single `refreshing` promise for `POST auth/token/refresh/` with retry disabled and probe enabled;
   - if refresh is ok, retries the original request once;
   - if refresh is 400/401, returns a synthetic 401 `{"detail":"Your session expired. Please sign in again."}`;
   - other refresh failures throw a connection error.
7. No unlimited retry; the refresh call itself never retries/recurses.

### `getSession()`

- Deduplicates concurrent calls with `sessionLoading`.
- Tags each pending probe with the current `sessionVersion`.
- `GET users/me/` as a probe.
- 401 → `null`; non-OK → error; invalid payload (no id) → error.
- Returns the `data` object (or raw object). If the version changed while the probe was in flight, the stale result is
  discarded and replaced with a fresh `getSession()` result, so callers never receive the previous account.

### `sessionChanged()`

- Increments `sessionVersion` and clears the cached `sessionLoading` promise.
- Removes legacy `access_token`/`refresh_token` localStorage entries.
- Writes `auth-session-event` timestamp.
- Dispatches `auth-session-changed`.

Components listen to this event plus `storage` and sometimes `focus`; there is no global React auth context.

### `csrfHeaders()`

Reads `csrftoken` from `document.cookie`, primes it via `account-confirm-email/` when missing (shared pending promise),
throws “Please allow cookies” if still absent, and returns `{"X-CSRFToken": decodeURIComponent(token)}`.

## `auth-api.ts`

Thin wrapper over `cookieFetch` with `AuthApiError`:

- Parses the envelope, extracts string/array/object errors into `fieldErrors`.
- Login/register/verify/resend/reset/change-password/logout.
- MFA verify and passkey begin/complete.
- `socialLoginUrl(provider)` returns `/backend/api/v1/auth/social/<google|42>/login/`.
- `exchangeSocialSession()` posts `auth/session/`.

Login returns `{user?, mfa_required?, ephemeral_token?}`; no tokens are read or stored.

## `users-api.ts`

`authenticatedRequest(path, options)`:

- Calls `cookieFetch` with optional JSON or `FormData`, `Accept: application/json`.
- 204 → `null`.
- Parses `payload.data`; if `data` is an array and `meta.pagination` exists, returns
  `{...pagination, results: data}`.
- Non-OK or `success:false` throws `ProfileError(status, message, fields)`; 404/401 have specific messages; field arrays
  are joined.
- Social mutations (`social/...` non-GET) dispatch `watchlistsChanged()`.

`usersApi`: `me()` (actually `getSession`), `public`, `update(FormData)`, `uploadAvatar`, `removeAvatar`.
`UserProfile` includes read-only `has_password`; profile updates may include trimmed `first_name`/`last_name` (max 150
characters each, empty string clears), in addition to the existing fields. `avatarUrl(value)`:

- Null → undefined.
- Absolute URL: keeps only http/https; `/avatars/*` becomes a same-origin path; localhost/127.0.0.1 becomes
  `/backend<path>`; other hosts kept.
- Relative values resolve against `http://localhost:8000` semantics.

`authenticatedStream` returns the raw response for SSE with `Accept: text/event-stream, application/json`.

## `media-api.ts`

Public media reads intentionally use plain `fetch` (no cookies):

- Base `/backend/api/v1`; `cache: "no-store"`.
- In-flight dedup by full path: concurrent identical reads share one promise; deleted in `finally`.
- Envelope check; 404 → “title no longer available”; other failures → retry message.
- Pagination: if `meta.pagination`, returns `{...data, pagination}`; `normalizePage` converts TMDB page counts, nested
  pagination, `next`/`previous`, and marks `totalKnown`.
- `tmdbImage` rewrites TMDB/relative paths to `/media-image/<size>/<path>`; non-TMDB absolute URLs untouched.
- `normalizeItem`/`normalizeDetail` rewrite posters (w500), backdrops (original), cast/profile/provider logos (w500),
  recommendations.
- `mediaApi`: `trending`, `genres`, `discoverMovies/Tv`, `search`, `searchMovies/Tv`, `movie`, `tv`. `movie/tv` accept
  `{view?: true}`; only detail pages pass it.

## `watchlist-api.ts`

`watchRequest` wraps `authenticatedRequest('watchlist/...')` and maps errors:

- 401 → “Sign in to manage your watchlists.”
- 403 → private/followers-only message.
- 404 → unavailable.
- 400 field errors → joined message.

Any non-GET triggers `watchlistsChanged()` in `finally`.

Helpers:

- `pageOf(data)` accepts an array (single page) or page object; rejects malformed results.
- `allMyLists()` follows `next` until exhausted.
- `resolveMediaId(media)` uses a valid `id` or fetches detail; invalid/missing id errors.
- Optional-auth is used for public list/detail reads.

API surface: `publicByUser`, `mine`, `browse(public|trending)`, `byMedia(mediaId, page=1, pageSize=5)`,
`user(username,page,q)`, `detail`, `items` (with optional `q`/`status`), `stats`, create/edit/remove/setDefault,
saved/toggle, add/removeItem/status/move. The by-media request sends both `page` and `page_size`.

## `posts-api.ts`

- `authenticatedRequest` with `optionalAuth` for public reads; maps `ProfileError` 401/403/404 to discussion-specific
  text.
- `POSTS_PER_PAGE=10`.
- `feed(media, sort, offset)` returns `{posts, count, hasMore}`; array responses use length-based hasMore, page responses
  use `next`.
- `thread(id)` returns the post list.
- `create/reply/edit/remove`, upvote/downvote/setVote/removeVote/voteState.
- `vote(post, value)` chooses remove when `my_vote === value`, else upvote/downvote, and applies the returned state.
- `applyVoteState` updates counts/score/my_vote.

## `messaging-api.ts`

- `request(path, signal, json)` uses `cookieFetch('chat/...')`; 401/403/404 map to friendly messages; JSON envelope
  unwrapped; arrays are treated as pages.
- `list`, `history(id, offset)` with `limit=30`, `direct(user_id)`, `group(name, member_ids)`, `online(ids)` capped at
  200.
- `conversationName` uses group name or the other member's username.
- `mergeMessages` dedups by id and sorts ascending.

`messaging-socket.ts`:

- Same-origin WebSocket from `window.location`; states connecting/connected/reconnecting/closed.
- Heartbeat every 25s (`heartbeat` or `ping`).
- Reconnect with 1s→15s exponential backoff, max 5 attempts; 4403/4404 stop; 4401/1006 probe `users/me/`.
- `send` returns false unless OPEN; `close` stops timers and closes only OPEN sockets.

## `chat-api.ts` and SSE

- `chatApi.send` requires `text/event-stream`; on non-OK extracts `errors.detail`/`detail`/`message`; 429 has a dedicated
  message.
- Handles `conversation_id`, `sources`, `message`, `error`, and defensive `[DONE]`/`done`.
- Requires at least one token or throws “No reply was received.”
- `decodeHistory` validates saved conversation/message shapes; `chatSources` validates citations.
- `lib/sse.ts` handles UTF-8 chunk boundaries, CRLF/LF/CR, comments, event/data/id, abort, reader cancel/release.

## Recommendations and other clients

- `recommendations-api.ts`: builds `{tmdb_id, content_type}` for description/cast or `{items:[...]}` for covers; validates
  response rows; dedups by type:id; excludes seed; maps poster paths through `tmdbImage`; `getForYouFeed` validates
  limit/offset and returns `nextOffset`/`hasMore`.
- `community-api.ts`: rating stats/top/bulk, my posts, block status/list/block/unblock.
- `notifications-api.ts`: checks `getSession` before requests; list/count/read/readAll; unwraps paginated array.
- `analytics-api.ts`: validates the full taste-profile shape; 401 → sign-in.
- `gdpr-api.ts`: list/create/status/email/revoke/download; maps 202/401/404/409/410/429; downloads a blob.
- `library-api.ts`: loads saved/reaction library; toggles reaction; `lib/watchlist-events.ts` broadcasts changes.

## Cross-client patterns

| Pattern | Implementation |
|---|---|
| Single-flight refresh | `refreshing` promise in auth-session |
| Single-flight session | `sessionLoading` promise + `sessionVersion` discard |
| Single-flight media read | `inFlightRequests` map |
| Optional session | `sessionProbe` + proxy 204-to-401 conversion |
| Mutation refresh | `watchlistsChanged`, `ratings-changed`, `auth-session-changed` |
| Envelope unwrap | `payload.data ?? payload`, plus pagination meta |
| Error typing | `AuthApiError`/`ProfileError`/`AnalyticsError`/`AuthApiError` |
| No-store | All cookieFetch/media reads |
| Abort | Signals passed to fetch; SSE/socket cleanup |

## Unit tests

`scripts/auth-session.test.mjs` covers concurrent probes, refresh-on-expiry, and the new login case: starting a probe,
calling `sessionChanged()`, then verifying that the stale account result is discarded and both old/new callers receive the
fresh session. `scripts/form-validation.test.mjs` covers first/last-name trimming, 150-character limits, optional PATCH
payloads, and clearing names with empty strings.

## Related pages

- [Frontend Routing and Proxy](routing-and-proxy.md)
- [Frontend Chat and Messaging UI](chat-messaging-ui.md)
- [Authentication and Account Lifecycle](../workflows/authentication.md)
- [Frontend Architecture](../architecture/frontend.md)
