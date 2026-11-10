# CineBox authentication: architecture and flows

This guide explains how the current frontend and backend work together. Start
with sections 1–3 for the architecture, then follow the individual flows.

## 1. The main idea

CineBox uses **JWT authentication stored in HttpOnly cookies**.

After successful sign-in, Django sends cookies to the browser. The browser stores
and attaches them to later requests automatically. React receives user information,
not the JWTs. It does not read, decode, or store access/refresh tokens.

The backend decides whether a request is authenticated and authorized. Showing
or hiding a frontend button is only a user-experience decision; it does not grant
access to backend data.

## 2. Architecture and responsibilities

A normal authenticated request follows this path:

```text
React page or component
  → authApi / usersApi / another feature API client
  → cookieFetch()
  → /backend/api/v1/... on the Next.js server
  → /api/v1/... on Django
  → backend response and any Set-Cookie headers
  → browser and React
```

| Layer                 | Responsibility                                                                                                                |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| React components      | Forms, validation, loading states, navigation, and friendly errors.                                                           |
| `lib/auth-api.ts`     | Registration, login, MFA verification, passkey login, email verification, reset, logout, and social-session exchange.         |
| `lib/auth-session.ts` | Cookie requests, CSRF headers, automatic refresh, session lookup, and session-change events.                                  |
| `lib/users-api.ts`    | Shared authenticated JSON and streaming requests for feature APIs.                                                            |
| Next.js proxy         | Forwards requests to Django and returns responses/cookies to the browser. Adjusts cookie paths and social callback redirects. |
| Django REST Framework | Runs authentication, permissions, validation, and API views.                                                                  |
| `dj-rest-auth`        | Password login, JWT cookie responses, logout, password recovery, MFA, and passkeys.                                           |
| `django-allauth`      | Email confirmation and Google/42 provider authorization and sessions.                                                         |
| SimpleJWT             | Access/refresh token validation and renewal.                                                                                  |
| Resend                | Delivers emails sent by Django. Its credentials stay on the backend.                                                          |
| nginx                 | Serves the backend HTTPS entry point and collected static assets, including Swagger CSS/JavaScript.                           |

### Why the Next.js proxy exists

The browser talks to its own frontend origin:

```text
Browser:  http://localhost:3000/backend/api/v1/users/me/
Upstream: http://127.0.0.1:8000/api/v1/users/me/
```

This lets browser requests use `credentials: "same-origin"`. The proxy forwards
cookies and CSRF headers to Django; it does not generate JWTs or decide whether
the user is allowed to access a resource.

API responses must retain separate `Set-Cookie` headers. Combining or dropping
these headers can break login, refresh, or logout.

## 3. Cookies and browser storage

| Cookie          | Purpose                                                                  | JavaScript access                       | Path through the frontend |
| --------------- | ------------------------------------------------------------------------ | --------------------------------------- | ------------------------- |
| `access-token`  | Authenticates ordinary protected API requests.                           | HttpOnly: cannot be read by JavaScript. | `/`                       |
| `refresh-token` | Obtains a new access cookie after expiration.                            | HttpOnly.                               | `/backend/api/v1/auth/`   |
| `sessionid`     | Carries Django's OAuth state and the authenticated social-login session. | HttpOnly.                               | `/backend/api/v1/auth/`   |
| `csrftoken`     | Supplies the token echoed in state-changing requests.                    | Readable, intentionally.                | `/`                       |

The backend scopes refresh/session cookies to `/api/v1/auth/`. The proxy changes
that path to `/backend/api/v1/auth/`, because that is the path the browser uses.
It also preserves cookie attributes such as `HttpOnly`, `Secure`, and `SameSite`.

### What is still stored in browser storage?

- `sessionStorage.social_return_path`: the desired destination after Google/42 login.
- `localStorage.auth-session-event`: a timestamp notifying other tabs that the
  session changed. It is not a credential or proof of authentication.
- Feature data, such as chat history, may use separate storage entries.

Old `access_token` and `refresh_token` local-storage entries are removed by
`sessionChanged()`. The current clients never use them to authorize requests.

## 4. CSRF: protecting cookie-based writes

Cookies accompany browser requests automatically. Django therefore also checks
CSRF for protected state-changing requests, so possession of an ambient cookie
alone is insufficient for those requests.

`csrfHeaders()` performs these steps:

1. Read the `csrftoken` cookie.
2. If missing, request `GET /auth/account-confirm-email/`. The backend middleware
   issues a CSRF cookie. This GET does **not** send a verification email.
