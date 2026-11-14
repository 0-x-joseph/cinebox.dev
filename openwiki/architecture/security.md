---
type: architecture
title: Security and Authentication Model
description: Identity planes, cookie and CSRF rules, OAuth/MFA/passkey flows, per-domain authorization, blocks and privacy, internal AI JWT, secret handling, upload validation, and private object storage.
tags: [security, authentication, authorization, jwt, csrf, oauth, passkeys]
sources:
  - id: openwiki-source-5f5b95b3d6a215fa02ceb945
    resource: repo://.env.example
  - id: openwiki-source-0c6475ac3178a8e65415807d
    resource: repo://apps/ai/app/core/auth.py
  - id: openwiki-source-107abc639acd5b0493810901
    resource: repo://backend/apps/ai_gateway/client.py
  - id: openwiki-source-9aabeaee17d04a67b1c4feca
    resource: repo://backend/apps/ai_gateway/services/proxy.py
  - id: openwiki-source-2b84e37648dc40c7141deb6a
    resource: repo://backend/apps/ai_gateway/token.py
  - id: openwiki-source-5336b6f28771ec0a92534b87
    resource: repo://backend/apps/ai_gateway/views.py
  - id: openwiki-source-fad22b00ccb221071d6dd605
    resource: repo://backend/apps/authentication/views/cookies.py
  - id: openwiki-source-60389b8b3d2cf6ec3c2c0244
    resource: repo://backend/apps/authentication/views/mfa.py
  - id: openwiki-source-04f03741b4ab1344edd40b34
    resource: repo://backend/apps/authentication/views/session.py
  - id: openwiki-source-a4d782ef05e663547cfdd770
    resource: repo://backend/apps/authentication/views/social.py
  - id: openwiki-source-e81e3c78fdc09b61f3cedbe4
    resource: repo://backend/apps/chat/services.py
  - id: openwiki-source-2afd0fd08a8b88fc010382b7
    resource: repo://backend/apps/gdpr/views.py
  - id: openwiki-source-e71e0dfbf13125a8969c024b
    resource: repo://backend/apps/health/services.py
  - id: openwiki-source-40e8be96c61dd74ee3966241
    resource: repo://backend/apps/notifications/managers.py
  - id: openwiki-source-e0ab9d54b3a0c945e536089a
    resource: repo://backend/apps/notifications/models.py
  - id: openwiki-source-c733d76f7f0369baa3d647e3
    resource: repo://backend/apps/notifications/services.py
  - id: openwiki-source-d7c72bf8f7866d1d679fc1aa
    resource: repo://backend/apps/posts/services.py
  - id: openwiki-source-d83054e232be3f4e5b7509c1
    resource: repo://backend/apps/social/services/block.py
  - id: openwiki-source-b806128bb2abc96e7a5e4eb5
    resource: repo://backend/apps/users/avatar.py
  - id: openwiki-source-5bab3468019e57e34e219c61
    resource: repo://backend/apps/users/services.py
  - id: openwiki-source-1e3cdf6c43c5699a84df217c
    resource: repo://backend/apps/watchlists/managers.py
  - id: openwiki-source-b019f62e56b4089ecd85b571
    resource: repo://backend/apps/watchlists/services.py
  - id: openwiki-source-608014c17b77ec6bbac0cd9e
    resource: repo://backend/core/middlewares.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-a1d6287d1de0de2f8acd517c
    resource: repo://backend/core/storage.py
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
---

# Security and Authentication Model

CineBox separates browser identity (HttpOnly JWT cookies), OAuth bootstrap (Django sessions), a short-lived internal
service token (HS256 JWT), and Django-admin sessions. Authorization is not centralized: DRF has no default permission
class, so each view opts in and each domain service enforces ownership, visibility, and block rules. This page describes
the planes and the rules that are actually implemented.

Detailed implementation pages:

| Area | Page |
|---|---|
| Users/auth app, MFA, passkeys, OAuth adapters | [Users and Authentication App Internals](../backend/users-and-auth.md) |
| AI proxy allowlist, internal JWT, SSE relay | [AI Gateway Backend](../backend/ai-gateway.md) |
| Frontend cookie/CSRF/refresh behavior | [Frontend Session and API Clients](../frontend/session-and-api-clients.md) |
| Private object storage and bucket policy | [Object Storage and Seed Data](../devops/storage-and-seeds.md) |
| Profile/social/block rules | [Social Graph Backend](../backend/social.md) |
| GDPR export access and storage | [GDPR and Demo Data Backend](../backend/gdpr-and-demo-data.md) |

## Identity planes

