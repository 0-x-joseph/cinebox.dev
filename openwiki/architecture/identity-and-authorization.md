---
type: architecture-authorization
title: Identity and Authorization
description: The three identity planes in the backend - DRF JWT access/refresh tokens, the custom password-reset AccessToken, and the internal AI-service token - plus the per-endpoint permission matrix and the boundaries that are not enforced.
tags: [security, authentication, authorization, jwt, internal-token, permissions]
---

# Identity and Authorization

This is the canonical home for "who is calling, and what are they allowed to do". Authentication and authorization are
not centralised in this codebase: DRF supplies JWT authentication, each view opts into a permission class by decorator,
and several views implement ownership checks inline in the function body. Cross-references:
[Backend Architecture Overview](../architecture/overview.md) for where `REST_FRAMEWORK` is configured,
[Authentication Lifecycle](../workflows/authentication-lifecycle.md) for the request-level token flows, and
[AI Service Contract](../integrations/ai-service-contract.md) for the counterpart that verifies the internal token.

## The three identity planes

```mermaid
flowchart TD
    Req["Incoming HTTP request"] --> AuthClass["rest_framework_simplejwt JWTAuthentication"]
    AuthClass -->|"valid Bearer access token"| Authed["request.user is a User"]
    AuthClass -->|"missing, invalid or expired"| Anon["request.user is AnonymousUser"]
    Authed --> Perm["View permission_classes gate"]
    Anon --> Perm
    Perm -->|"IsAuthenticated and anonymous"| R401["401 NotAuthenticated envelope"]
    Perm -->|"passes"| Body["View body may add ownership checks"]
    Body -->|"proxy or client call"| Internal["mint_internal_ai_token 60s HS256"]
    Internal --> AISvc["AI service verifies X-Internal-Auth"]
```

The gate order for a normal request, and the separate internal token used for machine-to-machine calls.

### Plane 1: user-facing DRF JWT

Configured by `REST_FRAMEWORK.DEFAULT_AUTHENTICATION_CLASSES = ["rest_framework_simplejwt.authentication.JWTAuthentication"]`
and `SIMPLE_JWT` in `core/settings.py`. There is no `SessionAuthentication` in DRF, so a DRF endpoint never accepts a
browser session cookie as identity — only a `Authorization: Bearer <access>` header.

| Setting | Value | Effect |
|---|---|---|
| `ACCESS_TOKEN_LIFETIME` | 30 minutes when `DEBUG` is true, otherwise **5 minutes** | Short production access tokens; the `DEBUG` branch is the reason local development feels forgiving. |
| `REFRESH_TOKEN_LIFETIME` | 1 day | Refresh is required at least daily. |
| `ROTATE_REFRESH_TOKENS` | `False` | Refreshing returns a new access token and leaves the refresh token unchanged. |
| `BLACKLIST_AFTER_ROTATION` | `False` | Irrelevant while rotation is off. |
| `UPDATE_LAST_LOGIN` | `False` | Obtaining a token does not touch `last_login`. `User.last_active` is `auto_now=True`, so it advances on any `User.save()`, not per request. |
| `rest_framework_simplejwt.token_blacklist` in `INSTALLED_APPS` | — | Creates the outstanding/blacklisted token tables that logout writes to. |

**Revocation gap.** `users.views.auth.logout` calls `RefreshToken(refresh).blacklist()`. Only the refresh token is
revoked. Access tokens in SimpleJWT are stateless and `JWTAuthentication` performs no blacklist lookup, so a stolen or
already-issued access token remains usable until it expires (up to 5 minutes in production, 30 in `DEBUG`). There is no
"log out everywhere" endpoint and no refresh-token family invalidation.

**Second gap.** `logout` blacklists whatever refresh string is in the request body without checking that it belongs to
`request.user`. The endpoint requires authentication, but the token-mutating action is not scoped to the caller's own
token. The view also wraps its whole body in a bare `except:`, so a malformed or foreign token produces the same
`{"message": "invalid token"}` 400 as an internal failure.

### Plane 2: the password-reset token

`users.views.auth.create_reset_token(user)` builds a token from SimpleJWT's `AccessToken` and mutates it:

```python
token = AccessToken.for_user(user)
token.set_exp(lifetime=timedelta(minutes=10))
token["type"] = "password_reset"
```

Properties worth knowing before you change anything here:

- **It is issued in the HTTP response body**, not emailed. The code carries an explicit
  `# WARNING: This must be emailed not sent directly to the user, update in the future` comment next to the `return`.