3. Add the cookie value to the `X-CSRFToken` request header.

`cookieFetch()` adds that header for methods other than `GET`, `HEAD`, and
`OPTIONS`, including JSON requests, multipart uploads, and chat-stream POSTs.
Concurrent CSRF bootstrap requests share one pending promise.

The backend must trust the frontend origin. A CSRF failure is not the same as an
expired JWT: the frontend does not solve a 403 by repeatedly refreshing tokens.

## 5. Registration and email verification

1. The user selects **Create an account** on `/login`.
2. The frontend validates the payload with the Zod schemas in
   [`lib/form-validation.ts`](../lib/form-validation.ts): username (up to 150
   characters), email (up to 320 characters), a password of at least 8 characters, and
   matching passwords. The backend remains authoritative for account
   uniqueness and Django password validators.
3. It sends `POST /auth/register/` with:

   ```json
   {
     "username": "cinefan",
     "email": "cinefan@example.com",
     "password1": "user-entered password",
     "password2": "user-entered password"
   }
   ```

4. Django validates the account and requests the confirmation email through its
   configured email backend.
5. On success, the frontend shows **Check your email**, the address used, and a
   resend action. It does not immediately navigate to the authenticated home page.
6. The email opens `/email/confirm/{key}`.
7. The page decodes the route key before submitting `POST /auth/register/verify-email/`
   with `{ "key": "..." }`. Signed keys contain colons; sending `%3A` instead of
   `:` changes the key and makes verification fail.
8. After successful verification, the user sees the sign-in form with confirmation.

`POST /auth/register/resend-email/` accepts `{ "email": "..." }`. Resend is shown
on the post-registration screen or in a relevant recovery flow, not on the initial
login form.

**Email-verification enforcement belongs to the backend.** The running API must
receive `ACCOUNT_EMAIL_VERIFICATION=mandatory` to require verification. A value
in `.env` has no effect inside Docker unless Compose passes it into the container.
The frontend also recognizes an unverified-email login error and offers resend.

If registration returns a server/network error, the account might already exist
because saving the account and delivering its email are separate steps. The UI
explains that uncertainty and offers verification-email recovery instead of
claiming the account or email definitely succeeded.

## 6. Password login

The form sends `POST /auth/token/` with `{ username, password }`.

For an account without an MFA challenge, the backend sets the JWT cookies and
returns a user payload. A simplified response is:

```json
{
  "success": true,
  "data": {
    "user": { "pk": "user-uuid", "username": "cinefan" }
  }
}
```

The auth serializer uses `pk`; the profile endpoint uses `id`. The sign-in code
accepts either identifier. No access or refresh token is expected in the JSON.

After success, the frontend broadcasts a session change, briefly displays
**You are in**, then navigates to an allowed `next` destination or `/home`.
The return-path allowlist prevents arbitrary external redirects.

Login requests do not automatically refresh on a 401: incorrect credentials must
be displayed as a login error, not treated as an expired existing session.

## 7. MFA: authenticator and recovery codes

MFA is an additional step for password login on an enrolled account.

1. Password login returns `{ mfa_required: true, ephemeral_token: "..." }`.
2. The frontend switches to **Verify your sign-in**. It does not report success yet.
3. The user enters an authenticator code or an unused recovery code.
4. The frontend sends `POST /auth/mfa/verify/` with `{ ephemeral_token, code }`.
5. Only successful verification completes login and sets the JWT cookies.

The ephemeral challenge is kept in component memory, not persistent storage.
Its expiration is enforced by the backend.

At `/profile#security`, the user can:

- Start authenticator setup and scan its QR code or enter the setup key manually.
- Confirm enrollment with a current code.
- View and hide unused recovery codes.
- Replace recovery codes after confirming that the old codes will stop working.
- Disable the authenticator by supplying a valid code.

Setup secrets and displayed recovery codes stay in component state. The UI does
not persist them in local storage.

**Current backend policy:** TOTP protects password login. The social-session
exchange does not issue another TOTP challenge after Google/42 authentication.
Passkeys have their own WebAuthn flow. Changing this policy requires coordinated
backend and frontend work.

## 8. Passkeys

A passkey lets the browser/device prove possession of a credential through
WebAuthn. The backend validates the challenge, origin, and relying-party domain.
The frontend does not receive the private key.

### Enrollment

