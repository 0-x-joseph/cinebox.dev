---
type: runtime-workflow
title: Authentication Lifecycle - JWT, Reset Tokens and Logout
description: The end-to-end token lifecycle across SimpleJWT views, the blacklist app, the custom password-reset token minted by create_reset_token, and how each stage writes to the activity log.
tags: [authentication, jwt, simplejwt, password-reset, logout, lifecycle]
---

# Authentication Lifecycle — JWT, Reset Tokens and Logout

This page follows a token from issuance to revocation across the third-party SimpleJWT views, the project's own
`users.views.auth` functions, the blacklist tables, and the [activity log](../apps/activity.md). The permission and
identity model that consumes these tokens is in
[Identity and Authorization](../architecture/identity-and-authorization.md); the endpoint table is in
[users](../apps/users.md#endpoints).

Owners: `backend/users/views/auth.py`,
`backend/users/urls.py`, `backend/users/serializers.py`,
and the `SIMPLE_JWT` block in `backend/core/settings.py`.

## The flows

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant R as register
    participant T as TokenObtainPairView
    participant DB as users.User and token_blacklist
    participant A as activity.services
    participant V as TokenRefreshView
    participant L as logout

    C->>R: POST /api/v1/auth/register/ username, email, password
    R->>DB: UserRegisterSerializer.save sets password hash and saves
    R-->>C: 201 message User created successfully
    C->>T: POST /api/v1/auth/token/ username and password
    T->>DB: authenticate and issue access plus refresh
    T-->>C: 200 access and refresh
    C->>C: send Authorization Bearer access on every protected call
    C->>V: POST /api/v1/auth/token/refresh/ refresh
    V->>DB: verify signature, expiry and blacklist
    V-->>C: 200 new access
    C->>L: POST /api/v1/auth/logout/ refresh
    L->>DB: RefreshToken.blacklist inserts OutstandingToken and BlacklistedToken
    L->>A: log_with_req LOGOUT
    L-->>C: 200 message logged out successfully
```

Registration, issuance, refresh, and logout, showing where the blacklist and the activity log are written.

Key ordering and lifetime facts:

1. **Registration does not issue a token.** `register` returns `201 {"messsage": "User created successfully"}` (the typo
   in the key is in the source) and the client must call `/auth/token/` separately. The password is hashed with
   `set_password` inside `UserRegisterSerializer.create`.
2. **Access-token lifetime depends on `DEBUG`**: 30 minutes when `DEBUG=True`, otherwise **5 minutes**. Any environment
   change to `DEBUG` silently changes every client's refresh cadence. Refresh lifetime is 1 day in both cases.
3. **The three token views are SimpleJWT's own views**, registered without `@extend_schema` wrappers, so their request and
   response bodies come from the library rather than from project serializers, and they do **not** call `log_with_req`.
   There is no `login` activity event as a result.
4. **`UPDATE_LAST_LOGIN = False`**, so issuing a token does not touch `User.last_login`. The only recency signal is
   `User.last_active` (`auto_now=True`), which advances whenever the row is saved — not on every authenticated request.
5. **Logout blacklists only the refresh token.** `RefreshToken(refresh).blacklist()` writes `OutstandingToken` and
   `BlacklistedToken` rows (the `rest_framework_simplejwt.token_blacklist` app in `INSTALLED_APPS` provides the tables).
   The already-issued **access token stays valid until it expires**, because `JWTAuthentication` verifies access tokens
   statelessly and never consults the blacklist. With `BLACKLIST_AFTER_ROTATION = False` and
   `ROTATE_REFRESH_TOKENS = False`, refresh tokens are not rotated, so a leaked refresh token is usable for its full day
   unless it is explicitly blacklisted.
6. **The logout body's refresh token is not checked against the caller.** The view requires `IsAuthenticated` for the
   *access* token but blacklists whatever `refresh` value the body carries, so possessing another user's refresh token is
   sufficient to invalidate it.
7. **`logout` swallows every exception.** After a successful blacklist, `log_with_req(request, EventType.LOGOUT)` runs
   inside the same `try`; if the activity INSERT fails, the bare `except:` returns `400 {"message": "invalid token"}`
   even though the token was already revoked.

```mermaid
flowchart TD
    Start["POST /api/v1/auth/forgot-password/ with email"] --> HasEmail{"email present"}
    HasEmail -->|no| E400a["400 email is required"]
    HasEmail -->|yes| Lookup["User.objects.get(email=email)"]
    Lookup -->|DoesNotExist| Generic["400 generic_response without reset_token"]
    Lookup -->|found| Mint["create_reset_token: AccessToken.for_user, exp 10 minutes, type password_reset"]
    Mint --> Log1["log_with_req FORGOT_PASSWD"]
    Log1 --> Reply["200 generic_response plus reset_token in the body"]
    Reply --> Submit["POST /api/v1/auth/reset-password/ with reset_token, password, confirm_password"]
    Submit --> Match{"password equals confirm_password"}
    Match -->|no| E400b["400 password do not match"]
    Match -->|yes| Decode["AccessToken(reset_token)"]
    Decode -->|raises| E400c["400 invalid or expired token"]
    Decode --> Type{"type claim is password_reset"}
    Type -->|no or missing| E400c
    Type -->|yes| Set["user.set_password and save"]
    Set --> Log2["log_with_req RESET_PASSWD"]
    Log2 --> Done["200 password reset successfully"]
```

The password-reset path, including both failure exits. The token remains usable for the rest of its 10-minute lifetime
after a successful reset.

## The password-reset token

`create_reset_token` is a second token plane built out of SimpleJWT's `AccessToken` class:

```python
def create_reset_token(user):
    token = AccessToken.for_user(user)
    token.set_exp(lifetime=timedelta(minutes=10))
    token["type"] = "password_reset"
    return str(token)
```

- **It is re-labelled, not re-scoped.** Verified claims for a minted token:
  `{'token_type': 'access', 'exp': …, 'iat': …, 'jti': …, 'user_id': '1', 'type': 'password_reset'}`. SimpleJWT's
  `token_type` is still `"access"`, so the only discriminator `reset_password` can use is the custom `type` claim. A plain
  access token has no `type`, so `decoded_token["type"]` raises `KeyError`, the bare `except:` catches it, and the
  response is `400 {"message": "invalid or expired token"}`.
- **Verified only in `reset_password`.** `JWTAuthentication` will happily accept a reset token as a bearer credential on
  any protected endpoint for its 10-minute life, because it is a structurally valid access token for that user. The
  `type` claim is not consulted by the authentication class.
- **Not single-use and not invalidated by the reset.** A successful reset does not delete or blacklist the token, so the
  same value can reset the password again within the 10-minute window, and it survives `set_password` (which does not
  rotate any token state because `UPDATE_LAST_LOGIN`/token-versioning features are off).
- **Delivered in the HTTP response.** `forgot_password` returns the token in the response body, next to an in-source
  warning: `# WARNING: This must be emailed not sent directly to the user, update in the future`. There is no email
  backend configured, so this is the only delivery channel today and any caller who knows a victim's email can reset that
  account's password.
- **The generic-response goal is only partly met.** Unknown emails get `400` with the generic message and no token, while
  known emails get `200` with a token, so the status code distinguishes the two cases and account enumeration is possible
  despite the docstring's claim.
- **No password policy is applied.** `AUTH_PASSWORD_VALIDATORS` is configured, but `set_password` does not run validation,
  and neither `register` nor `reset_password` calls `validate_password`. Any non-empty string is accepted.

## Configuration that governs the lifecycle

From the `SIMPLE_JWT` block and `REST_FRAMEWORK` in `backend/core/settings.py`:

| Setting | Value | Consequence |
|---|---|---|
| `ACCESS_TOKEN_LIFETIME` | 30 min if `DEBUG`, else 5 min | Lifetime keyed on an environment flag |
| `REFRESH_TOKEN_LIFETIME` | 1 day | Hard cap on session length |
| `ROTATE_REFRESH_TOKENS` | `False` | A refresh token is reusable until it expires or is blacklisted |
| `BLACKLIST_AFTER_ROTATION` | `False` | No automatic invalidation of the previous refresh token |
| `UPDATE_LAST_LOGIN` | `False` | `last_login` is never updated |
| `DEFAULT_AUTHENTICATION_CLASSES` | `JWTAuthentication` only | No session or basic auth; a session cookie alone cannot authenticate |
| `DEFAULT_PERMISSION_CLASSES` | not set | DRF's `AllowAny` default; every view opts in to protection (see [Identity and Authorization](../architecture/identity-and-authorization.md#permission-matrix)) |
| Throttling | none configured | `/auth/token/` accepts unlimited password attempts |

The `AUTH_USER_MODEL = "users.User"` setting means SimpleJWT and the blacklist tables reference the project's custom user
rather than `auth.User`.

## Focused tests

`backend/users/tests.py` — 411 lines, 35 tests, and it covers this
lifecycle closely (`media/tests.py` is the largest suite in the repo at 432 lines). `APIAuthMixin` provides
`_get_token`/`_get_refresh_token`/`_auth` helpers used across the file.

| Class | What it pins |
|---|---|
| `RegisterAPITests` | Successful registration creates a user whose `check_password` passes; a duplicate username is `400`; missing fields are `400`; **the password is never echoed in the response**. |
| `TokenAPITests` | Valid credentials return both `access` and `refresh`; wrong password is `401`; a refresh token returns a new access token; a malformed refresh token is `401`; **a blacklisted refresh token is `401`**; a valid token verifies; a malformed one does not. |
| `LogoutAPITests` | Logout succeeds; **blacklisting is proven by the subsequent refresh attempt returning `401`**; a missing refresh token is `400`; a malformed one is `400`; an unauthenticated request is `401`. |
| `PasswordResetAPITests` | A known email returns a `reset_token`; an unknown email is `400` with no token; a missing email is `400`; a valid token resets the password and the new password then works for `/auth/token/`; a missing token, mismatched passwords, a malformed token, and **a plain access token with the wrong `type`** are all `400`. |

`PasswordResetAPITests.test_reset_password_wrong_token_type` is the test that pins the `type` claim discriminator, and
`LogoutAPITests.test_logout_blacklists_token` is the one that pins revocation. Neither the token's reuse after reset nor
the access token's survival after logout is asserted anywhere — those behaviours are unpinned.

## Validation

```bash
cd backend
poetry run python manage.py test users.tests.TokenAPITests
poetry run python manage.py test users.tests.LogoutAPITests
poetry run python manage.py test users.tests.PasswordResetAPITests
poetry run python manage.py test users                # whole app, 411 lines / 35 tests
```

## Extension points

- **Instrumenting login** means replacing the plain `TokenObtainPairView` route with a subclass that calls `log_with_req`
  after a successful issue; `EventType.LOGIN` already exists for it.
- **Adding rotation or blacklist-on-rotation** is a settings-only change (`ROTATE_REFRESH_TOKENS`,
  `BLACKLIST_AFTER_ROTATION`), but it changes the client contract: refresh responses would start returning a new refresh
  token that clients must store.
- **Closing the reset-token gaps** requires an email backend plus either a dedicated token class (with its own
  `token_type`, so `JWTAuthentication` rejects it) or a stored, single-use token row.
- **Rate limiting** would be added as `DEFAULT_THROTTLE_CLASSES`/`DEFAULT_THROTTLE_RATES` in `REST_FRAMEWORK`; nothing in
  the codebase does it today.

## Related pages

- [users](../apps/users.md) — the endpoints, serializers, and profile model behind these flows.
- [Identity and Authorization](../architecture/identity-and-authorization.md) — the three identity planes side by side and what is not enforced.
- [activity](../apps/activity.md) — the events written by logout and both reset steps.
- [Configuration and Runtime](../architecture/configuration-and-runtime.md#variable-by-variable-reconciliation) — where the JWT settings live.
