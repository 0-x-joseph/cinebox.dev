---
type: reference
title: "API Reference: Auth, Users, and Media"
description: Endpoint-level reference for authentication/accounts, users/profiles/avatars, media catalog, health, and docs, including request/response fields, auth/CSRF, pagination, and errors.
tags: [api, auth, users, media, health, reference]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-eb54090d4ded06947afb51c5
    resource: repo://backend/apps/authentication/serializers/jwt.py
  - id: openwiki-source-cbf54818362a5c522c88d3ad
    resource: repo://backend/apps/authentication/serializers/mfa.py
  - id: openwiki-source-c88364de22de1dc700336fb1
    resource: repo://backend/apps/authentication/urls.py
  - id: openwiki-source-fad22b00ccb221071d6dd605
    resource: repo://backend/apps/authentication/views/cookies.py
  - id: openwiki-source-60389b8b3d2cf6ec3c2c0244
    resource: repo://backend/apps/authentication/views/mfa.py
  - id: openwiki-source-dbac8cc7840aa928cd30ea25
    resource: repo://backend/apps/health/serializers.py
  - id: openwiki-source-e71e0dfbf13125a8969c024b
    resource: repo://backend/apps/health/services.py
  - id: openwiki-source-7eefeafc7a12aa7aa947da4a
    resource: repo://backend/apps/health/urls.py
  - id: openwiki-source-e40a75bb94424c151919592f
    resource: repo://backend/apps/health/views.py
  - id: openwiki-source-926b7abd1d06a367cc432843
    resource: repo://backend/apps/media/exceptions.py
  - id: openwiki-source-6d6f4316f52f309fcf9bd18c
    resource: repo://backend/apps/media/mappers.py
  - id: openwiki-source-b26449c6c408b69192c70881
    resource: repo://backend/apps/media/serializers.py
  - id: openwiki-source-3dbfbd458b98745161cde957
    resource: repo://backend/apps/media/services.py
  - id: openwiki-source-561d155924b8e0be18134dad
    resource: repo://backend/apps/media/urls.py
  - id: openwiki-source-032d15f3e4c6c2d2a4a42a09
    resource: repo://backend/apps/media/views.py
  - id: openwiki-source-abcb16541cb8f8456de51c4f
    resource: repo://backend/apps/users/serializers.py
  - id: openwiki-source-f66e034e0207879c14f97dff
    resource: repo://backend/apps/users/urls.py
  - id: openwiki-source-9f2398e97b75dfa70a9ca0e6
    resource: repo://backend/apps/users/views.py
  - id: openwiki-source-11aa4ab3f8b71d8717a929a5
    resource: repo://backend/core/renderers.py
  - id: openwiki-source-a0923d381ba47c6090448508
    resource: repo://backend/core/urls.py
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# API Reference: Auth, Users, and Media

Base: `/api/v1/`. Responses use the standard envelope unless noted. Auth is a user access JWT in the `access-token`
HttpOnly cookie or a bearer header. Cookie-authenticated unsafe calls need `X-CSRFToken`. See
[Backend Request Lifecycle](../backend/request-lifecycle.md) for the envelope.

## Authentication and accounts

Mounted at `/auth/`. See [Users and Authentication App Internals](../backend/users-and-auth.md) for flow details.