1. The signed-in user selects **Add a passkey** in account security.
2. `POST /auth/passkeys/register/begin/` returns creation options.
3. `PublicKeyCredential.parseCreationOptionsFromJSON()` prepares those options.
4. `navigator.credentials.create()` opens the browser/device prompt.
5. `POST /auth/passkeys/register/complete/` submits `{ credential, name }`.
6. The list refreshes. The user can remove a passkey after confirmation.

### Sign-in

1. On `/login`, enter a username and select **Sign in with a passkey**.
2. `POST /auth/passkeys/login/begin/` returns request options and `session_id`.
3. `navigator.credentials.get()` obtains the signed assertion.
4. `POST /auth/passkeys/login/complete/` submits `{ credential, session_id }`.
5. The backend validates it and sets the same JWT cookies as password login.

Unsupported browsers retain password sign-in. Cancellation and timeout are
reported without treating the user as authenticated.

Local enrollment requires `PASSKEY_RP_ID=localhost` and an allowed origin matching
`http://localhost:3000`. A credential registered for another relying-party domain
cannot be used as a localhost passkey.

## 9. Google and 42 sign-in

Social login has two different session stages:

```text
Provider authorization → authenticated Django session → JWT cookies
```

1. The frontend saves the allowed return path in session storage.
2. Browser navigation opens `/backend/api/v1/auth/social/{provider}/login/`.
3. Allauth saves OAuth state in a Django session and redirects to Google or 42.
4. The provider redirects the browser to the configured callback through the proxy.
5. Allauth checks the state and exchanges the authorization code on the backend.
   Provider secrets and provider token exchange stay on the backend.
6. The proxy redirects a completed callback to `/login?social=callback`.
7. The frontend posts to `/auth/session/`, with the Django session cookie and CSRF
   header. This exchanges the authenticated session for JWT cookies.
8. The frontend completes sign-in and restores the saved return destination.

Receiving the provider callback alone does not complete API authentication. The
`/auth/session/` exchange is required; ordinary protected endpoints use the JWT
cookie rather than the temporary OAuth session.

A ref holds the pending exchange so React effect re-runs do not exchange the
same social session twice. Cancelled, incomplete, and failed flows have their own
feedback instead of silently treating the browser as signed in.

### Why old session cookies broke callbacks

Older releases placed `sessionid` at `/`. The current session is scoped to
`/backend/api/v1/auth/`. Both cookies can coexist, and Django can select the stale
one when the browser sends duplicate names.

When a fresh provider login sets the scoped session cookie, the proxy expires
obsolete `sessionid` cookies at `/` and `/api/v1/auth/`. This prevents the wrong
session from hiding the stored OAuth state.

## 10. Protected requests, refresh, and logout

### Checking the current user

`getSession()` requests `/users/me/`:

- Success returns the current user.
- A final 401 means there is no usable session and returns `null`.
- A network/server failure remains an error; it is not evidence of authentication.

Concurrent session lookups share a pending promise. Profile, watchlist, social,
media-discussion, home, and chat code use backend requests instead of testing
whether a token exists in local storage.

### Automatic refresh

For a normal protected request, `cookieFetch()`:

1. Sends the request with cookies.
2. On 401, calls `POST /auth/token/refresh/` with no token in the body.
3. The browser supplies the scoped refresh cookie; Django sets a new access cookie.
4. Retries the original request once.
5. If refresh fails with 400/401, returns a session-expired result. Server/network
   refresh failures remain connection errors.

Concurrent refresh attempts within the same page share one pending promise.
There is no unlimited retry loop. A second 401 is returned to the caller for
sign-in/guest handling. The refresh endpoint itself never recursively refreshes.

### Logout

`POST /auth/logout/` clears the server-issued cookies. Only after a successful
response does the UI broadcast the session change and navigate away.

If logout fails, the UI keeps an error and a retry option. Deleting a local-storage
value would not remove an HttpOnly cookie, so it is not a valid replacement for
server logout.

`auth-session-changed` notifies the current tab; a storage event notifies other
tabs. Feature components reload or clear user-specific state accordingly.

## 11. Errors and user experience

The API can wrap responses in `{ success, data, errors, meta }`.
`AuthApiError` extracts useful error text and field errors without displaying
request IDs or response metadata as form messages.

