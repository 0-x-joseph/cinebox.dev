---
type: workflow
title: Authentication and Account Lifecycle
description: Registration, email verification, password and passkey login, TOTP MFA, JWT cookie refresh/logout, password reset, and Google/42 OAuth session exchange across Django and the Next.js client.
tags: [authentication, accounts, jwt, oauth, mfa, passkeys, cookies]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-6e1902eb04f2643b43a211c9
    resource: repo://backend/apps/authentication/serializers/email.py
  - id: openwiki-source-eb54090d4ded06947afb51c5
    resource: repo://backend/apps/authentication/serializers/jwt.py
  - id: openwiki-source-cbf54818362a5c522c88d3ad
    resource: repo://backend/apps/authentication/serializers/mfa.py
  - id: openwiki-source-138e6c5f0b54c97f2d8c83f3
    resource: repo://backend/apps/authentication/services/email_links.py
  - id: openwiki-source-c88364de22de1dc700336fb1
    resource: repo://backend/apps/authentication/urls.py
  - id: openwiki-source-fad22b00ccb221071d6dd605
    resource: repo://backend/apps/authentication/views/cookies.py
  - id: openwiki-source-60389b8b3d2cf6ec3c2c0244
    resource: repo://backend/apps/authentication/views/mfa.py
  - id: openwiki-source-ae678ce1eb506720e40e5180
    resource: repo://backend/apps/authentication/views/refresh.py
  - id: openwiki-source-04f03741b4ab1344edd40b34
    resource: repo://backend/apps/authentication/views/session.py
  - id: openwiki-source-a4d782ef05e663547cfdd770
    resource: repo://backend/apps/authentication/views/social.py
  - id: openwiki-source-abcb16541cb8f8456de51c4f
    resource: repo://backend/apps/users/serializers.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-6be4859da2e407b024535dfa
    resource: repo://front-end/app/backend/%5B...path%5D/route.ts
  - id: openwiki-source-f09edcb165de770a057335e7
    resource: repo://front-end/app/email/confirm/%5Bkey%5D/page.tsx
  - id: openwiki-source-658113264dbe5a5bb1fb3506
    resource: repo://front-end/components/profile/account-security.tsx
  - id: openwiki-source-677eddc72ca9ed930ef2c0d6
    resource: repo://front-end/docs/authentication.md
  - id: openwiki-source-b8b593e10d898f01bfbf5e07
    resource: repo://front-end/lib/auth-api.ts
  - id: openwiki-source-21cef7bd06f725a6e3215af7
    resource: repo://front-end/lib/auth-session.ts
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Authentication and Account Lifecycle

Authentication is implemented by `apps.authentication` on top of dj-rest-auth, django-allauth, SimpleJWT, and
`dj_rest_auth.mfa` / `dj_rest_auth.passkeys`. The browser receives only HttpOnly cookies plus non-sensitive user data;
React never reads or stores the JWTs. The Next.js `/backend` proxy is part of the flow because it keeps every request
same-origin and rewrites cookie paths.

## Cookie contract

| Cookie | Contents | Lifetime | Path seen by browser |
|---|---|---|---|
| `access-token` | SimpleJWT access token | 5 min production / 30 min `DEBUG` | `/` |
| `refresh-token` | SimpleJWT refresh token | 1 day | `/backend/api/v1/auth/` (Django sets `/api/v1/auth/`) |
| `sessionid` | Django session used only for OAuth bootstrap/admin | Session | `/` (Django `SESSION_COOKIE_PATH="/"`; proxy preserves it) |
| `csrftoken` | Django CSRF token, readable by JS | Django default | `/` |

`JWT_AUTH_HTTPONLY=True`, `JWT_AUTH_COOKIE_USE_CSRF=True`, `JWT_AUTH_SECURE=True` (overridable for local LAN HTTP),
`SameSite=Lax`. Token bodies are stripped by `CookiesOnlyJWTSerializer`; login returns a user object, not `access` or
`refresh`.

