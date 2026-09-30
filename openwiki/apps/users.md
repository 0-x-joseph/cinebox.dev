---
type: app-service
title: users - Accounts, Authentication and Profiles
description: The custom User model, registration and JWT endpoints, the password-reset token flow, profile read and update, public profile visibility, and the avatar/file-storage contract.
tags: [users, authentication, profiles, jwt, avatar, accounts]
---

# `users` — Accounts, Authentication and Profiles

The identity app and the source of `AUTH_USER_MODEL`. It owns registration, the SimpleJWT token endpoints, logout,
password reset, and both profile surfaces. Files: `backend/users/models.py`,
`backend/users/serializers.py`, `backend/users/urls.py`,
`backend/users/views/auth.py`,
`backend/users/views/profile.py`,
`backend/users/tests.py`.

`users/views/` deliberately has **no `__init__.py`** — it is an implicit namespace package, which works on Python 3.3+
and is the only structural oddity in the app layout.

This route module is mounted at the version root (`api/<version>/`), not under a `/users/` prefix, so `/api/v1/auth/...`
and `/api/v1/users/...` both come from `users.urls`:

```python
path(f"api/{api_version}/", include("users.urls"))
```

## Endpoints

| Method | Path | View | Auth | Purpose |
|---|---|---|---|---|
| POST | `/api/v1/auth/register/` | `register` | `AllowAny` | Create an account. |
| POST | `/api/v1/auth/token/` | `TokenObtainPairView` | `AllowAny` | Obtain access + refresh. |
| POST | `/api/v1/auth/token/refresh/` | `TokenRefreshView` | `AllowAny` | Exchange a refresh token for a new access token. |
| POST | `/api/v1/auth/token/verify/` | `TokenVerifyView` | `AllowAny` | Validate a token. |
| POST | `/api/v1/auth/logout/` | `logout` | `IsAuthenticated` | Blacklist a refresh token. |
| POST | `/api/v1/auth/forgot-password/` | `forgot_password` | `AllowAny` | Issue a reset token. |
| POST | `/api/v1/auth/reset-password/` | `reset_password` | `AllowAny` | Set a new password with a reset token. |
| GET/PATCH | `/api/v1/users/me/` | `me` | `IsAuthenticated` | Read/partially update own profile. |
| GET | `/api/v1/users/<username>/` | `get_user` | `IsAuthenticated` | Read another user's public profile. |

Only the two hand-written function views carry `@extend_schema`; the three `SimpleJWT` class-based views are registered
bare, so their request/response shapes are not described in the generated OpenAPI schema.

## Key symbols

### `UserRegisterSerializer`

`ModelSerializer` over `["username", "email", "password"]` with `password` write-only. Its `create` is the fix for a
historical bug (`69d71cb`): without the explicit `user.save()`, registration returned `201` while creating nothing.

```python
def create(self, validated_data):
    user = User(**validated_data)
    user.set_password(validated_data["password"])
    user.save()
    return user
```

`register` returns `{"messsage": "User created successfully"}` — note the misspelled key, which is part of the response
contract as long as the test suite does not assert on it. The user object is never returned; the response body carries no
account data.

### `UserMeSerializer` and `UserPublicSerializer`

`UserMeSerializer` is the self view: 16 fields, with `id`, `first_name`, `last_name`, `is_verified`, `followers_count`,
`following_count`, `last_active`, `created_at`, and `updated_at` marked `read_only_fields`.

Two fields are **not** read-only despite the view docstring claiming otherwise: `email` and `avatar`. The
`me` docstring says "Read-only fields such as id, email, is_verified and the counters are ignored", but `email` is neither
in `read_only_fields` nor `read_only=True`, so `PATCH /users/me/` changes the account email. `avatar` is likewise
writable.

`UserPublicSerializer` (`username`, `display_name`, `avatar`, `bio`, `followers_count`, `following_count`, `timezone`)
deliberately omits `email` and the private flags; `UserRetrievalAPITests.test_get_public_user` asserts `email` is absent.

### `create_reset_token` / `reset_password`

