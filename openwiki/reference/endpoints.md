---
type: api-reference
title: Endpoint Reference - Every Route with Auth, Envelope and Pagination
description: Complete route table for /api/v1 plus admin and schema routes, with owning view, auth requirement, envelope applicability, and the pagination shape each endpoint produces.
tags: [reference, endpoints, routing, http, auth, pagination]
---

# Endpoint Reference — Every Route with Auth, Envelope and Pagination

The complete HTTP surface of the service. Routing ownership is `backend/core/urls.py` plus
one `urls.py` per app. Behavioural detail lives on the owning app page; this page is the lookup table, including the three
columns that are easy to get wrong: **auth**, **whether the response is enveloped**, and **what pagination shape** the
endpoint produces.

Auth legend: `public` = DRF's default `AllowAny`; `JWT` = `IsAuthenticated`; `JWT + ownership` = an explicit
`request.user` comparison inside the handler; `internal token` = the proxy mints `X-Internal-Auth` for the AI service.

## Non-API routes

| Method | Path | Handler | Notes |
|---|---|---|---|
| ANY | `/admin/` | Django admin | HTML, not enveloped. See the [admin inventory](../reference/operations.md#django-admin-inventory). |
| GET | `/api/v1/schema/` | `SpectacularAPIView` | OpenAPI document; own renderers. |
| GET | `/api/v1/docs/` | `SpectacularSwaggerView` | Swagger UI; references `name="schema"`. |
| GET | `/api/v1/redoc/` | `SpectacularRedocView` | ReDoc UI; references `name="schema"`. |

`API_VERSION` in `backend/core/settings.py` drives the `v1` in every `/api/v1/…` path,
so changing it moves the whole API surface at once.

## What the generated OpenAPI document actually covers

`poetry run python manage.py spectacular --validate --file /tmp/schema.yaml` exits `0` and emits a structurally valid
document with **32 paths**, but along the way it logs 47 errors across **9 unique views** and leaves their payloads
undescribed. The cause is uniform: `@extend_schema` is used only in `media/views.py`, `reviews/views.py`,
`reviews/serializers.py`, and `users/views/{auth,profile}.py`. Three apps never use it, so every one of their `@api_view`
function views falls back to a bare path entry:

| Owning app | Views with no documented request/response body |
|---|---|
| `social` | `follower_list`, `following_list`, `followers_count`, `following_count`, `toggle_follow` |
| `notifications` | `get_notifications`, `toggle_read` |
| `ai_gateway` | `ai_chat_relay`, `ai_proxy_view` |

What the fallback still produces correctly, and what it loses:

- The **paths exist**, e.g. `/api/v1/social/toggle-follow/{user_id}/`, and the path-parameter type is derived from the URL
  converter — so it is `string` because `social/urls.py` writes `<str:user_id>`, not `<int:user_id>` like `reviews` and
  `media`.
- **Auth is accurate**, derived from the permission classes: `jwtAuth` for `toggle_follow`/`toggle_read`, and
  `[jwtAuth, {}]` for the `ai_proxy_view` catch-all, matching its `AllowAny` + manual identity check.
- **Descriptions appear only when the view has a docstring** — `ai_proxy_view`'s summary text is generated, while
  `toggle_follow` (no docstring) gets none.
- **Request and response bodies are lost.** Every affected operation reports `description: No response body` and no
  `requestBody`, even where the runtime returns a real payload.

Practical consequence: the schema is trustworthy for routing and auth on all 32 paths, but **not** for body shapes on those
nine. `users` (`/api/v1/users/me/` → `UserMe`), `reviews`, and `media` do declare serializers for their bodies — but for
`media` those declarations are themselves wrong, so "described" does not mean "accurate" there. When you change a request or
response body on one of the nine undescribed views, nothing in the schema will reflect it — treat this page and the owning
app page as the contract. The schema also describes **pre-render payloads**, never the envelope; see
[API Response Conventions](../architecture/api-conventions.md#schema-documentation).

### Stale media response schemas

`media/views.py` advertises `responses={200: MediaSearchResponseSerializer}` on the search and discover views, and
`media/serializers.py` declares that serializer with the fields `page`, `total_pages`, `results`. The runtime payload comes
from `media/services.py::search_movies` (and `search_tv` / `search_multi` / `discover_movies` / `discover_tv`), which returns
`next`, `previous`, `count`, `results` — TMDB's own page shape, where `count` is `total_pages` and `next`/`previous` are
integers rather than the keys the serializer names. The two never agree, in either direction:

| | Declared by `MediaSearchResponseSerializer` | Actually returned by `media/services.py` |
|---|---|---|
| Page number of this response | `page` | *(absent)* |
| Total pages available | `total_pages` | *(absent)* |
| Item list | `results` | `results` (agrees) |
| Next / previous | *(absent)* | `next`, `previous` (page **numbers**) |
| `count` | *(absent)* | `total_pages` from TMDB |

Because the runtime dict contains both `count` and `results`, `StandardJSONRenderer` also hoists it into
`meta.pagination` (see [API Response Conventions](../architecture/api-conventions.md#pagination-classes)), so a client built
from the schema expects keys that never appear plus a `total_pages` that is really `count`. `TrendingResponseSerializer`
(`results` only) *does* match `media/services.py::trending`. If you change a media response shape, update both the service
return value and the declared serializer — nothing enforces agreement between them.

## `/api/v1/auth/…` (app `users`)

| Method | Path | View | Auth | Enveloped | Pagination |
|---|---|---|---|---|---|
| POST | `auth/register/` | `users.views.auth.register` | public | yes | — |
| POST | `auth/token/` | `rest_framework_simplejwt.views.TokenObtainPairView` | public | yes | — |
| POST | `auth/token/refresh/` | `TokenRefreshView` | public (body token) | yes | — |
| POST | `auth/token/verify/` | `TokenVerifyView` | public (body token) | yes | — |
| POST | `auth/logout/` | `users.views.auth.logout` | JWT | yes | — |
| POST | `auth/forgot-password/` | `users.views.auth.forgot_password` | public | yes | — |
| POST | `auth/reset-password/` | `users.views.auth.reset_password` | public | yes | — |

Details: [users](../apps/users.md#endpoints) and [authentication lifecycle](../workflows/authentication-lifecycle.md).

## `/api/v1/users/…` (app `users`)

| Method | Path | View | Auth | Enveloped | Pagination |
|---|---|---|---|---|---|
| GET | `users/me/` | `users.views.profile.me` | JWT | yes | — |
| PATCH | `users/me/` | `users.views.profile.me` | JWT | yes | — |
| GET | `users/<str:username>/` | `users.views.profile.get_user` | JWT | yes | — |

`GET users/<username>/` returns `204` with `data: null` for a private account (see
[users](../apps/users.md#profile-flows)). Details: [users](../apps/users.md#endpoints).

## `/api/v1/media/…` (app `media`)

All media routes are **public**: the app sets no `@permission_classes`, and the project has no
`DEFAULT_PERMISSION_CLASSES`. All are `GET` and all are enveloped.

| Path | View | Pagination shape |
|---|---|---|
| `media/movies/<int:tmdb_id>/` | `get_movie` | none (single object) |
| `media/tv/<int:tmdb_id>/` | `get_tvshow` | none |
| `media/search/<str:query>/` | `search` | TMDB passthrough (`count` is *total pages*) |
| `media/search/movies/<str:query>/` | `search_movie` | TMDB passthrough |
| `media/search/tv/<str:query>/` | `search_tv` | TMDB passthrough |
| `media/discover/movies/` | `discover_movies` | TMDB passthrough |
| `media/discover/tv/` | `discover_tv` | TMDB passthrough |
| `media/trending/` | `trending` | **none** — payload is `{"results": […]}` with no `count`, so no `meta.pagination` |
| `media/genres/` | `genres` | none; payload is `{"movies": […], "tv": […]}` |

Query strings are forwarded to TMDB verbatim (`request.GET.dict()`), so `page`, `language`, `region`, `sort_by`, and
friends all pass through — including the ability to override the endpoint's own `query`. Details:
[media](../apps/media.md), including the `500` risk on sparse TMDB payloads.

## `/api/v1/reviews/…` (app `reviews`)

| Method | Path | View | Auth | Pagination |
|---|---|---|---|---|
| POST | `reviews/` | `create_review` | JWT | — |
| GET | `reviews/media/<int:tmdb_id>/` | `list_reviews` | **public** | DRF page-number (`count` is a true item count, absolute URLs) |
| GET | `reviews/user/<str:username>` | `list_user_reviews` | **public** | DRF page-number |
| GET | `reviews/review/<int:pk>/` | `review_detail` | JWT | — |
| PATCH | `reviews/review/<int:pk>/` | `review_detail` | JWT + ownership (`403`) | — |
| DELETE | `reviews/review/<int:pk>/` | `review_detail` | JWT + ownership (`403`) | — |

Two contract quirks: the list route is `reviews/` (with a trailing slash) while `reviews/user/<username>` has **no**
trailing slash, so `/api/v1/reviews/user/alice/` is a `404` (verified); and `list_reviews` filters on
`media__tmdb_id` **without** `media_type`, so a movie and a TV show that share a TMDB id would both contribute reviews.
Details: [reviews](../apps/reviews.md).

## `/api/v1/social/…` (app `social`)

All require `JWT`, all are enveloped, and all page at 20 with DRF page-number pagination except the two count routes.

| Method | Path | View | Pagination |
|---|---|---|---|
| POST | `social/toggle-follow/<str:user_id>/` | `toggle_follow` | — |
| GET | `social/followers/<str:username>/` | `follower_list` | DRF page-number |
| GET | `social/followings/<str:username>/` | `following_list` | DRF page-number |
| GET | `social/followers/<str:username>/count/` | `followers_count` | — (`{"followers": n}`) |
| GET | `social/following/<str:username>/count/` | `following_count` | — (`{"following": n}`) |

Note the plural/singular asymmetry between `followings/` and `following/`, and that `<str:user_id>` accepts non-numeric
input (which produces a `500`). Details: [social](../apps/social.md#endpoints).

## `/api/v1/notifications/…` (app `notifications`)

| Method | Path | View | Auth | Pagination |
|---|---|---|---|---|
| POST | `notifications/toggle-read/` | `toggle_read` | JWT + ownership (`401`) | — |
| GET | `notifications/<str:username>/` | `get_notifications` | JWT + ownership (`401`) | DRF page-number |

`toggle-read/` is registered before `<username>/`, so it is not shadowed. Details:
[notifications](../apps/notifications.md#endpoints).

## `/api/v1/ai/…` (app `ai_gateway`)

| Method | Path | View | Auth | Enveloped | Notes |
|---|---|---|---|---|---|
| POST | `ai/chat/` | `ai_chat_relay` | JWT | **no** | SSE relay; raw upstream bytes with `Content-Type: text/event-stream` |
| ANY | `ai/<path>` | `ai_proxy_view` | public, with a four-prefix identity check | **no** | Raw pass-through of upstream status, body, and content type; own `401`/`502` bodies are bare `{"detail": …}` |

The catch-all claims every other path under `/api/v1/ai/`, including the empty path `/api/v1/ai/`, which proxies to
`{AI_SERVICE_URL}/ai/`. Identity is enforced locally for paths starting with `interactions`, `recommend/for-you`,
`data/export`, and `data/import`. Details: [ai-gateway](../apps/ai-gateway.md#http-gateway) and
[AI Service Contract](../integrations/ai-service-contract.md).

## Pagination shapes at a glance

There are **two incompatible `count` semantics** behind the same `meta.pagination` keys, and one endpoint family with no
pagination metadata at all:

| Producer | `count` | `next` / `previous` | Endpoints |
|---|---|---|---|
| DRF `PageNumberPagination` (page size 20, set per view) | Number of rows | Absolute URLs | `reviews/media/…`, `reviews/user/…`, all `social` lists, `notifications/<username>/` |
| TMDB passthrough (`media/services.py`) | `total_pages` from TMDB | Page **numbers** | `media/search/…`, `media/discover/…` |
| No `count` key | — | — | `media/trending/` → `data` stays `{"results": […]}` with no `meta.pagination` |

The global `DEFAULT_PAGINATION_CLASS` is `LimitOffsetPagination` with `PAGE_SIZE = 20`, but **no view uses it**: every
paginated view constructs a `PageNumberPagination` explicitly. See
[API Response Conventions](../architecture/api-conventions.md#pagination-classes).

## Related pages

- [API Response Conventions](../architecture/api-conventions.md) — the envelope, its exceptions, and the error shapes.
- [Identity and Authorization](../architecture/identity-and-authorization.md#permission-matrix) — the auth model and the not-enforced list.
- [Data Model](../architecture/data-model.md) — identifiers (`pk` vs `tmdb_id`) each route expects.