## Registration and email verification

1. `/login` renders `AuthExperience` in `register` mode. Zod validates username (≤150), email (≤320), password length ≥8,
   and matching passwords before any request.
2. `POST /api/v1/auth/register/` with `username`, `email`, `password1`, `password2`. Django/allauth enforces unique
   username/email, password validators, and `ACCOUNT_EMAIL_VERIFICATION`.
3. The frontend shows “Check your email” and does not navigate to the authenticated app. A resend action calls
   `POST /auth/register/resend-email/` with `{email}`.
4. The email link opens `/email/confirm/{key}`. The page decodes the signed key once and posts
   `POST /auth/register/verify-email/` with `{key}`. Sending `%3A` instead of `:` for the key separator breaks the signed
   key, so the decode step matters.
5. `email_confirm_redirect` is the backend fallback: `GET /auth/account-confirm-email/<key>/` redirects to
   `EMAIL_CONFIRM_REDIRECT_BASE_URL/<key>`.
6. `ACCOUNT_EMAIL_VERIFICATION` is `optional` by default; `mandatory` makes unverified login fail. Compose must pass the
   value into the API container for it to take effect.

`ACCOUNT_PREVENT_ENUMERATION=True`, unique email, and the custom account adapter lower-case emails and generate a unique
username for social users.

## Password login

```mermaid
sequenceDiagram
    participant B as Browser
    participant N as Next proxy
    participant D as Django
    participant DB as backend-db
    B->>N: POST /backend/api/v1/auth/token/ {username,password}
    N->>D: POST /api/v1/auth/token/
    D->>DB: authenticate
    alt no MFA
        D->>DB: issue access + refresh
        D-->>N: user + Set-Cookie access-token, refresh-token
        N-->>B: user + cookies (paths rewritten)
    else TOTP enrolled
        D-->>N: {mfa_required:true, ephemeral_token}
        N-->>B: challenge (no auth cookies)
        B->>N: POST /auth/mfa/verify/ {ephemeral_token, code}
        N->>D: verify TOTP/recovery code
        D-->>B: user + auth cookies
    end
```

- `CookieMFALoginView` extends dj-rest-auth's `MFALoginView` and calls `JWTCookieAuthentication().enforce_csrf(request)`.
- The login serializer returns `user` with `pk`; the `/users/me/` serializer uses `id`. `AuthExperience` accepts either.
- Successful login calls `sessionChanged()` and navigates to an allowlisted `next` path or `/home`. The allowlist is
  `/home`, `/chat`, `/chat-user`, `/profile`, `/profile/analytics`, `/watchlists[/id]`, `/media/(movie|tv)/id`, and
  `/users/<name>[/watchlists]`; anything else falls back to `/home`.
- Login does **not** auto-refresh on 401: bad credentials must stay a login error.

## JWT refresh and logout

- `cookieFetch` sends a protected request with cookies. On 401 it calls `POST /api/v1/auth/token/refresh/` once, sharing a
  single in-flight promise across concurrent callers, then retries the original request once.
- `CookiesOnlyTokenRefreshView` extends the cookie refresh view, validates that the refresh token's user still exists
  (`PasswordBoundCookieTokenRefreshSerializer`), and strips `access`, `refresh`, and expiration fields from the response.
  `ROTATE_REFRESH_TOKENS=False`, so the refresh token is reused; the access cookie is replaced.
- If refresh returns 400/401, the frontend returns a session-expired result; other refresh failures remain connection
  errors. The refresh endpoint itself never recurses.
- `POST /auth/logout/` blacklists/clears the refresh token and removes cookies. The frontend only broadcasts
  `auth-session-changed` and navigates after a successful response; deleting local storage would not remove HttpOnly
  cookies.