- **It is not single-use.** `reset_password` validates the signature, expiry, and the `type` claim, then calls
  `set_password` and `save`. The token stays valid for the rest of its 10 minutes and can be replayed to set the password
  again.
- **It is not invalidated by a password change.** Nothing links outstanding reset tokens to the credential they changed.
- **The `type` claim check is a `KeyError` away.** A plain access token has no `"type"` claim, so
  `decoded_token["type"]` raises `KeyError`, which the bare `except:` turns into `400 {"message": "invalid or expired token"}`.
  `PasswordResetAPITests.test_reset_password_wrong_token_type` pins that behaviour.
- **Password validators are not applied.** Neither `register` nor `reset_password` runs `AUTH_PASSWORD_VALIDATORS`; the
  configured validators only take effect through Django's form/`validate_password` path, which these views do not use.

### Plane 3: the internal AI-service token

`ai_gateway.token.mint_internal_ai_token(user_id, expires_in_seconds=60)` signs an HS256 JWT with
`settings.AI_SERVICE_SECRET` and the claims `user_id`, `iat`, `exp`. There is no `iss`, `aud`, `sub`, or `jti` claim, and
no key rotation: the same symmetric secret is the entire trust relationship. It is minted in two places —
`ai_gateway/client._headers` (for the Celery delivery path and single-interaction forwarding) and
`ai_gateway/views.ai_proxy_view` / `ai_chat_relay` (for proxied user traffic). The AI service verifies it from the
`X-Internal-Auth` header; see [AI Service Contract](../integrations/ai-service-contract.md).

Because the token is 60 seconds long and minted per outbound call, a retried Celery task mints a fresh token — there is no
long-lived credential for a worker to leak.

## Permission matrix

There is no `DEFAULT_PERMISSION_CLASSES`, so DRF's default `AllowAny` applies and every protected endpoint opts in.

| Endpoint family | Gate | Ownership check in body |
|---|---|---|
| `POST /api/v1/auth/register/` | `AllowAny` | — |
| `POST /api/v1/auth/token/`, `token/refresh/`, `token/verify/` | `AllowAny` (SimpleJWT views) | — |
| `POST /api/v1/auth/logout/` | `IsAuthenticated` | **No** — blacklists the body's refresh token unconditionally |
| `POST /api/v1/auth/forgot-password/`, `auth/reset-password/` | `AllowAny` | n/a (token possession is the credential) |
| `GET`/`PATCH /api/v1/users/me/` | `IsAuthenticated` | Implicit — always operates on `request.user` |
| `GET /api/v1/users/<username>/` | `IsAuthenticated` | Reads another user; returns `204` when `is_private` |
| All `/api/v1/media/*` (9 routes) | `AllowAny` | — |
| `POST /api/v1/reviews/` | `IsAuthenticated` | Duplicate check + `user=request.user` on save |
| `GET /api/v1/reviews/media/<tmdb_id>/`, `reviews/user/<username>` | `AllowAny` | — |
| `GET`/`PATCH`/`DELETE /api/v1/reviews/review/<pk>/` | `IsAuthenticated` | PATCH/DELETE require `review.user == request.user` → `403` |
| All `/api/v1/social/*` (5 routes) | `IsAuthenticated` | No — any authenticated user may read any user's graph |
| `GET /api/v1/notifications/<username>/` | `IsAuthenticated` | Yes — `request.user != user` → `401` |
| `POST /api/v1/notifications/toggle-read/` | `IsAuthenticated` | Yes — `request.user != notification.recipient` → `401` |
| `POST /api/v1/ai/chat/` | `IsAuthenticated` | n/a — mints an internal token for `request.user.id` |
| `ANY /api/v1/ai/<path>` | `AllowAny`, plus a path-prefix identity check | See below |

Two inconsistencies are worth flagging for anyone adding endpoints:

- The notifications views return **401** where a 403 is semantically correct (the caller *is* authenticated, just not
  the owner). Tests assert 401, so changing it is a breaking change.
- Deliberate duplicate-review protection is enforced twice: a pre-check in the view against the raw
  `request.data["media"]` value plus the model's `unique_user_media_reviews` constraint.

## The AI proxy's identity allowlist

`ai_gateway.views.ai_proxy_view` forwards everything under `api/v1/ai/` except `chat/`. It mints and attaches
`X-Internal-Auth` only when `request.user.is_authenticated`, and additionally rejects anonymous callers for four path
prefixes:

```python
identity_required = any(
    clean_path.startswith(prefix)
    for prefix in ["interactions", "recommend/for-you", "data/export", "data/import"]
)
```