| Situation                                     | Frontend behavior                                                     |
| --------------------------------------------- | --------------------------------------------------------------------- |
| Empty fields or mismatched passwords          | Inline validation, focus on the first invalid field, no request sent. |
| Duplicate username/email or rejected password | Backend validation displayed against the relevant field.              |
| Incorrect login credentials                   | Clear username/password error.                                        |
| Unverified email                              | Explanation and contextual resend action.                             |
| Expired/used verification link                | Explanation with sign-in or resend recovery.                          |
| Invalid reset UID/token                       | Prompt to request a new reset link.                                   |
| Rate limit                                    | Ask the user to wait before retrying.                                 |
| Backend unavailable                           | Retry guidance without exposing internal server details.              |
| MFA or passkey cancellation/failure           | Remain unauthenticated and allow another attempt.                     |
| Request in progress                           | Disable relevant actions and guard duplicate submissions.             |

Form errors use accessible alerts; successful operations use status messages.
Password reset requests use a neutral message so the UI does not claim an email
address is registered.

## 12. Endpoint reference

Paths below are relative to Django's `/api/v1/`. Browser clients prepend
`/backend/api/v1/` instead.

| Method     | Path                                  | Main input / role                                           |
| ---------- | ------------------------------------- | ----------------------------------------------------------- |
| POST       | `auth/register/`                      | `username`, `email`, `password1`, `password2`               |
| POST       | `auth/register/resend-email/`         | `email`                                                     |
| POST       | `auth/register/verify-email/`         | `key`                                                       |
| POST       | `auth/token/`                         | `username`, `password`; user or MFA challenge response      |
| POST       | `auth/mfa/verify/`                    | `ephemeral_token`, `code`                                   |
| POST       | `auth/session/`                       | Redeem the social session using cookies and CSRF            |
| POST       | `auth/token/refresh/`                 | Refresh cookie; no token body                               |
| POST       | `auth/logout/`                        | Clear authentication cookies                                |
| GET        | `users/me/`                           | Current authenticated profile                               |
| POST       | `auth/password/reset/`                | `email`                                                     |
| POST       | `auth/password/reset/confirm/`        | `uid`, `token`, `new_password1`, `new_password2`            |
| GET        | `auth/mfa/status/`                    | Enrollment status                                           |
| GET / POST | `auth/mfa/totp/activate/`             | Get setup options / confirm with `activation_token`, `code` |
| POST       | `auth/mfa/totp/deactivate/`           | `code`                                                      |
| POST       | `auth/mfa/recovery-codes/`            | Read unused recovery codes                                  |
| POST       | `auth/mfa/recovery-codes/regenerate/` | Replace recovery codes                                      |
| POST       | `auth/passkeys/register/begin/`       | Begin enrollment                                            |
| POST       | `auth/passkeys/register/complete/`    | `credential`, `name`                                        |
| POST       | `auth/passkeys/login/begin/`          | `username` from the current UI                              |
| POST       | `auth/passkeys/login/complete/`       | `credential`, `session_id`                                  |
| GET        | `auth/passkeys/`                      | List registered passkeys                                    |
| DELETE     | `auth/passkeys/{id}/`                 | Remove a passkey                                            |
| GET        | `auth/social/{google                  | 42}/login/`                                                 | Start provider navigation |
| GET        | `auth/social/{google                  | 42}/login/callback/`                                        | Provider callback         |

The backend also exposes password-change and passkey-rename operations; the
current account-security UI does not provide forms for those operations.

## 13. Where to change the code

| File                                                                    | What to look for                                                                |
| ----------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| [Auth experience](../components/auth/auth-experience.tsx)               | Login/register/reset/verification/MFA form modes; provider and passkey sign-in. |
| [Auth API](../lib/auth-api.ts)                                          | Auth endpoint contracts and error parsing.                                      |
| [Auth session](../lib/auth-session.ts)                                  | CSRF, cookie requests, refresh, session checks/events.                          |
| [Proxy](../app/backend/[...path]/route.ts)                              | Upstream origin, cookie paths, OAuth redirects, legacy-cookie cleanup.          |
| [User API](../lib/users-api.ts)                                         | Shared JSON requests and authenticated streams.                                 |
| [Account security](../components/profile/account-security.tsx)          | MFA setup/recovery and passkey management.                                      |
| [Profile page](../components/profile/profile-page.tsx)                  | Account-security placement.                                                     |
| [Login page](../app/login/page.tsx)                                     | Entry point for the shared auth component.                                      |
| [Email confirmation](../app/email/confirm/[key]/page.tsx)               | Decode signed verification keys.                                                |
| [Reset request](../app/password-reset/page.tsx)                         | Forgot-password landing page.                                                   |
| [REST reset link](../app/password-reset/confirm/[uid]/[token]/page.tsx) | Pass email UID/token unchanged to the form.                                     |
| [Allauth reset fallback](../app/password-reset/confirm/[uid]/page.tsx)  | Split a native combined UID-hex/token link.                                     |

