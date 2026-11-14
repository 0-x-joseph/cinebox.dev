---
type: reference
title: Users and Authentication App Internals
description: User/profile/avatar internals, allauth/dj-rest-auth integration, JWT cookie and session views, MFA/passkey views, OAuth adapters/providers, email links, and auth settings.
tags: [backend, users, authentication, oauth, mfa, passkeys, jwt, avatars]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-9d9de8ac9bc72e8633c649b1
    resource: repo://backend/apps/authentication/adapters/account.py
  - id: openwiki-source-7910dc448561f033e22837ce
    resource: repo://backend/apps/authentication/providers.py
  - id: openwiki-source-6e1902eb04f2643b43a211c9
    resource: repo://backend/apps/authentication/serializers/email.py
  - id: openwiki-source-eb54090d4ded06947afb51c5
    resource: repo://backend/apps/authentication/serializers/jwt.py
  - id: openwiki-source-cbf54818362a5c522c88d3ad
    resource: repo://backend/apps/authentication/serializers/mfa.py
  - id: openwiki-source-138e6c5f0b54c97f2d8c83f3
    resource: repo://backend/apps/authentication/services/email_links.py
  - id: openwiki-source-fad22b00ccb221071d6dd605
    resource: repo://backend/apps/authentication/views/cookies.py
  - id: openwiki-source-e21c7ef18363f4382a80b2d9
    resource: repo://backend/apps/authentication/views/email.py
  - id: openwiki-source-60389b8b3d2cf6ec3c2c0244
    resource: repo://backend/apps/authentication/views/mfa.py
  - id: openwiki-source-ae678ce1eb506720e40e5180
    resource: repo://backend/apps/authentication/views/refresh.py
  - id: openwiki-source-04f03741b4ab1344edd40b34
    resource: repo://backend/apps/authentication/views/session.py
  - id: openwiki-source-a4d782ef05e663547cfdd770
    resource: repo://backend/apps/authentication/views/social.py
  - id: openwiki-source-d7c72bf8f7866d1d679fc1aa
    resource: repo://backend/apps/posts/services.py
  - id: openwiki-source-b806128bb2abc96e7a5e4eb5
    resource: repo://backend/apps/users/avatar.py
  - id: openwiki-source-3d3471dbd35b94b2bcc4316d
    resource: repo://backend/apps/users/models.py
  - id: openwiki-source-abcb16541cb8f8456de51c4f
    resource: repo://backend/apps/users/serializers.py
  - id: openwiki-source-5bab3468019e57e34e219c61
    resource: repo://backend/apps/users/services.py
  - id: openwiki-source-9f2398e97b75dfa70a9ca0e6
    resource: repo://backend/apps/users/views.py
  - id: openwiki-source-b019f62e56b4089ecd85b571
    resource: repo://backend/apps/watchlists/services.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-677eddc72ca9ed930ef2c0d6
    resource: repo://front-end/docs/authentication.md
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Users and Authentication App Internals

`apps.users` owns the UUID user/profile/avatar model. `apps.authentication` wraps dj-rest-auth, django-allauth,
SimpleJWT, MFA, passkeys, and Google/42 OAuth. The user-facing flow is in
[Authentication and Account Lifecycle](../workflows/authentication.md); this page covers the app internals and extension
points.

## User model

`User(AbstractUser)`:

| Field | Type / default |
|---|---|
| `id` | UUID primary key, generated |
| `avatar` | URL(500), nullable; legacy/provider URL |
| `avatar_key` | Char(255), default empty; uploaded storage key |
| `bio` | Text |
| `date_of_birth` | Date, nullable |
| `display_name` | Char(50), default empty |
| `is_private` | Boolean, default false |
| `language` | Char(10), default `en` |
| `timezone` | Char(50), default `UTC` |
| `followers_count`, `following_count` | Integer counters |
| `last_active` | auto_now |
| `created_at`, `updated_at` | auto |

Inherited: unique username, email, password, staff/superuser flags, date_joined, last_login. `is_email_verified` is a
property backed by allauth `EmailAddress`.

## Profile serializers