| Plane | Artifact | Lifetime / scope | Verified by | Used for |
|---|---|---|---|---|
| User JWT access | `access-token` HttpOnly cookie (also accepted as `Authorization: Bearer`) | 5 minutes in production, 30 minutes when `DEBUG=True`; `SameSite=Lax`, `Secure` by default | `JWTCookieAuthentication` / SimpleJWT `JWTAuthentication` | Normal API requests and the WebSocket handshake |
| User JWT refresh | `refresh-token` HttpOnly cookie, path `/api/v1/auth/` before the Next.js proxy rewrites it to `/backend/api/v1/auth/` | 1 day; rotation disabled; blacklist app installed | `CookiesOnlyTokenRefreshView` | Obtain a new access token once |
| Django session | `sessionid` HttpOnly cookie | Session lifetime; path `/` because Django admin shares it | `SessionAuthentication` | OAuth callback bootstrap and Django admin |
| MFA challenge | `ephemeral_token` response field | `MFA_EPHEMERAL_TOKEN_TIMEOUT` seconds (default 300) | `MFAVerifyView` | Redeem a TOTP/recovery code after password verification |
| Passkey challenge | WebAuthn challenge / session id | One ceremony | `dj_rest_auth.passkeys` views | Passwordless login; credentials scoped to `PASSKEY_RP_ID` |
| Internal AI JWT | `X-Internal-Auth` header | 60 seconds | FastAPI `get_current_user_id` | Django → AI service calls that need a verified user id |
| Django admin session | `sessionid` + CSRF | Staff session | Django admin / dj-control-room | Operational administration only |

`SIMPLE_JWT` sets `CHECK_REVOKE_TOKEN=True`, so password changes and resets revoke existing JWTs, not just sessions.
`ROTATE_REFRESH_TOKENS` and `BLACKLIST_AFTER_ROTATION` are both `False`.

## Cookie, CSRF, and CORS rules

- `REST_AUTH` sets `USE_JWT=True`, `JWT_AUTH_HTTPONLY=True`, `JWT_AUTH_COOKIE_USE_CSRF=True`, and
  `JWT_AUTH_REFRESH_COOKIE_PATH="/api/v1/auth/"`. Tokens are kept out of JSON bodies.
- The login, register, MFA, passkey, refresh, and social-session views explicitly call
  `JWTCookieAuthentication().enforce_csrf(request)` through `CookieIssuingCSRFMixin`, so cookie-authenticated
  state-changing calls require the CSRF token.
- `core.middlewares.CSRFTokenMiddleware` makes Django issue the `csrftoken` cookie for `/api/` responses; the
  frontend reads only that cookie and sends `X-CSRFToken` on unsafe requests.
- `SESSION_COOKIE_SECURE=True`, `SESSION_COOKIE_SAMESITE="Lax"`, `SESSION_COOKIE_HTTPONLY=True`,
  `SESSION_COOKIE_PATH="/"`. Cookie `Secure` can be disabled only for local LAN HTTP testing; the default must stay on for
  public hosts.
- `CSRF_TRUSTED_ORIGINS` defaults to `http://localhost:3000` and `https://cinebox.dev`. `CORS_ALLOWED_ORIGINS` lists the
  local frontend and `https://cinebox.dev`, with `CORS_ALLOW_CREDENTIALS=True` so cookies can travel when a client uses a
  direct cross-origin call.
- Deployment defaults add `ACCOUNT_DEFAULT_HTTP_PROTOCOL=https`, `JWT_AUTH_SECURE=True` (with `JWT_AUTH_HTTPONLY`), and
  `SOCIAL_LOGIN_REDIRECT_URL=http://localhost:3000/login/?social=1`. The Compose anchor supplies the same values, and
  `.env.example` documents the overrides.
- OAuth callbacks end with a Django session. `POST /api/v1/auth/session/` uses `SessionAuthentication`, which enforces
  CSRF on the exchange; this is what prevents another origin from spending an ambient OAuth session. The endpoint then
  issues JWT cookies.
- The Next.js `/backend` proxy rewrites all `Set-Cookie` paths to `/backend...`, so the browser never attaches a backend
  cookie to the wrong path and the frontend remains same-origin. See
  [Frontend Routing and Proxy](../frontend/routing-and-proxy.md).

## Authentication flows

Details and request/response examples are on the [Authentication and Account Lifecycle](../workflows/authentication.md)
page. Security-relevant behavior:

- Password login returns JWT cookies, or an MFA challenge when TOTP is enrolled. TOTP is 6 digits, 30-second period, 10
  recovery codes; activation uses a signed activation token to avoid trusting a client-supplied secret.