The reset UID is an opaque backend value. For the current allauth REST flow it is
UUID hex, not a value the frontend should base64-decode or otherwise reinterpret.

## 14. Local configuration and troubleshooting

Frontend `.env` for the local HTTP API:

```dotenv
BACKEND_ORIGIN=http://127.0.0.1:8000
```

Browser origin:

```text
http://localhost:3000
```

Relevant backend environment values:

```dotenv
ACCOUNT_EMAIL_VERIFICATION=mandatory
PASSKEY_RP_ID=localhost
PASSKEY_RP_ORIGINS=http://localhost:3000
```

Compose must forward these values to the API service. After changing its
environment mapping or values, recreate the service:

```sh
docker compose up -d --no-deps --force-recreate api
```

Backend CSRF trusted origins and provider callback registrations must match the
actual frontend origin. Local callback URLs are:

```text
http://localhost:3000/backend/api/v1/auth/social/google/login/callback/
http://localhost:3000/backend/api/v1/auth/social/42/login/callback/
```

Use the deployed HTTPS origin, matching passkey domain, and appropriate cookie
settings in production. Keep provider secrets and Resend credentials on the backend.

| Symptom                                                 | What to check                                                                                                                                                       |
| ------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Proxy 502 on all API requests                           | Backend availability and HTTP/HTTPS mismatch in `BACKEND_ORIGIN`. Port 8000 here speaks HTTP.                                                                       |
| Swagger HTML loads without CSS                          | Port 8000 must be published by nginx, which serves `/static/` from the shared staticfiles volume. Rebuild nginx and recreate api/nginx after changing this mapping. |
| Login succeeds but refresh fails                        | Refresh cookie exists and its browser path is `/backend/api/v1/auth/`.                                                                                              |
| CSRF 403                                                | CSRF cookie/header, trusted frontend origin, and forwarded cookies.                                                                                                 |
| OAuth callback fails                                    | Start a fresh login; check session cookie paths, stored state, and registered callback URLs. Do not replay an old authorization code.                               |
| Email verification 404                                  | Decode the route key once; check expiration/already-used state.                                                                                                     |
| Account exists but registration failed                  | Inspect backend email delivery logs before retrying registration.                                                                                                   |
| Passkey prompt fails on localhost                       | Check browser support, RP ID, and exact allowed origin.                                                                                                             |
| `.env` says mandatory but login allows unverified users | Inspect the running container setting and backend enforcement, not only the file.                                                                                   |

## 15. Tests

Run browser checks with the frontend dev server running. Set `TEST_BASE_URL` when
using another port.

```sh
node scripts/auth.smoke.mjs
node scripts/auth-social.smoke.mjs
node scripts/account-security.smoke.mjs
node scripts/chat.smoke.mjs
node scripts/social.smoke.mjs
node scripts/profile.smoke.mjs
TEST_BASE_URL=http://localhost:3000 node scripts/posts.smoke.mjs
node scripts/library-api.smoke.mjs
node --test scripts/post-votes.test.mjs
```

The auth and feature browser suites use mocked API responses. Account-security
coverage uses a virtual WebAuthn authenticator. Library and voting checks exercise
API helpers without a live backend.

This additional regression needs the running backend with both providers configured:

```sh
node scripts/oauth-cookie.smoke.mjs
```

It intercepts provider navigation, checks legacy-cookie cleanup and cookie scope,
and simulates a provider-error callback. It does not authorize a Google/42 account.

For end-to-end acceptance, also test actual inbox delivery, a fresh Google/42
sign-in, and passkey use on a real device. Those depend on external accounts and
configuration that mocked tests cannot validate.

### Frontend validation contract

The schemas in `lib/form-validation.ts` follow the running Django/DRF serializers.
Registration and login do not impose a 128-character password limit; password
change and reset do. DRF trims password whitespace, so forms submit the parsed
values. Django remains authoritative for common passwords, similarity, uniqueness,
and credential verification. MFA login accepts codes up to nine characters;
authenticator setup/removal uses six-digit TOTP codes.

Profile PATCH requests contain only changed, parsed fields. Email is read-only
in `UserUpdateSerializer`. Display names allow 50 characters, timezones 50, and
languages 10. A submitted bio must be nonempty and has no model length limit;
an untouched empty bio does not block other changes.