| Serializer | Fields |
|---|---|
| `UserPublicSerializer` | id, username, display_name, avatar, bio, followers_count, following_count, timezone, created_at |
| `UserMeSerializer` | id, username, display_name, first_name, last_name, email, avatar, bio, is_private, is_verified, language, timezone, `has_password` (from `has_usable_password`), followers_count, following_count, last_active, created_at, updated_at |
| `UserUpdateSerializer` | username, display_name, first_name, last_name, bio, is_private, language, timezone (only writable profile fields) |
| `AvatarUploadSerializer` | `file` multipart |
| `UserUpdateResponseSerializer` | `message` |

`AvatarField.to_representation`: if `avatar_key` exists, `get_avatars_storage().url(key)`; else the legacy `User.avatar`
URL or null. `is_verified` maps `is_email_verified`.

Email and avatar are **not** writable through `PATCH /users/me/`; avatar has its own endpoint. First and last names are
now editable through the profile PATCH, with a 150-character limit each and an empty string allowed to clear them.
`has_password` is read-only and exposes whether the account has a usable password, so the frontend can hide the
change-password form for OAuth/passkey-only accounts. `date_of_birth` is a model field but is not exposed by these
serializers.

## User service

`UserService`:

- `get_profile(username, viewer)`:
  - Missing user → 404.
  - `is_private` and unauthenticated viewer → `NotAuthenticated` (401).
  - `is_private` and any authenticated viewer → return the public profile.
  - Public profiles → return.
  - Caches the public serializer for 300 s under `users:public:<CACHE_VERSION>:v3:<username>`.
- `update_profile(user, validated_data)`:
  - `transaction.atomic`, `select_for_update` current row.
  - Applies supplied fields, saves with `updated_at`.
  - Invalidates the public profile cache and follower/following list caches (old and new username on rename).
  - Maps a unique-username IntegrityError to a field validation error.
- `enforce_profile_content_access(owner, viewer)`:
  - Owner always passes.
  - Private owner → deny every non-owner (`PermissionDenied`).
  - Either-direction block → deny.
  - Used by profile-scoped watchlists and movie posts.

The profile cache is keyed by username, not viewer, so a private profile payload cached after an authenticated request can
be served from cache to another authenticated viewer (both are allowed under the header rule). Guests never reach the
cache because the privacy check raises first.

## Avatar service

`apps/users/avatar.py`:

- **Input limits:** max 5 MB, max 4096×4096 pixels.
- **Formats:** JPEG/PNG/WebP only; `_encode_image` opens with Pillow, rejects decompression bombs/unreadable data, checks
  `webp` support, converts transparency to white for JPEG, writes a clean image, and re-encodes at quality 85.
- **Storage:** `avatars/<first-16-hex-of-user-uuid>/<uuid>.<ext>` through `get_avatars_storage()` (public `avatars` alias).
- **Upload:** saves the object first, then in a transaction locks the user row, updates `avatar_key`, invalidates profile
  caches, and deletes the previous object on commit. If the DB step fails, deletes the new object.
- **Delete:** clears `avatar_key` under a row lock; `AvatarField` then falls back to legacy `User.avatar` (e.g. OAuth
  picture). The old object is deleted on commit.
- `_delete_object` logs cleanup failures instead of raising.

There is no Django media-serving route; `AvatarField` returns the S3/public asset URL. Nginx proxies `/avatars/` to the
SeaweedFS public prefix.

## Users views

| Method | Path | Auth | Behavior |
|---|---|---|---|
| GET | `/api/v1/users/me/` | Authenticated | Full profile |
| PATCH | `/api/v1/users/me/` | Authenticated | Only `UserUpdateSerializer` fields; returns `{message}` |
| POST | `/api/v1/users/me/avatar/` | Authenticated | Multipart `file`; returns updated profile |
| DELETE | `/api/v1/users/me/avatar/` | Authenticated | Clears uploaded avatar; returns profile |
| GET | `/api/v1/users/<username>/` | Public (private requires auth) | Public profile; `@never_cache` at HTTP layer |

## Authentication URLs

Mounted at `/api/v1/auth/`. Class names are the actual views.