- Passkeys are WebAuthn. `PASSKEY_RP_ID` must equal or be a registrable suffix of the origin that runs the ceremony; the
  default is `cinebox.dev` with origins `https://cinebox.dev`. Changing the RP ID invalidates every enrolled credential.
- Google and 42 OAuth use allauth's state handling. Missing provider credentials return `503` with the missing variable
  names; provider network failures return a safe `502`; a provider that returns no usable email produces a signup notice
  rather than an account. `TRUSTED_EMAIL_PROVIDERS` defaults to `forty_two`, which marks that provider's email verified.
- Email confirmation is `optional` by default; `ACCOUNT_PREVENT_ENUMERATION=True` and unique email are enabled.

## Authorization by domain

DRF's `REST_FRAMEWORK` defines no `DEFAULT_PERMISSION_CLASSES`, so the default is `AllowAny` and every protected view
declares `IsAuthenticated` (or a project permission class). The table is the effective matrix.

| Domain | Public | Authenticated / conditioned |
|---|---|---|
| Media | All `/api/v1/media/*` endpoints (`AllowAny`) | — |
| Auth | Register, verify email, resend email, token, refresh, password reset, social login/callback (`AllowAny`) | Password change, logout, MFA verify/activate, passkeys require the appropriate session/credential |
| Users | — | `GET/PATCH /users/me/`, avatar upload; `GET /users/<username>/` returns a private profile to any authenticated viewer but `401` to guests |
| Social | — | All follow/block endpoints require authentication; follow is forbidden if either user has blocked the other |
| Posts | Detail, thread, media feed, and vote-state reads use `permission_classes([])`/`AllowAny` | Create, reply, edit, delete, my-posts require authentication; author-only edit/delete; private-profile movie lists use `enforce_profile_content_access` |
| Reactions | Post vote state (`permission_classes([])`) | Media reactions, vote toggles, bulk reactions require authentication |
| Preferences | Media rating stats and top-rated (`permission_classes([])`) | Set/delete rating, my ratings, bulk writes, user summary require authentication |
| Watchlists | Public lists, trending, lists containing media, user public lists, public search (`AllowAny`) | My lists, item writes, stats, in-list search require authentication; detail uses `IsAuthenticatedOrReadOnly` + `IsOwnerOrReadOnly` |
| Notifications | — | All endpoints require authentication and always scope to `request.user`; a different `username` path returns 404 |
| Chat | — | All REST and WebSocket access requires authentication plus conversation participant membership; block checks apply |
| GDPR | — | All export endpoints require authentication; every lookup goes through `ExportService.get_owned(request.user, pk)` |
| AI gateway | `POST /ai/recommend/by-description/`, `/by-cast/`, `/by-covers/` | Chat, interactions, for-you, catalog/operations/overview analytics, and user analytics require authentication |
| Health | All four health endpoints | — |

### Private profiles and blocks

`UserService.get_profile` allows any authenticated viewer to read a private profile; guests get `401`. However,
`UserService.enforce_profile_content_access` denies everyone except the owner when `is_private=True`, and denies both
directions of a block. That helper guards profile-scoped watchlists (`get_user_public_watchlists`) and a user's movie
posts (`list_movies_by_author`). Public discovery feeds (`/watchlist/public/`, `/watchlist/trending/`) do **not** consult
blocks, so a public list can still appear there.

Blocking, in `BlockService.block`:

1. Rejects self-blocks.
2. Deletes every `Follow` in both directions.
3. Invalidates follow and block caches.
4. Causes follow attempts to fail with `PermissionDenied`.
5. Suppresses notification creation and filters existing notifications from either party.
6. Blocks direct-conversation creation and rejects messages in an existing direct conversation (`ConversationAccessService`).
7. Causes profile-scoped content routes to return `403`.

### Notification authorization and deduplication

`NotificationQuerySet.inbox_for` always filters on `recipient=request.user` and excludes actors in either block
direction. Notification creation independently returns `None` for self-actions, inactive recipients, blocked
relationships, deleted posts, and unsupported event types.

- Vote alerts are emitted for both `upvote` and `downvote`. A new vote or direction switch creates the corresponding
  alert once per actor/target/direction; removing a vote does not create an alert, and unchanged or metadata-only saves
  are ignored.
- Reply alerts go only to the parent author; `@username` text is plain text and creates no notification.
- Post edits and deletions create `post_updated`/`post_deleted` alerts for the parent author and the authors of descendant
  replies. Each action carries an `activity_id`, and the uniqueness constraint is per recipient and activity, so repeated
  or concurrent writes cannot duplicate the alert.
- A deleted post cannot be the target of a vote or reply notification.

