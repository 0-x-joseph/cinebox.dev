# CineBox profiles

## Social profiles

`/users/{username}` is the community profile, with a follow/unfollow action,
live counts, paginated follower/following dialogs, profile sharing and exact
username lookup. `/profile` remains the account editor; its Public profile link
opens the community view. Owners see Edit profile instead of a self-follow button.
Private profiles stay hidden from other viewers. All social endpoints require
authentication; a username lookup is navigation, not a user-search API.

The client calls all five existing social endpoints through `/backend/api/v1`:
`followers/{username}`, `followers/{username}/count`,
`following/{username}/count`, `followings/{username}`, and
`toggle-follow/{user_id}` under `social/`. Django wraps list records in `data`
and pagination in `meta.pagination`. Follower rows use `record.follower`;
following rows use `record.following`. Pagination stays on the same-origin proxy.
The existing authenticated request helper shares one token refresh across callers.

The toggle endpoint accepts the user UUID returned by the backend. The client
also supports legacy numeric IDs and encodes the ID as a path segment. The backend's
`UserPublicSerializer` must include a read-only `id`, including nested social
records. This change has been applied to the local backend source and running
API container. Other deployments must include that serializer change and
rebuild/restart their API. Existing cached public profiles expire after five
minutes. No database migration is needed.

Follow state is read from the viewer's paginated following list, including later
pages. For very large accounts, a dedicated relationship field on the profile
response would avoid that scan. Buttons are locked during writes, use the server's
confirmed status, and refresh counts. After an uncertain failed toggle, Refresh
connection reads the state before allowing another write, avoiding accidental
double toggles. Lists include loading, empty, retry and Load more states; native
modal dialogs trap focus, close with Escape and restore focus to the trigger.

Run `PLAYWRIGHT_MODULE=/path/to/playwright node scripts/social.smoke.mjs` against
the running frontend. It tests the actual response envelope with mocked endpoints,
token refresh, pagination, follow state persistence, duplicate clicks, a lost
toggle response, count updates, list failures, focus restoration, profile states,
account-editor navigation and widths from 320 to 1440 pixels. It saves screenshots
to `/private/tmp/cinebox-social-desktop.png` and `cinebox-social-mobile.png`.
The feature was also checked through the real local Django API with two temporary
accounts; follow, reload, counts, lists and unfollow passed, then the accounts were
removed. These checks do not establish whole-platform release readiness.

## Account editor

`/profile` loads the signed-in user through `GET /api/v1/users/me/`, and saves
changed fields using multipart `PATCH` to the same endpoint. The response only
contains a confirmation message, so the editor refetches the profile after save.
`/users/{username}` uses the public-profile endpoint and handles private (204),
missing (404), and unauthenticated (401) responses. Public pages only render
public fields, never email or account settings.

The editor supports display name, username, email, bio, avatar, timezone,
language, and privacy. First/last names are read-only in the current serializer.
Phone, addresses, account deletion, and notification preferences are omitted
because these endpoints do not provide them. Language stores an account
preference; it does not translate the interface.

The API client reuses the application's token storage, refreshes expired access
tokens once, and preserves field errors and unsaved changes. It does not send
credentials to avatar hosts. Image uploads accept JPG, PNG, and WebP up to 5 MB;
the backend remains responsible for file validation. The Next proxy supports
PATCH and preserves multipart boundaries and image-file paths.

The running Django project has no media-serving configuration. The separate
`backend-profile-avatars.patch` at the repository root adds `MEDIA_ROOT` and
`MEDIA_URL` and serves uploads in development. Apply it from the backend
repository root with `git apply --check /path/to/backend-profile-avatars.patch`,
then `git apply /path/to/backend-profile-avatars.patch`. Production must serve
that media directory through its web server or storage service. Existing files
in the old `avatars/` location need moving to `uploads/avatars/` when adopting
the new configuration. No Django files were modified by this frontend change.

The launch intro adapts the supplied expanding-logo, inset-border and light-trail
animation using CSS modules and CineBox branding. It runs once per browser
session, supports Skip/Escape, keeps content inert while visible, and skips
animation when reduced motion is requested. No styled-components dependency is
required.

Run `PLAYWRIGHT_MODULE=/path/to/playwright node scripts/profile.smoke.mjs` with
the frontend running. It uses isolated browser contexts and mock profile data,
and covers refresh, load/save, validation/discard, public/private/missing states,
guest access, responsive widths and intro behavior. Screenshots are saved to
`/private/tmp/cinebox-profile-desktop.png` and `cinebox-profile-mobile.png`.

## Personal analytics delivery

Analytics reads `ai/analytics/users/me/` using session cookies and refreshes every
15 seconds while visible, and when the tab regains focus. Django records normal
media, reaction, review, and watchlist actions in its activity outbox. Celery Beat
dispatches pending interactions to the worker, which imports them into AI. Do not
duplicate these events by posting them again from the frontend.

With separate local Docker projects, both the backend API and **worker** need
`AI_SERVICE_URL=http://ai-api:8000` and access to the external `ai_default` network.
Configuring only the API lets analytics load but leaves its data empty. Check
worker delivery errors and undelivered `Interaction` rows; exhausted retries need
to be replayed after connectivity is restored.

The analytics dashboard uses the shared shadcn Card and Button components, with
shadcn Chart/Recharts for activity, format, rating, and decade distributions.
Chart data is all-time: weekday/time-of-day controls change grouping, not a date
filter. Charts expose tooltips and expandable data tables; format counts remain
visible in the legend. The dashboard keeps empty distributions empty and respects
reduced motion. Run `node scripts/profile-analytics.smoke.mjs` against the dev server
to check responsive layouts, chart controls, refresh, and session/error states.

## Community and account tools

Profile navigation now includes My ratings, My posts, and Blocked users.
Account security includes a current-password/new-password form with backend
validation. Password values are cleared after a successful change.

My ratings reads the rating history and summary endpoints. Scores can be edited
individually in the list and saved together through the bulk endpoint. Search
adds movie/TV titles to the draft; failures retain changes for retry. Rating
removal is also available on media details. Media pages show separate TMDB and
CineBox community scores, including the community distribution. Discover includes
community top-rated titles with at least one vote. Personal rating changes refresh
the displayed community statistics.

My posts reads the paginated author history and links back to each media's
discussion. Public profiles check block status and disable follow/message actions
when either member has blocked the other. Blocking has a confirmation step;
unblocking is available on the profile and in the account's blocked-users list.

Checks:

```sh
npx tsc --noEmit
node scripts/community-features.smoke.mjs
node scripts/community-features.live.mjs
```

The smoke suite mocks the API envelope and covers all eight features, CSRF,
failed-save recovery, pagination and mobile widths. The explicit live suite uses
the running Docker backend, creates temporary accounts/media, verifies real
writes and reload persistence, and removes its fixtures in `finally`. It accepts
`TEST_BASE_URL` and `TEST_BACKEND_CONTAINER` (default `backend-api-1`).