| Method | Path | View |
|---|---|---|
| POST | `/register/` | `CookieRegisterView` |
| POST | `/register/verify-email/` | `VerifyEmailView` |
| POST | `/register/resend-email/` | `ResendEmailVerificationView` |
| GET | `/account-confirm-email/<key>/` | `email_confirm_redirect` |
| GET | `/account-confirm-email/` | `email_verification_sent` |
| POST | `/token/` | `CookieMFALoginView` |
| POST | `/session/` | `SessionLoginView` |
| POST | `/token/refresh/` | `CookiesOnlyTokenRefreshView` |
| POST | `/logout/` | `LogoutView` |
| POST | `/password/change/` | `PasswordChangeView` |
| POST | `/password/reset/` | `PasswordResetView` |
| POST | `/password/reset/confirm/` | `PasswordResetConfirmView` |
| GET | `/password/reset/confirm/<uidb64>/<token>/` | `password_reset_confirm_redirect` |
| GET | `/account/password/reset/` | `password_reset_requested` |
| GET | `/account/password/reset/key/<uidb36>-<key>/` | `password_reset_from_key` |
| GET, POST | `/mfa/totp/activate/` | `UUIDSafeTOTPActivateView` |
| POST | `/mfa/totp/deactivate/` | `TOTPDeactivateView` |
| GET | `/mfa/status/` | `MFAStatusView` |
| POST | `/mfa/verify/` | `CookieMFAVerifyView` |
| POST | `/mfa/recovery-codes/` | `RecoveryCodesView` |
| POST | `/mfa/recovery-codes/regenerate/` | `RecoveryCodesRegenerateView` |
| POST | `/passkeys/register/begin/` | `PasskeyRegisterBeginView` |
| POST | `/passkeys/register/complete/` | `PasskeyRegisterCompleteView` |
| POST | `/passkeys/login/begin/` | `CookiePasskeyLoginBeginView` |
| POST | `/passkeys/login/complete/` | `CookiePasskeyLoginCompleteView` |
| GET | `/passkeys/` | `PasskeyListView` |
| GET, PATCH, DELETE | `/passkeys/<pk>/` | `PasskeyDetailView` |
| GET | `/social/42/login/` | `forty_two_login` |
| GET | `/social/42/login/callback/` | `forty_two_callback` |
| GET | `/social/google/login/` | `google_login` |
| GET | `/social/google/login/callback/` | `google_callback` |
| GET | `/social/signup/` | `social_signup_notice` |
| GET | `/social/account/email-verification-sent/` | `email_verification_sent` |

The dj-rest-auth `mfa/` and `passkeys/` includes mount additional subroutes; the table lists the effective exposed
endpoints. `/auth/user/` is deliberately not mounted.

## JWT cookie views

`CookieIssuingCSRFMixin` sets `authentication_classes = ()` and calls
`JWTCookieAuthentication().enforce_csrf(request)` in `initial()`. It is used by login, MFA verify, register, and passkey
login views, so those cookie-facing endpoints require CSRF where applicable.

`CookiesOnlyJWTSerializer.to_representation` returns only `{"user": ...}`; access/refresh tokens are never in the JSON
body. `CookiesOnlyTokenRefreshView`:

- Uses `PasswordBoundCookieTokenRefreshSerializer`, which reads the refresh cookie, validates the user, then refreshes.
- Strips `access`, `refresh`, `access_expiration`, `refresh_expiration` from the body on 200.
- Rotation/blacklist-after-rotation are both false; the access cookie is replaced, refresh is reused.

`SessionLoginView` uses `SessionAuthentication` + `IsAuthenticated` + `throttle_scope="dj_rest_auth"`, mints the JWT pair,
and sets cookies. OAuth callbacks establish the Django session; this endpoint spends it.

`REST_AUTH` also sets `OLD_PASSWORD_FIELD_ENABLED=True`, `LOGOUT_ON_PASSWORD_CHANGE=True`,
`JWT_AUTH_COOKIE_USE_CSRF=True`, `JWT_AUTH_HTTPONLY=True`, and secure/HttpOnly/SameSite cookies.

## MFA views

- `CookieMFALoginView` subclasses `MFALoginView`; successful password login returns user+cookies or an MFA challenge
  (`ephemeral_token`, `mfa_required`).
- `CookieMFAVerifyView` subclasses `MFAVerifyView`; `{ephemeral_token, code}` completes login and sets cookies.
- `UUIDSafeTOTPActivateView` replaces the library activation view because the library cannot round-trip the UUID user id.
  `GET` returns `secret`, `totp_url`, `qr_code_data_uri`, `activation_token`; `POST` uses
  `UUIDSafeTOTPActivateConfirmSerializer`.
