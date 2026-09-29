# Intelligent Movies Social Platform API `ft_transcendence_api`

Backend API for the movie recommendation social platform.

Built with:
- Django
- Django REST Framework
- django-allauth + dj-rest-auth
- SimpleJWT
- Django Channels (WebSockets)
- Celery + Redis
- drf-spectacular (OpenAPI)
- PostgreSQL
- Daphne (ASGI)

---

# Overview

This service provides:
- User authentication
- User profiles
- Social features (follow/unfollow, block)
- Movie reviews and ratings
- Recommendation system APIs
- Notifications
- Reddit-style discussion posts (+1/-1 voting, hot ranking)
- Real-time chat (WebSockets) with presence

The application uses TMDB as a movie data provider but stores all platform-specific data internally.

---

# Tech Stack

- Python 3.14
- Django 6
- Django REST Framework
- django-allauth + dj-rest-auth
- SimpleJWT
- Django Channels + Daphne
- Celery + Redis
- PostgreSQL
- ecs-logging (Elastic Common Schema JSON)
- Docker

---

# Requirements

- Python 3.14
- PostgreSQL
- Poetry 2.x
- TMDB API Key

---

# Environment Variables

`.env.example` is the full list and the only thing that needs copying:

```bash
cp .env.example .env
```

The authentication and social-login variables it carries (see
[Authentication](#authentication) and [Social login](#social-login-42-intra-google)):

```env
# Confirmation / password-reset links, redirected to the SPA
EMAIL_CONFIRM_REDIRECT_BASE_URL=http://localhost:3000/email/confirm/
PASSWORD_RESET_CONFIRM_REDIRECT_BASE_URL=http://localhost:3000/password-reset/confirm/

# optional | mandatory
ACCOUNT_EMAIL_VERIFICATION=optional

# 42 Intra
FORTY_TWO_CLIENT_ID=
FORTY_TWO_CLIENT_SECRET=
FORTY_TWO_SCOPE=public
FORTY_TWO_REDIRECT_URI=http://localhost:3000/backend/api/v1/auth/social/42/login/callback/

# Google
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=http://localhost:3000/backend/api/v1/auth/social/google/login/callback/

# Providers whose emails count as already verified
TRUSTED_EMAIL_PROVIDERS=forty_two

# Where a non-social login sends the browser
LOGIN_REDIRECT_URL=http://localhost:3000/
```

Two related settings have defaults but are **not** in `.env.example`, so they are
easy to miss: `SOCIAL_LOGIN_REDIRECT_URL` (the landing page for a *social* login,
default `http://localhost:3000/login/?social=1`) and `CSRF_TRUSTED_ORIGINS`
(default `http://localhost:3000`, needed for the `POST /auth/social/token/` CSRF
header when the front-end is not on that origin).

`ENVIRONMENT` (`dev` / `stag` / `prod`) also labels the logs and sets their
verbosity; see [Logging (Elastic Common Schema)](#logging-elastic-common-schema).

Mail is sent over SMTP (`EMAIL_*`); with `ACCOUNT_EMAIL_VERIFICATION=optional` a
broken mail config only means the confirmation never arrives — login still works.

---

# Development Setup

## Clone repository

```bash
git clone
git checkout backend
cd backend
```

## Create virtual environment and install dependencies

Poetry manages the virtualenv (in `backend/.venv/`) and resolves everything
from `pyproject.toml` / `poetry.lock`:

```bash
poetry install
```

## Activate the environment (optional)

All commands below use `poetry run`, which needs no activation. If you prefer
an activated shell:

```bash
poetry shell
```

---

## Apply migrations

```bash
poetry run python manage.py migrate
```

---

## Create superuser

```bash
poetry run python manage.py createsuperuser
```

---

# Running the API

## Using Django development server

```bash
poetry run python manage.py runserver
```

Default:

* [http://127.0.0.1:8000](http://127.0.0.1:8000)

---

## Using Daphne (ASGI)

```bash
poetry run daphne -b 127.0.0.1 -p 8000 core.asgi:application
```

`manage.py runserver` also serves the WebSockets: it uses `ASGI_APPLICATION`
through daphne when that package is installed. Daphne is what production runs on.

---

# Production

Run using Daphne (the container's entrypoint):

```bash
poetry run daphne -b 0.0.0.0 -p 8000 core.asgi:application
```

---

# Docker / Docker Compose

The full stack is defined in `docker-compose.yml` (run from `backend/`):

| Service | Image | Role |
|---|---|---|
| `nginx` | built from `docker/nginx/` | TLS-terminating reverse proxy, ports `80`/`443` — the only entrypoint |
| `api` | `api` (built from `docker/Dockerfile`) | Django API behind nginx, served by Daphne (ASGI) |
| `worker` / `beat` | `api` | Celery delivery worker + 10 s outbox drain tick |
| `migrate` | `api` | One-shot `migrate`; `api`/`worker` start only after it exits 0 |
| `db` | `postgres:16-alpine` | PostgreSQL (used when `DB_HOST` is set) |
| `redis-celery` | `redis:7-alpine` | Celery broker (`noeviction` + AOF) |
| `redis-channels` | `redis:7-alpine` | Django Channels layer — chat fan-out, group membership (`noeviction`) |
| `redis-cache` | `redis:7-alpine` | Django cache (`allkeys-lru`, ephemeral) |

## Run the stack

```bash
cd backend
export SECRET_KEY=... TMDB_API_KEY=... AI_SERVICE_SECRET=...
export DB_NAME=... DB_USER=... DB_PASSWORD=...
docker compose up -d --build
docker compose ps
curl -k https://127.0.0.1/api/v1/health/ready/
```

Required env (compose fails fast if unset): `SECRET_KEY`, `TMDB_API_KEY`,
`AI_SERVICE_SECRET`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`. Defaults that usually
need overriding per environment: `AI_SERVICE_URL`, `CELERY_BROKER_URL`,
`REDIS_CHANNEL_URL`, `REDIS_CACHE_URL`, `ALLOWED_HOSTS`.

On first boot nginx generates a self-signed cert; mount real certs at
`/etc/nginx/certs/tls.crt` + `tls.key` (see `nginx/entrypoint.sh`).

## Container user

The shared backend image runs as `app` (UID/GID `10001:10001`), including the
API, Celery worker, beat, and migration command. `/app`, `/app/logs`, and
`/app/staticfiles` are writable by this user so beat can create its schedule
and PID files and the API can run `collectstatic`.

When upgrading a stack that previously ran as root, repair the existing
`staticfiles` volume's ownership once before recreating the services:

```bash
docker compose build api
docker compose run --rm --no-deps --user 0:0 api chown -R 10001:10001 /app/staticfiles
docker compose up -d api worker beat
docker compose exec worker id
```

The final command should report `uid=10001(app) gid=10001(app)`. The temporary
root container only repairs volume permissions; normal services use the image's
non-root default. Fresh static-file volumes inherit ownership from the image.

## Useful commands

```bash
docker compose logs -f api          # follow API logs
docker compose logs worker          # delivery worker logs
docker compose exec api python manage.py createsuperuser
docker compose exec api python manage.py shell
docker compose down                 # stop, keep data
docker compose down -v              # stop and wipe volumes (fresh DB)
```
---

# Authentication

All routes are namespaced under `/api/v1/` and served by the `authentication` app.

`django-allauth` owns the flows (email confirmation, password reset); `dj-rest-auth`
exposes them as REST endpoints; tokens are **SimpleJWT** access/refresh pairs, not
DRF's `authtoken` `key`.

```txt
POST   /api/v1/auth/register/                    Create an account (sends a confirmation email)
POST   /api/v1/auth/register/verify-email/       Confirm an address with the emailed key
POST   /api/v1/auth/register/resend-email/       Send the confirmation email again
POST   /api/v1/auth/token/                       {access, refresh}
POST   /api/v1/auth/token/refresh/               Rotate a refresh token
POST   /api/v1/auth/token/verify/                Check a token
POST   /api/v1/auth/logout/                      Blacklist a refresh token
POST   /api/v1/auth/password/reset/              Email a reset link
POST   /api/v1/auth/password/reset/confirm/      Set a new password
```

Send `Authorization: Bearer <access>` on authenticated requests.

There is no `/api/v1/auth/user/` route: `UserDetailsView` is commented out in
`apps/authentication/urls.py`, so profile reads and writes go through
`/api/v1/users/...` instead.

`ACCOUNT_LOGIN_METHODS` is `{username, email}`, so `POST /api/v1/auth/token/`
takes either as `username`; the user model is `users.User` (UUID primary key).

## Email links

allauth builds the links in its emails with `reverse()` and would otherwise serve its
own HTML forms. Both are redirected to the frontend instead, carrying the key in the
path for the SPA to POST back. `views.py` strips any trailing slash off the base before
appending, so both shapes of setting work:

| Link in the email | Lands on | Then POST |
| --- | --- | --- |
| Confirmation | `$EMAIL_CONFIRM_REDIRECT_BASE_URL/<key>` | `register/verify-email/` with `{key}` |
| Password reset | `$PASSWORD_RESET_CONFIRM_REDIRECT_BASE_URL/<uidb64>/<token>` | `password/reset/confirm/` with `{uid, token, new_password1, new_password2}` |

Both base URLs are settings (default `http://localhost:3000/email/confirm/` and
`http://localhost:3000/password-reset/confirm/`) — see `backend/.env.example`. The
names allauth reverses while sending those emails (`account_confirm_email`,
`account_email_verification_sent`, `password_reset_confirm`, `account_reset_password`,
`account_reset_password_from_key`) are mounted in `apps/authentication/urls.py`;
without them the flow ends in a 500.

`ACCOUNT_EMAIL_VERIFICATION` is `optional`: the confirmation email goes out but login
is never blocked. Set it to `mandatory` to require a confirmed address.
`ACCOUNT_UNIQUE_EMAIL` is on and `TranscendenceAccountAdapter.clean_email` lowercases,
so addresses are effectively case-insensitive and unique.

> **Front-end:** this API is called through the Next.js proxy at `/backend/api/v1/...`.
> The front-end changes required for this flow (proxy redirect/`Set-Cookie` handling,
> `lib/auth-api.ts`, the new email/reset pages) are in the patch
> [FRONTEND_AUTH_E2E.patch](./FRONTEND_AUTH_E2E.patch).

## Breaking changes

The previous hand-written auth views were removed in favour of the library
endpoints:

| Before | Now |
| --- | --- |
| `POST /auth/register/` `{username, email, password}` → `{"messsage": "User created successfully"}` | `POST /auth/register/` `{username, email, password1, password2}` → `201 {access, refresh, user}` |
| `POST /auth/token/` → `{access, refresh}` | unchanged, still `{access, refresh}` (now `401` with SimpleJWT's own message) |
| `POST /auth/forgot-password/` | `POST /auth/password/reset/` |
| `POST /auth/reset-password/` `{reset_token, password, confirm_password}` | `POST /auth/password/reset/confirm/` `{uid, token, new_password1, new_password2}` |

Register is the biggest one: it now **returns a usable token pair**, so a client that
registered and then immediately called `/auth/token/` can drop that second round trip.
`user` is `{pk, username, email, first_name, last_name}` — not the full profile; fetch
that from `/api/v1/users/...`.

With `ACCOUNT_EMAIL_VERIFICATION=optional` the response is the token pair; set it to
`mandatory` and it becomes `201 {"detail": "Verification e-mail sent."}` with no tokens,
because the account cannot be logged into yet.

Every one of these sits inside the standard envelope (see
[Response Envelope](#response-envelope)), so the payloads above are the `data`
field, not the whole body.

Note the old `forgot-password/` response **included the reset token in the HTTP
body**; the library endpoint only ever emails it. Password validators from allauth
now apply at registration, so weak or common passwords are rejected (`400` with a
per-field `errors` object, e.g. `{"password1": ["This password is too short. ..."]}`).

Registration touches the cache through allauth's rate limiter, so a `500` on
`register/` in a bare local checkout means Redis (`REDIS_CACHE_URL`) is unreachable,
not that registration is broken.

---

# Social login (42 Intra, Google)

`django-allauth` drives the redirect; the tokens are the same SimpleJWT pair as
password login. Provider: **42 Intra** (allauth ships no 42 provider, and 42
publishes no OIDC discovery document, so it is a small hand-written one in
`apps/authentication/providers.py`).

Register these exact URLs in each provider's console (the values shipped in
`.env.example`, i.e. the front-end proxy paths):

```txt
42 Intra (intranet → Settings → Applications)
    http://localhost:3000/backend/api/v1/auth/social/42/login/callback/
Google (Cloud console → Credentials → your Web application client)
    http://localhost:3000/backend/api/v1/auth/social/google/login/callback/
```

`FORTY_TWO_REDIRECT_URI` / `GOOGLE_REDIRECT_URI` override what allauth would
otherwise build from the incoming request host, which is what makes the proxy
work — the API never sees the browser's host. Point them at the direct API URLs
(`https://localhost/api/v1/auth/social/<provider>/login/callback/`) instead if the
front-end calls the API without the proxy.

With no override set, the callback URL is derived from the host you browse to, so
always use `localhost` and never `127.0.0.1` — a mismatch is rejected by 42.

A login view whose provider has no `client_id`/`secret` answers `503
provider_not_configured` and names the env vars to set, rather than redirecting
to a broken IdP. A callback that fails answers `502` (IdP unreachable) or `400
social_login_failed` / `social_login_rejected`.

## Flow

```txt
GET  /api/v1/auth/social/42/login/          302 to 42 (scope=public); also sets the CSRF cookie
GET  /api/v1/auth/social/42/login/callback/ 42's target: exchanges the code, starts a session,
                                             redirects to SOCIAL_LOGIN_REDIRECT_URL
GET  /api/v1/auth/social/google/login/      302 to Google (scope=profile email)
GET  /api/v1/auth/social/google/login/callback/  Google's target: same exchange
POST /api/v1/auth/social/token/             session cookie -> {access, refresh}
GET  /api/v1/auth/social/csrf/              (re)sets the CSRF cookie
```

`SOCIALACCOUNT_LOGIN_ON_GET` is on, so the login routes are plain `GET`s with no CSRF
pre-flight. Steps for the client:

1. Send the user to `GET /api/v1/auth/social/42/login/`.
2. They authorise at 42 and land back on `SOCIAL_LOGIN_REDIRECT_URL`
   (default `http://localhost:3000/login/?social=1`) with a Django session cookie
   set. **No tokens are in the URL** — that would put them in nginx access logs,
   proxy logs and browser history.
3. `POST /api/v1/auth/social/token/` with `credentials: include` and the
   `csrftoken` cookie echoed back in the `X-CSRFToken` header. The endpoint is
   cookie-authorised, so DRF's `SessionAuthentication` enforces CSRF; without
   the header it is a `403`.

## Linking to an existing account

`SOCIALACCOUNT_EMAIL_AUTHENTICATION = True`: a social login whose address the
provider *verified* is connected to the matching local account rather than
creating a second one, so a Google sign-in reaches the same user as a password
sign-in. An **unverified** address never connects.

42 is the exception: it sends no `email_verified` claim at all, so it is listed in
`TRUSTED_EMAIL_PROVIDERS=forty_two`, which marks its addresses verified
outright. The trade-off: whoever controls that address at 42 can sign in to the
matching account here. It is a single env var if you ever want it off — the
alternative is that every 42 user gets a separate account from their password
one.

Known asymmetry: Google's own claim is trusted, but allauth's
`GoogleProvider.extract_email_addresses` coerces it with `bool(...)`, so a
provider that ever returned the string `"false"` would read as verified. That is
allauth's code, not ours.

## Scope

`FORTY_TWO_SCOPE` defaults to `public`, the grant every 42 app is created with.
42 rejects an authorization request for a scope its app has not registered
("The requested scope is invalid, unknown, or malformed"). If `/v2/me` answers
403, enable the `user` scope in 42's app settings and set `FORTY_TWO_SCOPE=user`.

## Routes allauth reverses by name

These exist because allauth reverses them while sending mail or finishing a
login; a missing name is a 500 rather than an explanation.

```txt
GET /api/v1/auth/social/signup/                                  400: no usable email
GET /api/v1/auth/social/account/email-verification-sent/         200: confirmation sent
GET /api/v1/auth/account-confirm-email/<key>/                    302 -> frontend
GET /api/v1/auth/account/password/reset/                         200: how to request a reset
GET /api/v1/auth/account/password/reset/key/<uid>-<key>/         200: how to set the password
GET /api/v1/auth/password/reset/confirm/<uidb64>/<token>/       302 -> frontend
```

---

# Social (Follow / Block)

```txt
POST   /api/v1/social/toggle-follow/<user_id>/       Toggle follow/unfollow a user
GET    /api/v1/social/followers/<username>/          List a user's followers (paginated)
GET    /api/v1/social/followings/<username>/         List a user's followings (paginated)
GET    /api/v1/social/followers/<username>/count/    A user's follower count
GET    /api/v1/social/following/<username>/count/    A user's following count
POST   /api/v1/social/blocks/                        Block a user
DELETE /api/v1/social/blocks/<user_id>/              Unblock a user
GET    /api/v1/social/blocks/list/                   Users I have blocked
GET    /api/v1/social/blocks/blockers/               Users who have blocked me
GET    /api/v1/social/blocks/<user_id>/status/       Whether I have blocked this user
```

`<user_id>` is a UUID (`users.User` uses one for its primary key). Pagination is
DRF `LimitOffsetPagination`, `PAGE_SIZE=20`; the renderer hoists `count`/`next`/
`previous` out of the body and into `meta.pagination`, with the rows in `data`.

# Users

```txt
GET   /api/v1/users/me/            The authenticated user's own profile
PATCH /api/v1/users/me/            Update it
GET   /api/v1/users/<username>/    A user's public profile
```

---

# Media, Posts, Reactions, Ratings, Watchlists, AI

Live under `/api/v1/` in the apps listed in [Project Structure](#project-structure).
The schemas in `/api/v1/docs/` are generated from the views and are authoritative for
request and response bodies; the route map:

```txt
# media/  (TMDB-backed, all GET)
GET /api/v1/media/movies/<tmdb_id>/              GET /api/v1/media/tv/<tmdb_id>/
GET /api/v1/media/discover/movies/               GET /api/v1/media/discover/tv/
GET /api/v1/media/trending/                      GET /api/v1/media/genres/
GET /api/v1/media/search/<query>/                Cross-type search
GET /api/v1/media/search/movies/<query>/         GET /api/v1/media/search/tv/<query>/

# posts/  (discussion threads, +1/-1, hot ranking)
POST   /api/v1/posts/                   Create a post
GET    /api/v1/posts/me/                My posts
GET    /api/v1/posts/<post_id>/         A post
PATCH  /api/v1/posts/<post_id>/edit/    Edit
DELETE /api/v1/posts/<post_id>/delete/  Delete
POST   /api/v1/posts/<post_id>/reply/   Comment
GET    /api/v1/posts/<post_id>/thread/  A post and its replies
GET    /api/v1/posts/media/<media_id>/feed/

# reactions/
POST   /api/v1/reactions/media/<media_id>/          React to a movie/TV
DELETE /api/v1/reactions/media/<media_id>/          Remove that reaction
GET    /api/v1/reactions/media/<media_id>/state/    My reaction to it
POST   /api/v1/reactions/bulk/                      Reactions for many media at once
POST   /api/v1/reactions/posts/<post_id>/upvote/    POST …/downvote/
POST   /api/v1/reactions/posts/<post_id>/vote/      Set a vote
DELETE /api/v1/reactions/posts/<post_id>/vote/remove/
GET    /api/v1/reactions/posts/<post_id>/vote/state/

# preferences/  (ratings)
POST   /api/v1/preferences/media/<media_id>/rate/          Rate
DELETE /api/v1/preferences/media/<media_id>/rate/delete/   Remove the rating
GET    /api/v1/preferences/media/<media_id>/my-rate/       My rating for one media
GET    /api/v1/preferences/media/<media_id>/stats/         Aggregate stats
GET    /api/v1/preferences/media/top-rated/                Top rated
GET    /api/v1/preferences/ratings/me/                    My ratings
POST   /api/v1/preferences/ratings/bulk/                  Set many at once
GET    /api/v1/preferences/ratings/summary/               My summary

# watchlist/
GET    /api/v1/watchlist/public/  trending/  by-media/<media_id>/  mine/
GET    /api/v1/watchlist/user/<username>/             Also POST to create one
GET    /api/v1/watchlist/user/<username>/search/
GET    /api/v1/watchlist/<watchlist_id>/              Also PATCH, DELETE
POST   /api/v1/watchlist/<watchlist_id>/set-default/
GET    /api/v1/watchlist/<watchlist_id>/items/        POST to add an item
DELETE /api/v1/watchlist/<watchlist_id>/items/<media_id>/
PATCH  /api/v1/watchlist/<watchlist_id>/items/<media_id>/status/
GET    /api/v1/watchlist/<watchlist_id>/stats/        <watchlist_id>/search/
POST   /api/v1/watchlist/move/<media_id/>
GET    /api/v1/watchlist/toggle/<media_id>/          Also POST

# ai/  (relay to AI_SERVICE_URL, authenticated by AI_SERVICE_SECRET)
POST /api/v1/ai/chat/      Chat relay
GET|POST|PUT|DELETE /api/v1/ai/<path>   Everything else proxied through
```

---

# Health

```txt
GET /api/v1/health/            {"status": "healthy", "message": "API is running"}
GET /api/v1/health/live/       {"status": "live"}       — process liveness, no dependencies
GET /api/v1/health/ready/      Readiness: database + cache + pending migrations
GET /api/v1/health/detailed/   Same checks, per-check breakdown
```

`ready/` and `detailed/` return `503` with the failing check named if the database,
the cache or unapplied migrations disagree. `ready/` is what the Docker section
above curls. Metrics are on `django_prometheus` at the site root (`/metrics`).

---

# Notifications

Endpoints:

```txt
GET  /api/v1/notifications/<username>/           List a user's own notifications (paginated)
POST /api/v1/notifications/toggle-read/          Mark/unmark a notification as read
```

`POST /api/v1/notifications/toggle-read/` accepts a JSON body `{"id": <notification_id>}` and
toggles the `read` state of the given notification. Only the recipient may modify their own
notifications.

---

# Chat (WebSockets)

REST endpoints:

```txt
GET    /api/v1/chat/conversations/                          List my conversations
POST   /api/v1/chat/conversations/direct/                   Get or create a direct conversation
POST   /api/v1/chat/conversations/group/                    Create a group conversation
GET    /api/v1/chat/conversations/<id>/messages/            Message history (marks messages read)
GET    /api/v1/chat/presence/online/?ids=1,2,3              Online status for up to 200 users
```

WebSocket endpoints (proxied by nginx on `/ws/`, long timeouts):

```txt
ws://…/ws/chat/<conversation_id>/    Send/receive messages in a conversation
ws://…/ws/presence/                  Online/offline events + heartbeat
```

## WebSocket authentication

The access token travels in the `Sec-WebSocket-Protocol` header, never in the
query string (query strings end up in proxy access logs, which would leak
tokens). Two formats are accepted:

```txt
Sec-WebSocket-Protocol: jwt, <access_token>
Sec-WebSocket-Protocol: jwt.<access_token>
```

The server replies selecting the `jwt` subprotocol. A `?token=` query parameter
is rejected with close code `4401` (as are missing/invalid tokens).

## Frames

Client → server:

```json
{"action": "send", "body": "hello", "client_msg_id": "c1"}
{"action": "ping"}
{"action": "heartbeat"}
```

Server → client:

```json
{"type": "message", "message": {"id": 1, "conversation": 1, "sender": 8, "sender_username": "alice", "body": "hello", "created_at": "..."}, "client_msg_id": "c1"}
{"type": "error", "code": "blocked", "detail": "Messaging is not allowed between these users."}
{"type": "presence", "event": "online", "user_id": 8}
{"action": "pong"}
{"action": "heartbeat_ack", "online": true}
```

`client_msg_id` is echoed only to the sender, for optimistic-UI matching. Close
codes: `4401` unauthenticated, `4403` not a participant, `4404` conversation not
found. Messages between blocked users are refused (send) and not delivered
(receive). Both WS and REST chat endpoints are documented in Swagger/Redoc via
`drf-spectacular-websocket`.

---

# Response Envelope

`core.renderers.StandardJSONRenderer` is DRF's only renderer, so **every** `/api/v1/`
response — including the auth and social ones — arrives in this shape. The `data`
payloads quoted earlier in this file are the `data` field, not the whole body.

## Success Response

```json
{
    "success": true,
    "status_code": 200,
    "message": "OK",
    "data": {
    },
    "errors": null,
    "meta": {
        "api_version": "v1",
        "request_id": "a6e26606-019f-4f06-b2ba-bbd39e2a133e",
        "timestamp": "2026-05-16T17:53:33.306896+00:00"
    }
}
```

## Error Response

```json
{
    "success": false,
    "status_code": 401,
    "message": "Unauthorized",
    "data": null,
    "errors": {
        "detail": "Token is expired",
        "code": "token_not_valid"
    },
    "meta": {
        "api_version": "v1",
        "request_id": "61f66aa6-7439-47ab-acd8-76fdca1ae9b6",
        "timestamp": "2026-05-16T17:53:01.596630+00:00"
    }
}
```

`message` is the HTTP status phrase, so it carries no information of its own. Any
`2xx` puts the body in `data` and nulls `errors`; anything else does the reverse.
`meta.request_id` echoes an inbound `X-Request-Id` when the client sends one, and
`meta.pagination` (`count`/`next`/`previous`) is added for paginated list endpoints,
which use `LimitOffsetPagination` at `PAGE_SIZE=20`.

Validation errors keep their shape in `errors` rather than being flattened, e.g.
`{"username": ["A user with that username already exists."]}`. Anything that escapes
DRF's handler becomes a generic `500` with
`{"detail": "An unexpected error occurred. Please try again later."}` — the real
cause is in the logs, not the response.

---

# Logging (Elastic Common Schema)

Python log records are formatted by **`core.logging.ECSFormatter`**, a thin
subclass of Elastic's `ecs_logging.StdlibFormatter`, configured in
`core/settings.py`. Each record is one JSON line, including exception stack
frames escaped inside the JSON string. The library supplies timestamps,
lowercase levels, process/thread and source metadata, and `error.*` fields.

`log.level` is nested inside the `log` object, matching how ECS defines it
(`log` is a group and `level` is a field within it). The library's own
serialiser writes it as a flat dotted key beside that object instead;
`ECSFormatter` corrects that so the document is internally consistent. The one
remaining dotted key is `ecs.version`, which is a single top-level ECS field
name rather than a group, so it is left as it is.

`core/logging.py` also adds request metadata through a handler filter;
`apps/health/middlewares.py` emits access events. Application code passes ECS
field names directly in `extra=`.

## Output streams

| Stream | Handler | Used for |
| --- | --- | --- |
| stdout | `console` (`StreamHandler`) | Container log collection |
| `logs/app.log` | `file` (`RotatingFileHandler`) | Local debugging; rotates at 10 MiB with five backups |

Both handlers use the same formatter and request filter. `django`,
`django.server`, and `trans` have explicit handlers with propagation disabled;
other Python loggers inherit the root handlers. Celery's `setup_logging` signal
in `core/celery.py` applies this same configuration to workers and beat.

`ENVIRONMENT=prod` or `stag` selects `INFO`; other environments select `DEBUG`.
`service.environment` carries that value. The noisy `django.template`,
`django.db.backends`, `django.utils.autoreload`, and `asyncio` loggers start at
`WARNING`. Output levels are always lowercase (`info`, `warning`, `error`, …),
as emitted by the package.

Daphne runs with `-v 0`, which disables its own access log: it writes
Apache-style plain text directly to stdout, bypassing Python logging, so no
formatter can make it ECS. [The access log](#on-the-access-log-eventtype-access)
emits a richer event per request instead. Daphne's own logger records (the
`daphne.*` names) do flow through this configuration as ECS.

## Reading the logs

`docker compose logs` prefixes every line with the service and container name
(`api-1  | …`), which is not part of the payload. Strip it before parsing:

```bash
docker compose logs --no-log-prefix api | tail -1 | jq
docker compose logs --no-log-prefix worker | tail -1 | jq
```

To follow one request, filter on its id and pretty-print:

```bash
docker compose logs --no-log-prefix api | grep "<request_id>" | jq .
```

A few lines on the stream are **not** application log records and will not parse
as JSON, by design:

- The Compose service prefix itself.
- `collectstatic` and `migrate` command output.
- Celery's ASCII startup banner in `worker` / `beat` (the `[queues]`, `[config]`
  and `[tasks]` blocks). It is written to stderr before logging is configured.
  Celery's actual log *records* after that are ECS, on the `celery.*` loggers.
- One startup line from `django-environ` about `/app/.env` not being found. It is
  emitted while `core/settings.py` is being imported, i.e. before this
  configuration can be applied.

Because those are emitted at startup, `… | tail -1 | jq` is reliable for a
running service. Scanning a whole stream needs a tolerant parser. Point the
shipper at one source per service and route these separately rather than failing
the whole batch.

## Example line

Access event excerpt, pretty-printed for readability. `@timestamp` leads;
everything else is nested except `ecs.version`, which is a single dotted ECS
field name. Elasticsearch queries use dotted field paths regardless.

```json
{
  "@timestamp": "2026-09-28T10:28:58.806Z",
  "message": "API Request Completed",
  "ecs.version": "1.6.0",
  "service": {"name": "backend", "environment": "prod"},
  "log": {"level": "info", "logger": "trans"},
  "host": {"name": "api-1"},
  "process": {"pid": 41},
  "event": {
    "dataset": "backend.application",
    "kind": "event",
    "category": ["web"],
    "type": ["access"],
    "outcome": "success",
    "duration": 98000000
  },
  "http": {
    "version": "1.1",
    "request": {"id": "08a8dfd4-b6f4-41de-8dcd-82b868a2b589", "method": "GET"},
    "response": {"status_code": 200, "body": {"bytes": 7343}}
  },
  "url": {
    "path": "/api/v1/watchlist/public/",
    "original": "https://api.example.com/api/v1/watchlist/public/?limit=20",
    "query": "limit=20",
    "scheme": "https"
  },
  "network": {"protocol": "http"},
  "client": {"ip": "203.0.113.9"},
  "user_agent": {"original": "Mozilla/5.0"}
}
```

## Field reference

| Field | Notes |
| --- | --- |
| `@timestamp` | UTC timestamp with milliseconds and a `Z` suffix |
| `log.level`, `log.logger`, `log.origin.*` | Level, logger name, and source location |
| `service.name`, `service.environment` | `backend` and the configured `ENVIRONMENT` |
| `event.dataset` | `backend.application` on every record |
| `host.name`, `process.*` | Hostname, PID, process and thread information |
| `http.request.id` | Request correlation ID |
| `http.request.method`, `url.path`, `client.ip`, `user_agent.original` | Available request metadata; absent values are omitted |
| `user.id` | Authenticated user once authentication has resolved |
| `url.original`, `url.query`, `url.scheme`, `http.version` | Access event URL/protocol information, with a redacted query |
| `http.response.status_code`, `http.response.body.bytes` | Numeric status and buffered body size; streaming size is omitted |
| `event.duration` | Integer **nanoseconds**, measured with a monotonic clock |
| `event.kind`, `event.category`, `event.type` | Access events use `event`, `["web"]`, `["access"]` |
| `event.outcome` | Access events use `failure` for status ≥ 400, otherwise `success` |
| `error.type`, `error.message`, `error.stack_trace` | Derived by the package when a log record carries `exc_info` |

The API emits one access event per completed `/api/` request, excluding
`/api/v1/health/` probes. Levels are `info` for status < 400, `warning` for 4xx,
and `error` for 5xx. Requests over one second also produce a separate
`Slow Request` warning. Filter on `event.type: access` for request counts and
latency dashboards to avoid counting diagnostic records twice.

`http.request.id` reuses inbound `X-Request-Id` or generates a UUID. The same ID
is returned in the response header and `meta.request_id`. Request context is
scoped to the HTTP handler; Django error records carrying their own request
are also enriched after the handler returns. Configure the proxy to forward
the ID and include it in its access logs for cross-service correlation.

Application-specific fields such as `watchlist.id`, `movie.id`,
`ai_gateway.interaction_count`, and `task.retries` are custom fields, not
standard ECS fields. Give their IDs keyword mappings and counts numeric
mappings in your index template.

## Querying

Kibana KQL — follow a request, including its diagnostic and exception records:

```kql
service.name: "backend" and http.request.id: "08a8dfd4-b6f4-41de-8dcd-82b868a2b589"
```

Production server errors:

```kql
service.environment: "prod" and event.type: "access" and http.response.status_code >= 500
```

Requests slower than 500 ms:

```kql
event.type: "access" and event.duration > 500000000
```

ES|QL latency percentiles (replace the index pattern with your deployment's):

```sql
FROM ft-transcendence-*
| WHERE service.name == "backend" and event.type == "access"
| STATS p95_ns = PERCENTILE(event.duration, 95), count = COUNT()
    BY url.path, service.environment
| EVAL p95_ms = p95_ns / 1000000.0
| SORT p95_ms DESC
```

## Logging from application code

Use ECS field names directly. The request filter supplies HTTP context; pass
the domain identifiers that the operation knows:

```python
import logging

logger = logging.getLogger("trans")

logger.info(
    "Added media to watchlist",
    extra={
        "user.id": str(user.id),
        "movie.id": str(media.id),
        "watchlist.id": str(watchlist.id),
    },
)
```

In an exception handler, use `logger.exception("Operation failed", extra=...)`
or `exc_info=True`. The package extracts exception metadata; do not supply
duplicate `error.type`, `log.level`, or `process.pid` fields. Pass durations
directly as nanoseconds, preferably using `time.perf_counter_ns()`. There is no
custom alias mapping or automatic duration-unit conversion.

## Redaction

The access middleware masks credential query parameters (including `token`,
`key`, `code`, `password`, and `access_token`) in both logged URL fields. It
does not record bodies, cookies, or authorization headers. URL paths and
exception messages are not automatically redacted; application log calls
should avoid placing credentials in their messages or extra fields.

## Notes for the devops team

The application side needs nothing further from us: the schema, the access
events, and the request correlation ID are all already in place. What follows
is what a collector must do.

- Collect **stdout** for containers. Decode the container log envelope first,
  then parse its application message as JSON. A JSON decoder is required;
  a Grok/text parser is not.
- Use the record's own `@timestamp` rather than the collector's ingest time.
- Install an ECS-compatible index template: `client.ip` as `ip`, and
  `event.duration`, `http.response.status_code`, `http.response.body.bytes`,
  `process.pid` and `process.thread.id` as `long`. Identifier fields such as
  `http.request.id` and the custom `watchlist.id` / `movie.id` belong in the
  template as `keyword`, or they will not be aggregatable.
- Collect either stdout or the file, not both, to avoid duplicate ingestion.
  Rotating files are for local use; prefer stdout with multiple worker processes.
- Command output, startup banners, console email output, and proxy logs are
  outside Python logging configuration. They are not ECS documents, so a
  collector should not fail a batch on them — route them separately or to
  quarantine.

---

# Project Structure

```txt
backend/
├── apps/
│   ├── activity/        activity feed + event types
│   ├── ai_gateway/      AI service client
│   ├── authentication/  register, JWT, password reset, 42/Google social
│   ├── chat/            conversations, messages, presence (Channels)
│   ├── health/          /health, /live, /ready, /detailed
│   ├── media/           movies, people, genres (TMDB-backed)
│   ├── notifications/   per-user notifications
│   ├── posts/           discussion posts, comments, votes
│   ├── preferences/     user preferences
│   ├── reactions/       reactions
│   ├── social/          follow / block
│   ├── users/           profiles (AUTH_USER_MODEL = users.User)
│   └── watchlists/      watchlists
├── core/                settings, urls, asgi, celery, renderers, exceptions,
│                        logging (ECS formatter + request context)
├── docker/              Dockerfile + nginx config
├── .env.example
├── docker-compose.yml
├── pyproject.toml
└── manage.py
```

Docs: `/api/v1/schema/`, `/api/v1/docs/` (Swagger) and `/api/v1/redoc/`.

---