That allowlist covers four of the five AI route families that require the internal token upstream. The upstream gate is the
FastAPI dependency `get_current_user_id` (`git show origin/main:apps/ai/app/core/auth.py`), which raises `401` unless
`X-Internal-Auth` carries a valid HS256 token with a `user_id`. The routes wired to it are `POST /ai/interactions`,
`GET|POST /ai/data/export`, `POST /ai/data/import`, `GET /ai/recommend/for-you`, and `POST /ai/chat`. Only the fifth,
`/ai/chat`, is outside this prefix list — and it does not need to be in it, because `ai_chat_relay` is a separate view that
requires DRF authentication and mints the token itself. So the backend-local guard is an early rejection, not the security
boundary:

- Paths that are neither in the list nor token-protected upstream — `POST /ai/recommend/by-description`, `/by-cast`,
  `/by-covers` (catalog-only endpoints with no `get_current_user_id` dependency) and everything under `/ai/analytics/*`
  (`analytics.py` declares no auth dependency, and `main.py` registers the router without a router-level `dependencies=`) —
  are forwarded **anonymously** and are not rejected by the upstream. Whether they then succeed depends on the AI service's
  own database reachability, which this repository cannot observe. If a new sensitive AI route is added without updating this
  list, the backend will happily forward anonymous traffic to it and the only protection is the AI service's own dependency
  wiring.
- The list can silently fall out of sync in the other direction too: it is a hand-maintained literal, so a newly
  token-required AI route is reachable anonymously through the catch-all unless someone edits this list in the same change.
- The proxy never forwards a refresh of the caller's own JWT; the AI service sees only the internal token, so
  AI-side authorization can only ever be "the backend said this user id".

## Not enforced

Read this list before assuming a boundary exists:

- **`user.is_private` is honoured in exactly one place** — `users.views.profile.get_user`, which returns `204` with a
  body `{"message": "user is private"}`. Nothing else consults it: `social.following_list`/`follower_list` list any
  user's graph, `reviews.list_user_reviews` returns any user's reviews, and `reviews.review_detail` exposes any review by
  primary key, all to any authenticated caller.
- **A private user is still followable.** `social.toggle_follow` looks the target up by id and never checks `is_private`.
- **No rate limiting anywhere.** `AUTH_PASSWORD_VALIDATORS` is configured but unused by these views; there is no
  throttling class in `REST_FRAMEWORK`, no login-attempt counter, and no lockout.
- **`forgot_password` is distinguishable.** The success path returns `200` with a `reset_token`; the failure path returns
  `400` with the generic message. The docstring claims the generic response prevents account enumeration, but the status
  code and the presence of `reset_token` leak whether an email is registered.
- **Media endpoints write activity rows for anonymous callers.** `log_with_req` stores `None` as the user but still
  records IP, user agent, referrer, and path; see [Operations](../reference/operations.md).
- **The public review listings leak nothing sensitive but leak existence**: `reviews/user/<username>` names any account
  and returns its reviews regardless of `is_private`.

## Focused tests

There is no dedicated authorization test module; the boundaries are pinned by placement within each app's suite:

| Suite | What it pins about identity/authorization |
|---|---|
| `users.tests.TokenAPITests` | Obtain/refresh/verify success, invalid credentials → 401, blacklisted refresh → 401. |
| `users.tests.LogoutAPITests` | Logout blacklists the refresh token (a subsequent refresh returns 401), missing/invalid refresh → 400, unauthenticated → 401. |
| `users.tests.PasswordResetAPITests` | Reset token works, login with the new password works, mismatched passwords, invalid token, and the wrong-token-type rejection. |
| `users.tests.MeAPITests` | Unauthenticated GET/PATCH → 401; read-only fields (`followers_count`, `is_verified`) cannot be set by the caller. |
| `users.tests.UserRetrievalAPITests` | Private account → 204, unknown account → 404, unauthenticated → 401. |
| `reviews.tests.ReviewAPITests` | Unauthenticated create → 401; another user's review PATCH/DELETE → 403. |
| `social.tests.SocialAPITests` | Every social endpoint unauthenticated → 401. |
| `notifications.tests.*` | Another user's notifications → 401; another user's notification toggle → 401. |

No test covers access-token survival after logout, reset-token replay, or `is_private` enforcement outside
`get_user` — those are documented gaps, not pinned behaviour.

## Related pages

- [Authentication Lifecycle](../workflows/authentication-lifecycle.md) — the request-level token flows.
- [users](../apps/users.md) — where the auth views and serializers live.
- [ai-gateway](../apps/ai-gateway.md) — the proxy and the internal token's minting sites.
- [API Response Conventions](../architecture/api-conventions.md) — what a 401 body looks like after rendering.