- `UUIDSafeTOTPActivateConfirmSerializer` verifies the signed activation token, its `uid` matches the request user, and the
  6-digit code; failures log MFA audit events.
- Settings: 6 digits, 30-second period, 10 recovery codes, 300-second ephemeral token, issuer `Cinebox`.
- Social-session exchange does **not** issue a TOTP challenge; TOTP only protects password login. Passkeys are separate.

## Passkeys

The passkey views subclass `dj_rest_auth.passkeys` begin/complete views and inherit the cookie/CSRF mixin. Login begin
returns request options + `session_id`; complete submits the WebAuthn assertion + session id. Registration begin/complete
and list/detail/rename/delete are mounted under `/auth/passkeys/`.

`PASSKEY_RP_ID` must equal or be a registrable suffix of the origin running WebAuthn; `PASSKEY_RP_ORIGINS` must include the
origin. Defaults are `cinebox.dev`/`https://cinebox.dev`; local development needs `localhost`. Changing the RP ID
invalidates enrolled credentials.

## OAuth providers and adapters

`ProxyRedirectUriMixin.get_callback_url` uses `SOCIALACCOUNT_REDIRECT_URIS[provider]` (from
`GOOGLE_REDIRECT_URI`/`FORTY_TWO_REDIRECT_URI`) when configured, so callbacks go through the Next proxy. Otherwise it
falls back to allauth.

`FortyTwoOAuth2Adapter`:

- Authorize/token URLs at `https://api.intra.42.fr`.
- `POST` token exchange; profile `GET /v2/me`.
- `complete_login` adds `Authorization: Bearer`, 10-second timeout, handles list responses and requires `id`; missing →
  `ProviderProfileError`.

`FortyTwoProvider` extracts uid/email/name, builds verified `EmailAddress`, and allowlists extra data (`id`, `email`,
`email_verified`, `login`, `image_url`, `locale`). `GoogleProvider` extends allauth’s Google provider with the same redirect
mixin.

`apps.authentication.views.social`:

- `_provider_login`: missing client id/secret → 503 with missing settings.
- `_provider_callback`: request errors → 502; provider profile errors → 400; HTML responses → 400 “cancelled/refused”; 3xx
  redirects pass through.
- `social_signup_notice`: 400 when a provider returns no usable email.

Adapters:

- `TranscendenceAccountAdapter` lowercases email, redirects social paths to `SOCIAL_LOGIN_REDIRECT_URL`.
- `TranscendenceSocialAccountAdapter` treats `TRUSTED_EMAIL_PROVIDERS` (default `forty_two`) as verified, generates a
  unique username from provider data, sets display name, and copies an allowlisted provider picture into `User.avatar`
  when empty (http/https only, truncated to 500).

## Email links

- `email_confirm_redirect` builds `EMAIL_CONFIRM_REDIRECT_BASE_URL/<key>`.
- `password_reset_confirm_redirect` builds `PASSWORD_RESET_CONFIRM_REDIRECT_BASE_URL/<uidb64>/<token>`.
- `FrontendPasswordResetSerializer` uses `frontend_password_reset_url`, which calls allauth’s `get_frontend_url` for
  `password_reset_confirm` and falls back to dj-rest-auth’s default generator.
- `HEADLESS_FRONTEND_URLS` maps allauth email names to SPA URLs; `allauth.headless` is installed only for that lookup.

## Tests

`apps/authentication/tests/` has 8 modules (~137 methods) covering auth flows, social login, MFA, passkeys, email links,
admin session, schema, and security hardening. `apps/users/tests/` covers refactor behavior, avatars, users, and admin
(~84 methods). Full commands: [Testing and Quality Gates](../reference/testing.md).

## Related pages

- [Authentication and Account Lifecycle](../workflows/authentication.md) — user-facing flows.
- [Security and Authentication Model](../architecture/security.md) — identity planes/matrix.
- [Backend Data Model](../reference/data-model-backend.md) — User constraints.
- [Avatar/frontend profile](../frontend/profile-social-watchlists.md) — UI consumption.