| Method | Path | Auth | Request | Success |
|---|---|---|---|---|
| POST | `register/` | Public + CSRF | `username`, `email`, `password1`, `password2` | 201; email sent; no auth cookies |
| POST | `register/verify-email/` | Public | `{key}` | 200 detail |
| POST | `register/resend-email/` | Public | `{email}` | 200 detail |
| GET | `account-confirm-email/<key>/` | Public | path key | 302 to frontend confirm URL |
| GET | `account-confirm-email/` | Public | — | 200 verification-sent notice |
| POST | `token/` | Public + CSRF | `{username,password}` | 200 `{user}` + JWT cookies, or MFA challenge |
| POST | `session/` | Django session + CSRF | — | 200 `{user}` + JWT cookies |
| POST | `token/refresh/` | Refresh cookie + CSRF | — | 200; token fields stripped |
| POST | `logout/` | Authenticated | — | 200; clears/blacklists refresh |
| POST | `password/change/` | Authenticated | `old_password`, `new_password1`, `new_password2` | 200 |
| POST | `password/reset/` | Public | `{email}` | 200 neutral detail |
| POST | `password/reset/confirm/` | Public | `uid`, `token`, `new_password1`, `new_password2` | 200 |
| GET | `password/reset/confirm/<uidb64>/<token>/` | Public | path | 302 frontend reset URL |
| GET | `account/password/reset/` | Public | — | 200 reset notice |
| GET | `account/password/reset/key/<uidb36>-<key>/` | Public | path | 200 reset notice |
| GET, POST | `mfa/totp/activate/` | Authenticated | GET none; POST `activation_token`, `code` | GET setup; POST recovery codes |
| POST | `mfa/totp/deactivate/` | Authenticated | `{code}` | 200 |
| GET | `mfa/status/` | Authenticated | — | 200 `{mfa_enabled}` |
| POST | `mfa/verify/` | Ephemeral token | `{ephemeral_token, code}` | 200 `{user}` + cookies |
| POST | `mfa/recovery-codes/` | Authenticated | — | 200 unused codes |
| POST | `mfa/recovery-codes/regenerate/` | Authenticated | — | 200 new codes |
| POST | `passkeys/register/begin/` | Authenticated | — | creation options |
| POST | `passkeys/register/complete/` | Authenticated | `{credential,name}` | 201/200 |
| POST | `passkeys/login/begin/` | Public | `{username}` | request options + `session_id` |
| POST | `passkeys/login/complete/` | Public | `{credential,session_id}` | 200 `{user}` + cookies |
| GET | `passkeys/` | Authenticated | — | list |
| GET, PATCH, DELETE | `passkeys/<pk>/` | Authenticated | PATCH name | 200/204 |
| GET | `social/42/login/` | Public | — | 302 provider |
| GET | `social/42/login/callback/` | Public | `code,state` | 302 frontend/session |
| GET | `social/google/login/` | Public | — | 302 provider |
| GET | `social/google/login/callback/` | Public | `code,state` | 302 frontend/session |
| GET | `social/signup/` | Public | — | 400 signup notice |
| GET | `social/account/email-verification-sent/` | Public | — | 200 notice |

Login response shape:

```json
{"user": {"pk": "uuid", "username": "cinefan", "email": "..."} }
```

or

```json
{"mfa_required": true, "ephemeral_token": "..."}
```

No `access`/`refresh` keys are returned. The MFA challenge expires after `MFA_EPHEMERAL_TOKEN_TIMEOUT` (300 s).
`mfa/totp/activate/` GET returns `secret`, `totp_url`, `qr_code_data_uri`, `activation_token`; POST returns
`{recovery_codes: [...]}`.

Errors: 400 validation, 401 invalid credentials/session, 403 CSRF/permission, 404 invalid reset/verification key, 429
throttle/rate limit, 503 provider/email unavailable. Social login returns a 503 with missing settings when provider
credentials are absent.

## Users and profiles

Mounted at `/users/`.

| Method | Path | Auth | Request | Response `data` |
|---|---|---|---|---|
| GET | `me/` | Authenticated | — | `UserMe` |
| PATCH | `me/` | Authenticated | `username`, `display_name`, `first_name`, `last_name`, `bio`, `is_private`, `language`, `timezone` | `{message}` |
| POST | `me/avatar/` | Authenticated | multipart `file` | `UserMe` |
| DELETE | `me/avatar/` | Authenticated | — | `UserMe` |
| GET | `<username>/` | Public; private requires auth | — | `UserPublic` |

`UserMe` fields: id, username, display_name, first_name, last_name, email, avatar, bio, is_private, is_verified,
language, timezone, `has_password` (read-only, from `has_usable_password`), followers_count, following_count, last_active,
created_at, updated_at.
`UserPublic`: id, username, display_name, avatar, bio, followers_count, following_count, timezone, created_at.

Avatar: JPEG/PNG/WebP, ≤5 MB, ≤4096×4096, re-encoded; response avatar URL resolves through the public avatars storage
alias. PATCH ignores read-only fields (email/avatar/counters) and accepts an empty first/last name to clear it. Errors: 400
field validation, 401, 403 CSRF, 404 unknown username.

## Media catalog

Mounted at `/media/`; all routes are public. See [Media Catalog Backend](../backend/media.md) for caching/TMDB behavior.

