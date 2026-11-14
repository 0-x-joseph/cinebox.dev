---
type: reference
title: Frontend Profile, Social, and Watchlists
description: Route/component/API map for profile editing, account security, analytics, data exports, public profiles/follow/block, watchlist library/detail, item/status/move flows, and refresh events.
tags: [frontend, profile, social, watchlists, account-security, analytics, gdpr]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-1bc0be5d4d107d5f778940fc
    resource: repo://front-end/app/profile/page.tsx
  - id: openwiki-source-658113264dbe5a5bb1fb3506
    resource: repo://front-end/components/profile/account-security.tsx
  - id: openwiki-source-169d4b19787cc046586f7313
    resource: repo://front-end/components/profile/data-exports.tsx
  - id: openwiki-source-cdb7fb2d2eb864d62aef537c
    resource: repo://front-end/components/profile/profile-analytics.tsx
  - id: openwiki-source-542650b06e4323fd7a71166c
    resource: repo://front-end/components/profile/profile-editor.tsx
  - id: openwiki-source-3b1378bff7a2ed95f93459e8
    resource: repo://front-end/components/profile/profile-page.tsx
  - id: openwiki-source-69d52fd6551b4923e38bb650
    resource: repo://front-end/components/profile/public-profile-content.tsx
  - id: openwiki-source-0290e36ff435c0171388e97c
    resource: repo://front-end/components/profile/social-profile.tsx
  - id: openwiki-source-dc9415b9b65f01c715557802
    resource: repo://front-end/components/watchlist/library-provider.tsx
  - id: openwiki-source-5f6806e5abfe24054dade44e
    resource: repo://front-end/components/watchlist/watchlist-detail.tsx
  - id: openwiki-source-8047ac8afbf88dfae6bac693
    resource: repo://front-end/components/watchlist/watchlist-library.tsx
  - id: openwiki-source-3452bd6cf47103d61eefdfc3
    resource: repo://front-end/lib/analytics-api.ts
  - id: openwiki-source-01b39eb36ab171690a0a08f8
    resource: repo://front-end/lib/form-validation.ts
  - id: openwiki-source-b35bb237916f69d49b13f4cc
    resource: repo://front-end/lib/gdpr-api.ts
  - id: openwiki-source-15ef60c0eceda6dd0e647220
    resource: repo://front-end/lib/library-api.ts
  - id: openwiki-source-95ba2fcb3c4825f4079105f9
    resource: repo://front-end/lib/users-api.ts
  - id: openwiki-source-bc6ebb95fc56d1017455e7ce
    resource: repo://front-end/lib/watchlist-events.ts
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Frontend Profile, Social, and Watchlists

These routes cover the signed-in account, public profiles, social actions, analytics, exports, and watchlists. All data
goes through the same-origin `/backend` proxy; guest/private states are handled in the components.

## Route → component → client

| Route | Component | Clients |
|---|---|---|
| `/profile` | `ProfilePage` → `AccountProfile` | `usersApi.me/update/uploadAvatar`, `authApi.logout`, `communityApi`, `postsApi` |
| `/users/[username]` | `ProfilePage` → `SocialProfile` | `usersApi.public`, `socialApi`, `watchlistApi.publicByUser`, `postsApi.byPublicAuthor`, `blocksApi` |
| `/users/[username]/watchlists` | `WatchlistLibrary username` | `watchlistApi.user/publicByUser` |
| `/watchlists` | `WatchlistLibrary` | `watchlistApi.mine/browse/user` |
| `/watchlists/[id]` | `WatchlistDetail` | `watchlistApi.detail/items/add/remove/status/move`, `getSession` |
| `/profile/analytics` | `ProfileAnalytics` | `analytics-api.getUserAnalytics` |
| `/profile#security` | `AccountSecurity` | MFA/passkey endpoints |
| `/profile` → Personal data export | `DataExports` | `gdprApi` |

## Account profile (`/profile`)

`AccountProfile`:

- Loads `usersApi.me()`; 401 → “Your cinema is waiting” with sign-in link; other errors → retry.
- Shows a loading skeleton, then the profile shell.
- Sections: Personal information, Account security, Privacy & preferences (scroll), Personal data export, My ratings, My
  posts, Blocked users, plus links to public profile, analytics, watchlists, and discover.