A reset token is a `SimpleJWT` `AccessToken` re-minted with a 10-minute lifetime and `type="password_reset"`. It is
returned in the HTTP response body (with a source comment stating it must be emailed instead), is not single-use, and is
not invalidated when the password changes. Full analysis and the gaps are in
[Identity and Authorization](../architecture/identity-and-authorization.md#plane-2-the-password-reset-token) and
[Authentication Lifecycle](../workflows/authentication-lifecycle.md).

## Profile flows

### `me` (GET/PATCH)

`GET` serializes `request.user` directly. `PATCH` uses `partial=True` and on success returns
`{"message": "User updated successfully"}` — not the updated object — so a client must re-`GET` to see the new profile.
Because `UserMeSerializer` has no `password` field, the endpoint cannot change credentials.

### `get_user` (GET `/users/<username>/`)

Returns `UserPublicSerializer` data, `204` with `{"message": "user is private"}` when the target's `is_private` is set,
and `404` for an unknown username. The whole body is wrapped in a bare `try/except`, so a lookup miss and any internal
error collapse into the same 404 message.

This is the **only** place `is_private` is consulted in the entire codebase. Followers/followings lists, review listings,
and review detail all ignore it; see
[Identity and Authorization](../architecture/identity-and-authorization.md#not-enforced).

## Avatar and file storage

`User.avatar` is an `ImageField(upload_to="avatars/")` and is writable through `PATCH /api/v1/users/me/`, but the storage
contract is incomplete:

- **No storage configuration.** `core/settings.py` defines no `MEDIA_ROOT` and no `MEDIA_URL` anywhere in the project.
  Django's `FileSystemStorage` therefore resolves the upload location against the process working directory (so an upload
  started from `backend/` lands in `backend/avatars/`) with an empty base URL — there is no configured, stable location and
  no configured URL prefix for stored files.
- **No serving route.** `core/urls.py` never calls `static(settings.MEDIA_URL, ...)`, so an uploaded avatar is not
  reachable through this service. Whatever URL a client builds from `avatar` will 404 against the API.
- **Uploads are not namespaced per user.** `upload_to="avatars/"` puts every avatar in one directory with Django's
  collision-avoiding suffixes.
- **`backend/media/` is the media *app*, not the upload directory.** Despite the name it holds the TMDB catalog code; it
  is unrelated to file uploads.
- **Returned URLs are relative.** `ReviewSerializer.get_user` builds `obj.user.avatar.url` and returns it raw, and no
  serializer in the project is instantiated with `context={"request": ...}` (`ModelSerializer(instance)` calls only), so
  DRF cannot absolutise the URL. Clients receive `/avatars/foo.jpg`-style paths, not full URLs.
- **Upload semantics are DRF defaults.** `PATCH /users/me/` accepts `avatar` as a multipart upload field; the image is
  validated by `ImageField` only, and no size, dimension, or content-type policy exists. Clearing an avatar means sending
  `""` or `null`, which the serializer accepts because the model field is nullable.
- **`pillow==12.2.0` is a startup requirement for this one field.** `User.avatar` is the only `ImageField` or `FileField` in
  the   project, and `pillow` appears in `pyproject.toml` solely to satisfy it. Django's `fields.E210` check fails without
  Pillow, so removing the dependency breaks `manage.py` startup entirely rather than degrading avatar handling. See
  [Configuration and Runtime](../architecture/configuration-and-runtime.md#dependency-manifest).

## Activity logging

`users` is a producer for the [activity log](../apps/activity.md), not a consumer:

| View | Event | `properties` |
|---|---|---|
| `logout` | `EventType.LOGOUT` | `{}` |
| `forgot_password` (success path only) | `EventType.FORGOT_PASSWD` | `{}` |
| `reset_password` (success path only) | `EventType.RESET_PASSWD` | `{}` |

`register`, the three SimpleJWT token views, `me`, and `get_user` log nothing — so there is no `LOGIN` activity record
even though `EventType.LOGIN` exists, and no `PAGE_VIEW` record for profile reads.

## Focused tests

`backend/users/tests.py` — 411 lines, six classes sharing an `APIAuthMixin` that mints
real access/refresh tokens with `AccessToken.for_user`/`RefreshToken.for_user` (no mocking of auth).

| Class | Behaviours pinned |
|---|---|
| `RegisterAPITests` | Registration creates a usable account and hashes the password; duplicate username → 400; missing fields → 400; the password never appears in the response. |
| `TokenAPITests` | Obtain/refresh/verify success; wrong password → 401; invalid refresh → 401; a blacklisted refresh token cannot be used. |
| `LogoutAPITests` | Logout succeeds, the blacklisted refresh token is then rejected by the refresh endpoint, missing/invalid refresh → 400, unauthenticated → 401. |
| `PasswordResetAPITests` | Token issued for a known email, absent for an unknown email, missing email → 400; reset then login with the new password; mismatched confirmation → 400; invalid token → 400; an ordinary access token is rejected by the `type` check. |
| `MeAPITests` | Full field set present on GET; unauthenticated → 401; PATCH updates `display_name`/`bio`/`language`/`timezone`; `followers_count`/`is_verified` are ignored; over-long `display_name` → 400. |
| `UserRetrievalAPITests` | Public profile fields and the absence of `email`; unknown username → 404; private account → 204; unauthenticated → 401. |

## Validation

```bash
cd backend
poetry run python manage.py test users
poetry run python manage.py test users.tests.MeAPITests              # profile surface only
poetry run python manage.py test users.tests.PasswordResetAPITests   # reset token lifecycle
```

Assertions run against unrendered `response.data`; the envelope is added at render time and is covered only by
`core.tests` — see [Testing Reference](../reference/testing.md).

## Scope boundaries

- No email sending, no verification emails, no password-strength enforcement, no rate limiting, no account deletion,
  and no avatar upload endpoint behaviour beyond the generic `PATCH` handling.
- No `User` registration in Django admin (`users/admin.py` is empty), so accounts are not manageable from `/admin/`.
- `is_verified` exists but nothing sets it.

## Related pages

- [Authentication Lifecycle](../workflows/authentication-lifecycle.md) — the request-level flows these endpoints drive.
- [Identity and Authorization](../architecture/identity-and-authorization.md) — the token planes and permission matrix.
- [social](../apps/social.md) — the counters shown on public profiles.
- [API Response Conventions](../architecture/api-conventions.md) — the response shape every endpoint returns.