- A password change requires `old_password` (`OLD_PASSWORD_FIELD_ENABLED=True`) and revokes existing tokens/sessions through
  `LOGOUT_ON_PASSWORD_CHANGE=True` and `CHECK_REVOKE_TOKEN=True`.
- `sessionChanged()` increments `sessionVersion`, clears the cached session probe, and broadcasts `auth-session-changed`.
  A login that replaces a pending probe makes the old probe's result stale; its callers transparently receive the fresh
  account instead of the previous one.
- `/users/me/` exposes `has_password` (from `has_usable_password`). The profile UI hides the change-password form for
  OAuth/passkey-only accounts, while MFA/passkey management remains available.

## Password reset

1. `/password-reset` collects an email and posts `POST /auth/password/reset/`.
2. `FrontendPasswordResetSerializer` uses `frontend_password_reset_url`, which calls allauth's `get_frontend_url` for
   `password_reset_confirm` and falls back to the backend generator.
3. The email link contains `{uid}/{token}` and opens `/password-reset/confirm/[uid]/[token]` (or the single-segment
   allauth fallback `/password-reset/confirm/[uid]`).
4. The SPA posts `{uid, token, new_password1, new_password2}` to `POST /auth/password/reset/confirm/`.
5. The backend `GET /auth/password/reset/confirm/<uidb64>/<token>/` and allauth account routes are redirect/handler
   fallbacks; the SPA is the normal destination.

The reset UID is opaque backend data (UUID hex for the current flow), not something the frontend should decode. A neutral
message is shown for reset requests so the UI does not reveal whether an email exists.

## TOTP MFA

Enrollment (authenticated, `/profile#security`):

1. `GET /auth/mfa/totp/activate/` returns `secret`, `totp_url`, a QR data URI, and a signed `activation_token`.
   `UUIDSafeTOTPActivateView` exists because the library's activation view cannot round-trip this project's UUID user id.
2. The user scans the QR or enters the secret and submits `activation_token` + a current 6-digit code.
3. `UUIDSafeTOTPActivateConfirmSerializer` verifies the activation token signature/expiry and that its `uid` matches the
   request user, then validates the code; success stores the device and returns recovery codes.
4. `POST /auth/mfa/totp/deactivate/` disables it; `GET /auth/mfa/status/` reports enrollment; `POST
   /auth/mfa/recovery-codes/` reads unused codes; `POST /auth/mfa/recovery-codes/regenerate/` replaces them.

Login challenge:

- When TOTP is enrolled, `POST /auth/token/` returns `{mfa_required: true, ephemeral_token}` and sets no auth cookies.
- `POST /auth/mfa/verify/` accepts `{ephemeral_token, code}`; success issues the JWT cookies.
- `MFA_EPHEMERAL_TOKEN_TIMEOUT` is 300 seconds by default. The ephemeral token is kept in component memory, not storage.

**Policy gap:** the social-session exchange does not issue a TOTP challenge; it trusts the provider login. Passkeys are a
separate WebAuthn flow, not a second factor.

## Passkeys (WebAuthn)

Enrollment (authenticated): `POST /auth/passkeys/register/begin/` → browser `navigator.credentials.create()` →
`POST /auth/passkeys/register/complete/` with `{credential, name}`. The list is `GET /auth/passkeys/`; delete/rename via
`GET|PATCH|DELETE /auth/passkeys/<pk>/`.

Login: `POST /auth/passkeys/login/begin/` with `{username}` → `navigator.credentials.get()` →
`POST /auth/passkeys/login/complete/` with `{credential, session_id}`. Success sets the same JWT cookies as password login.

`PASSKEY_RP_ID` must equal or be a registrable suffix of the origin running the ceremony; `PASSKEY_RP_ORIGINS` must include
that origin. The default is `cinebox.dev` / `https://cinebox.dev`; local development needs `localhost` and an HTTPS or
localhost origin. Changing the RP ID invalidates existing credentials. The frontend checks
`PublicKeyCredential.parseRequestOptionsFromJSON` and falls back to password sign-in when unsupported.