- Sign out calls `authApi.logout()`, then `sessionChanged()` and routes to `/`. A failed logout keeps an error/retry; it does
  not pretend local state is enough.

### Profile editor

`ProfileEditor`:

- Editable keys: `first_name`, `last_name`, `display_name`, `username`, `bio`, `timezone`, `language`, `is_private`.
  First/last names accept up to 150 characters and an empty string clears them.
- Avatar is separate: file picker/preview, uploaded via `usersApi.uploadAvatar`, or removed via
  `usersApi.removeAvatar()`; remove-photo is part of dirty tracking and revokes the local preview URL.
- Dirty tracking compares draft vs baseline; `beforeunload` and same-tab link clicks prompt before discarding.
- Validates changed fields with `profileUpdateSchema` (Zod), builds `FormData` with only changed fields, calls
  `usersApi.update`, then uploads or removes the avatar as selected. A successful upload updates the saved draft avatar.
- After save, refreshes `usersApi.me()`; if refresh fails, keeps the saved notice and asks the user to refresh later.
- Errors map `ProfileError.fields` to inline fields; avatar errors use `file`/`avatar`.
- Timezones come from `Intl.supportedValuesOf("timeZone")` with UTC first.

### Account security

`AccountSecurity`:

- Receives `hasPassword` from the loaded profile. When it is `false` (OAuth/passkey-only account), the change-password
  form is not rendered.
- Loads `mfa/status/` and `passkeys/` in parallel.
- TOTP: `GET mfa/totp/activate/` returns setup; confirming posts `activation_token` + 6-digit code and displays recovery
  codes. Deactivate posts a code. Recovery codes can be shown/regenerated; regeneration invalidates old codes.
- Passkeys: create with a name (`passkeys/register/begin/` → `navigator.credentials.create()` →
  `passkeys/register/complete/`); list; delete with confirmation.
- 204 responses are treated as success; 429 asks the user to wait; 401 asks for sign-in; 5xx is a service error.
- The component does not store secrets/recovery codes in local storage; they remain in component state.

### Analytics

`ProfileAnalytics` calls `getUserAnalytics(signal)` (`GET /api/v1/ai/analytics/users/me/`). The client validates the
presence of activity/critic/content/temporal/engagement sections and arrays for genre/rating/decade. 401 → sign-in
message; other failures → retry.

### Data exports

`DataExports` (inside profile) uses `gdprApi`:

- Lists exports; polls every 5s while a pending export exists.
- Request, download (blob), email link, and confirmed revoke/delete.
- Expired rows disable download/email; failed rows show a retry message.
- Full lifecycle is in [Privacy and GDPR Data Exports](../workflows/privacy-and-data-exports.md).

## Public profile (`/users/[username]`)

`SocialProfile`:

- Loads `usersApi.public(username)`, follower count (`socialApi.followerCount`), and for signed-in viewers the follow
  state/block status.
- 401/private: shows “Sign in to view this profile” for guests; an authenticated viewer gets the profile header but
  profile-scoped lists/posts may be denied by the backend.
- Own profile shows “Edit profile”; other signed-in viewers get Follow/Unfollow (optimistic state, count refresh) and a
  block menu.
- Tabs: overview, public watchlists, comments. Public lists are loaded with `watchlistApi.publicByUser` and **fail closed**
  if any returned list is not `public`; comments use `postsApi.byPublicAuthor`.
- Blocked state hides activity and disables follower lists/watchlists; a block control allows block/unblock with
  confirmation.
- Follower dialog loads `socialApi.followers`; disabled for guests/non-followable states.

## Watchlist library (`/watchlists`, `/users/[username]/watchlists`)

`WatchlistLibrary`:

- Resolves the viewer with `usersApi.me()`. Signed in → default tab `mine`; guest → `public`.
- Tabs: My watchlists, Community (public), Trending. `?username` forces that user's lists and hides tabs.
- Data source:
  - mine/user: `watchlistApi.user(username, page, search)`.
  - public/trending: `watchlistApi.browse(kind, {days, limit})`.