| Method | Path | Query | Response |
|---|---|---|---|
| GET | `movies/<tmdb_id>/` | `view=true` optional | Media detail + extras |
| GET | `tv/<tmdb_id>/` | `view=true` optional | Media detail + extras |
| GET | `search/<query>/` | `page` optional | page of mixed results |
| GET | `search/movies/<query>/` | `page` optional | page of movie results |
| GET | `search/tv/<query>/` | `page` optional | page of TV results |
| GET | `discover/movies/` | TMDB discover params (`page`, `with_genres`, …) | page |
| GET | `discover/tv/` | same | page |
| GET | `trending/` | `media_type=all|movie|tv`, `time_window=day|week` | results list |
| GET | `genres/` | — | `{movies:[],tv:[]}` |

Media detail `data`:

```json
{
  "id": "550_movie",
  "tmdb_id": 550,
  "media_type": "movie",
  "title": "Fight Club",
  "overview": "…",
  "poster_path": "https://image.tmdb.org/t/p/original/…",
  "backdrop_path": "…",
  "release_date": "1999-10-15",
  "genres": ["Drama"],
  "vote_average": 8.4,
  "adult": false,
  "created_at": "…",
  "updated_at": "…",
  "extras_available": true,
  "tagline": "…",
  "runtime": 139,
  "directors": ["David Fincher"],
  "creators": [],
  "cast": [{"id": 819, "name": "Edward Norton", "character": "…", "profile_path": "…"}],
  "trailers": [{"name": "…", "key": "…", "official": true}],
  "watch_providers": {"MA": {"flatrate": [], "rent": [], "buy": [], "free": [], "ads": []}},
  "recommendations": [{"tmdb_id": 0, "media_type": "movie", "title": "…", "poster_path": "…"}],
  "languages": ["English"],
  "studios": ["…"]
}
```

`view=true` records a view activity only for the exact string `true`.

Search/discover page shape:

```json
{"next": 2, "previous": null, "count": 500, "results": [{"tmdb_id": 550, "media_type": "movie", "title": "…", "poster_path": "…"}]}
```

`next`/`previous` are TMDB page numbers; `count` is total pages. The renderer unwraps this to `data=results` and
`meta.pagination`. Trending returns `{results:[...]}` without pagination. Genres returns `{movies,tv}`.

Errors: 404 unknown media; 400 invalid TMDB payload; 503 TMDB/API/connection failure in list/search or detail connection.
Detail enrichment failure returns 200 with `extras_available:false` if the Media row exists.

## Health, docs, and ops

| Method | Path | Auth | Response |
|---|---|---|---|
| GET | `/health/` | Public | `{status:"healthy",message:"API is running"}` |
| GET | `/health/live/` | Public | `{status:"live"}` |
| GET | `/health/ready/` | Public | `{status:"ready"|"not_ready", checks:{database,redis_cache,redis_celery,redis_channels,ai_service}, details:{...}}`; 503 when a required dependency is not ready |
| GET | `/health/detailed/` | Public | `{status:"healthy"|"degraded"|"unhealthy", checks:{<name>:{status,detail?}}}`; 503 when unhealthy |
| GET | `/schema/` | Public | OpenAPI schema |
| GET | `/docs/` | Public | Swagger UI |
| GET | `/redoc/` | Public | Redoc |
| GET | `/metrics` | Internal | Prometheus exposition |
| — | `/admin/` | Staff session | Django admin/dj-control-room |

All four health endpoints are public (`authentication_classes([])`, `AllowAny`) and `never_cache`. Readiness/detailed
probes check the database, `redis_cache`, `redis_celery`, `redis_channels`, and the AI service's `/ai/health` with short
timeouts. A `200` AI response with `degraded` keeps readiness true; an unavailable required dependency returns 503 with
the same envelope and generic details. See [Backend Core Runtime](../backend/core-runtime.md).

## Envelope/pagination reminder

Success:

```json
{"success":true,"status_code":200,"message":"OK","data":{...},"errors":null,"meta":{"api_version":"v1","request_id":"…","timestamp":"…"}}
```

Failure: `success=false`, `data=null`, `errors` contains the DRF error object. Paginated payloads move `results` to
`data` and add `meta.pagination`. `X-Message` is an optional header, not the envelope `message`.

## Related pages

- [API Reference: Social, Posts, Reactions, Preferences, and Watchlists](api-social-posts-watchlists.md)
- [API Reference: Chat, AI Gateway, and GDPR](api-chat-ai-gdpr.md)
- [Users and Authentication App Internals](../backend/users-and-auth.md)
- [Media Catalog Backend](../backend/media.md)
- [Backend Request Lifecycle](../backend/request-lifecycle.md)