## Google and 42 OAuth

```mermaid
sequenceDiagram
    participant B as Browser
    participant P as Next proxy
    participant D as Django/allauth
    participant O as Google/42
    B->>P: GET /backend/api/v1/auth/social/google/login/
    P->>D: configure redirect_uri and start
    D->>D: save OAuth state in session
    D-->>B: 302 to provider
    B->>O: consent
    O-->>B: 302 callback
    B->>P: GET .../login/callback/?code&state
    P->>D: forward callback
    D->>O: exchange code, fetch profile
    D-->>P: authenticate + set sessionid
    P-->>B: 303 /login?social=callback
    B->>P: POST /auth/session/ (session + CSRF)
    P->>D: SessionAuthentication + CSRF
    D-->>B: JWT cookies + user
```

- `_provider_login` returns `503` with `missing_settings` when `GOOGLE_CLIENT_ID`/`SECRET` or
  `FORTY_TWO_CLIENT_ID`/`SECRET` are absent. Callback network failures return a safe `502`; a provider that returns no
  usable email yields a signup notice.
- `ProxyRedirectUriMixin` uses `SOCIALACCOUNT_REDIRECT_URIS` (`GOOGLE_REDIRECT_URI`, `FORTY_TWO_REDIRECT_URI`) so the
  browser callback goes through the Next proxy, not directly to Django.
- The proxy uses `redirect: "manual"` for social routes and rewrites the completion to `/login?social=callback`,
  incomplete signup to `/login?social=incomplete`, and provider failure to `/login?social=error`. It also expires legacy
  `sessionid` cookies at `/` and `/api/v1/auth/` when a fresh login starts, preventing a stale duplicate cookie from
  hiding the OAuth state.
- The frontend stores the intended destination in `sessionStorage.social_return_path` before leaving the page. On
  `?social=callback` it posts to `/auth/session/` (single-flight ref), calls `sessionChanged()`, and redirects to the saved
  allowlisted path.
- `SessionLoginView` uses `SessionAuthentication` + `IsAuthenticated` and `throttle_scope="dj_rest_auth"`; it mints the JWT
  pair and sets the cookies. Receiving the provider callback alone is not API authentication.
- `TranscendenceSocialAccountAdapter` lower-cases email, generates a unique username, copies a provider picture into
  `User.avatar` if empty, and treats `TRUSTED_EMAIL_PROVIDERS` (default `forty_two`) as verified.

## Frontend entry points

| Route / component | Role |
|---|---|
| `app/login/page.tsx` → `AuthExperience` | Login, register, MFA, passkeys, social start, reset request |
| `app/email/confirm/[key]/page.tsx` | Decode verification key and call verify |
| `app/password-reset/page.tsx` | Request reset email |
| `app/password-reset/confirm/[uid]/[token]/page.tsx` | Submit new password |
| `app/password-reset/confirm/[uid]/page.tsx` | Allauth combined-key fallback |
| `components/profile/account-security.tsx` | TOTP enrollment/recovery and passkey management |
| `lib/auth-api.ts` | Endpoint wrappers and error extraction |
| `lib/auth-session.ts` | CSRF, cookie fetch, refresh, `getSession`, session event |

`AuthApiError` surfaces `errors`, `detail`, or `message` without exposing request ids. Form errors are shown inline; the
frontend handles duplicate account, unverified email, expired links, rate limit, network failure, and cancelled MFA/passkey
prompts without marking the user signed in.

## Related pages

- [Security and Authentication Model](../architecture/security.md) — token planes and authorization rules.
- [Next.js Frontend Architecture](../architecture/frontend.md) — proxy and cookie mechanics.
- [API Endpoint Reference](../reference/api-endpoints.md) — auth route table.
- [Configuration Reference](../reference/configuration.md) — OAuth, email, MFA, and passkey variables.