- Pagination appends pages; `next` toggles load-more.
- Search:
  - mine/username sends `q` to the server.
  - community/trending filters only the **loaded** collections client-side (the UI says so).
- Refreshes on `watchlists-changed`, `auth-session-changed`, `storage`, and `focus`.
- New watchlist dialog uses `ListForm`; create posts to `user/<username>/`.
- Cards show visibility badge (private/public/followers), owner, item count, artwork (or placeholder).

`lib/watchlist-events.ts` defines `WATCHLIST_CHANGED` and `watchlistRefreshEvents`; mutations dispatch the event, mounted
views reset pages and reload.

## Watchlist detail (`/watchlists/[id]`)

`WatchlistDetail`:

1. Caches `{detail, me}` per `id:attempt:revision` so pagination/search does not refetch list metadata.
2. Loads `watchlistApi.detail(id)` (optional auth) and `getSession()` in parallel.
3. If signed in: `watchlistApi.items(id, page, search, status)`; guest: filters the detail's embedded items locally.
4. Computes status totals **client-side** from `detail.items` (the `/stats/` endpoint exists but this page does not call it).
5. Sets `owner` when `me.username === detail.owner_username`; `guest` when no session.
6. Shows list visibility, owner, description, item grid/list, search/status filters, pagination, and stats.
7. Owner actions: edit list (`ListForm`), delete list (except default; backend rejects), add titles (`AddTitles`),
   remove item, change status, move item to another owned list.
8. Guest/non-owner: read-only list per visibility; actions that need auth send the user to login.
9. Mutations are guarded by a lock ref; success refreshes `useLibrary()`, shows a notice, resets to page 1, and emits the
   watchlist revision event. Failure keeps an error notice and does not claim success.
10. `move` loads `allMyLists()` for destinations, then posts `move/<media_id>` with from/to ids.
11. `remove`/status use the detail endpoints and reload.

### Library provider

`LibraryProvider` (wraps the app):

- Loads `loadMediaLibrary(path)` into `{saved, reactions}`.
- States: `loading`, `guest` (401), `ready`, `error`.
- Refreshes on path change, `auth-session-changed`, and storage.
- `run(key, action)` is a per-operation lock: runs the action, always refreshes, rethrows on failure; duplicate calls
  return false.
- `mediaKey`/`libraryEntry` match saved entries by `media__tmdb_id` + `media__media_type`.

## API client mapping

| Client | Endpoints/flow |
|---|---|
| `users-api.ts` | `me` (including `has_password`), public profile, update, avatar upload/removal, `ProfileError`, avatar URL |
| `social-api.ts` | follow/unfollow toggle, followers/following, counts |
| `community-api.ts` | rating stats/top/bulk, my posts, blocks |
| `watchlist-api.ts` | lists/items/toggle/move/stats, `byMedia(id, page, pageSize=5)`, visibility/status labels, page normalization |
| `library-api.ts` | saved/reaction library, toggle reaction |
| `analytics-api.ts` | AI taste profile |
| `gdpr-api.ts` | export list/request/status/link/revoke/download |
| `watchlist-events.ts` | global refresh event |

## Guest, private, and error behavior

| State | UI |
|---|---|
| Profile 401 | Sign-in prompt |
| Private profile | “This profile is private” or sign-in prompt |
| Blocked | Activity hidden, follow/lists disabled |
| Watchlist guest | Public/trending browse; owner actions hidden |
| Watchlist non-owner | Read-only visible list |
| Watchlist API failure | Error + retry |
| Editor validation | Inline field errors; unsaved-change guard |
| Security 401/429/5xx | Sign-in/wait/service messages |
| Analytics 401 | Sign-in message |
| Export 202/409/410 | Preparing/failed/expired messages |

## Related pages

- [Frontend Routing and Proxy](routing-and-proxy.md)
- [Frontend Session and API Clients](session-and-api-clients.md)
- [Accounts, Profiles, and Social Graph](../workflows/accounts-and-profiles.md)
- [Media Catalog, Discovery, Ratings, and Watchlists](../workflows/media-catalog-and-watchlists.md)
- [Privacy and GDPR Data Exports](../workflows/privacy-and-data-exports.md)