### Chat and conversation authorization

`ConversationAccessService.require_participant` checks the `ConversationParticipant` row on every REST request and on
WebSocket connect and message send. Direct conversations additionally call `require_unblocked` for the other participant.
A non-participant receives `404`/`403` rather than learning whether the conversation exists.

### AI gateway boundary

`AIProxyService.resolve` accepts only the paths in its `ENDPOINTS` map. It rejects percent-encoded separators, backslashes,
`.`/`..` segments, empty segments, and any path not in the allowlist with `404`; it rejects a wrong verb with `405`; it
validates body and query serializers before forwarding. The catch-all `/api/v1/ai/<path>` route is therefore not an open
proxy.

For authenticated calls, `AIClient` mints an internal JWT with `sub`-equivalent `user_id`, `iat`, and `exp` (60 seconds),
signed HS256 with `AI_SERVICE_SECRET`. Public recommendation calls carry no token. The FastAPI service requires the header
on protected routes and rejects missing, expired, wrong-signature, or `user_id`-less tokens with `401`.

> The AI README describes the claims as `sub` and `iss`; the implementation in `backend/apps/ai_gateway/token.py` and
> `apps/ai/app/core/auth.py` uses `user_id`, `iat`, and `exp`. Trust the code.

Backend readiness/detailed probes call `AI_SERVICE_URL/ai/health` with no `Authorization` or `X-Internal-Auth` header,
2-second connect/1-second read timeouts, and redirects disabled. Probe failure details are generic and do not echo
internal hosts or credentials.

## Intentional public surfaces

The following are public by design, and should be reviewed before exposing a production deployment beyond its intended
audience:

- The entire media catalog and TMDB search/discover/trending/genres surface.
- Post detail, thread, media feed, and vote-state reads; public watchlists and public search.
- Public media rating statistics and top-rated lists.
- AI `by-description`, `by-cast`, and `by-covers` recommendations at the Django gateway. The direct AI routes are also
  public for those three endpoints, plus catalog/operations/overview analytics and `/ai/health`.
- Registration, login, password reset, email verification, and OAuth start/callback.
- `/api/v1/schema/`, `/api/v1/docs/`, and `/api/v1/redoc/` (drf-spectacular views have no explicit permission class).
- Health endpoints and `/metrics` on the internal network (nginx does not route `/metrics` publicly).

`analytics/catalog`, `analytics/operations`, `analytics/overview`, and `analytics/users/me` are authenticated at the Django
gateway even though the AI service itself marks the first three public.

## Secrets and storage isolation

- Secrets are supplied through the root `.env` and `.secrets/` and are never committed. Required values include
  `SECRET_KEY`, `AI_SERVICE_SECRET`, database passwords, `TMDB_API_KEY`, provider API keys, OAuth client secrets, SMTP
  credentials, three S3 key pairs, Grafana credentials, Elasticsearch/Kibana passwords and encryption keys, and the
  Discord webhook file. Variable names are listed in [Configuration Reference](../reference/configuration.md).
- `AI_SERVICE_SECRET` must match in Django and the AI service; it is the sole signing key for internal JWTs.
- SeaweedFS uses separate identities for bootstrap (policy only), application (Django/AI object access), and Elasticsearch
  snapshots. Anonymous reads are limited to `avatars/*` and `static/*`.
- GDPR archives live under `gdpr-private-data/`, use `AWS_QUERYSTRING_AUTH=True` with a 1-hour expiry, and are served by an
  authenticated download view or a presigned URL. See [Privacy and GDPR Data Exports](../workflows/privacy-and-data-exports.md).

## Upload validation

The only user file upload is the avatar (`POST /users/me/avatar/`, `AvatarService`):

- Maximum 5 MB and maximum 4096×4096 pixels.
- Only JPEG, PNG, and WebP are accepted; Pillow re-encodes the image at quality 85, strips metadata by writing a clean
  image, converts transparency to white for JPEG, and rejects decompression bombs/unreadable files.
- Objects are stored under `<user-id-prefix>/<uuid>.<ext>` using the public `avatars` alias; the previous object is deleted
  after the database transaction commits.

There is no general-purpose media upload endpoint.

## Related pages

- [Authentication and Account Lifecycle](../workflows/authentication.md) — the user-facing flows.
- [AI Gateway, Recommendations, and Chat](../workflows/ai-recommendations-and-chat.md) — internal token use and proxy
  behavior.
- [Privacy and GDPR Data Exports](../workflows/privacy-and-data-exports.md) — private archive handling.
- [Configuration Reference](../reference/configuration.md) — secret names and defaults.
