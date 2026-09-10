---
type: architecture-overview
title: Backend Architecture Overview
description: Runtime topology, layering, and app boundaries of the single Django 6 + DRF backend under backend/, including its request path, installed apps, and cross-app import edges.
tags: [architecture, django, drf, topology, backend]
---

# Backend Architecture Overview

The repository's working tree (branch `backend`) contains exactly one deployable service: a Django 6 + Django REST
Framework project rooted at `backend/`. Its own README calls it the "Planet Movie Recommendation
Platform API"; the counterpart AI service, which is not in this branch, brands the product "CineSphere" (`git show
origin/main:apps/ai/README.md` opens with `# CineSphere AI Service`, and the name recurs in `apps/ai/.env.example`,
`apps/ai/Makefile`, `apps/ai/app/core/config.py`, and `apps/ai/app/api/routes/chat.py`). The service owns user
identity, a locally cached TMDB media catalog, reviews, a follow graph, an append-only activity log, notifications, and a
gateway to an external AI service.

Everything below is derived from source under `backend/`. The AI service itself is **not** in this branch — see
[AI Service Contract](../integrations/ai-service-contract.md) for the provenance-labelled boundary description.

## Layering and request path

```mermaid
flowchart TD
    Client["Client"] --> Root["core/urls.py versioned root"]
    Root --> Users["users: auth and profile"]
    Root --> Media["media: TMDB catalog"]
    Root --> Reviews["reviews"]
    Root --> Social["social: follow graph"]
    Root --> Notifications["notifications"]
    Root --> AIGW["ai_gateway: proxy and outbox"]
    Root --> Schema["drf-spectacular schema, swagger, redoc"]

    Users --> LogSvc["activity.services.log_with_req"]
    Media --> LogSvc
    Reviews --> LogSvc
    Social --> LogSvc
    LogSvc --> ActModel["Activity row"]
    ActModel --> Outbox["ai_gateway signal creates Interaction row"]
    Outbox --> Beat["Celery beat drain_outbox every 10s"]
    Beat --> AISvc["FastAPI AI service via httpx and X-Internal-Auth"]

    Media --> TMDB["TMDB API"]
    Users --> ORM["Django ORM models"]
    Reviews --> ORM
    Social --> ORM
    Notifications --> ORM
    ActModel --> ORM
```

Request routing, activity logging, and the outbox hand-off for the backend's seven apps.

Each request enters through `core/urls.py`, is dispatched to a **function-based view** decorated with
`@api_view` and `@extend_schema`, and either queries models directly (small apps) or goes through a thin service layer
(`media`, `social`, `activity`, `notifications`, `ai_gateway`). Responses are `rest_framework.response.Response`
objects that the globally configured `core.renderers.StandardJSONRenderer` rewrites into a fixed envelope — see
[API Response Conventions](../architecture/api-conventions.md).

## Installed apps and ownership

`core/settings.py` `INSTALLED_APPS` lists the seven project apps after the Django/DRF/JWT/spectacular base:

| App | Package | Owns | Reference page |
|---|---|---|---|
| `users` | `backend/users` | `User(AbstractUser)`, registration, JWT login/refresh/verify/logout, password reset, profile read/update, public profile | [users](../apps/users.md) |
| `media` | `backend/media` | `Media` model, TMDB client/mappers, cache-on-first-fetch, search/discover/trending/genres | [media](../apps/media.md) |
| `reviews` | `backend/reviews` | `Review` model, per-media and per-user listings, author-only edit/delete | [reviews](../apps/reviews.md) |
| `social` | `backend/social` | `Follow` model, toggle-follow endpoints, follower/following lists and counters | [social](../apps/social.md) |
| `activity` | `backend/activity` | `Activity` model, `EventType` enum, `log_with_req` request-context logger, read-only admin | [activity](../apps/activity.md) |
| `notifications` | `backend/notifications` | `Notification` model with generic target, `notify()` service, list/toggle-read endpoints | [notifications](../apps/notifications.md) |
| `ai_gateway` | `backend/ai_gateway` | `Interaction` outbox, Celery delivery tasks, internal token minting, AI chat SSE relay and catch-all proxy | [ai-gateway](../apps/ai-gateway.md) |

Two app configs run startup hooks through `ready()`:

- `social/apps.py` imports `social.signals`, which registers the counter-maintenance receivers.
- `ai_gateway/apps.py` imports `ai_gateway.signals`, which registers the `Activity` → `Interaction` outbox bridge.

Importing a module merely to register a receiver is the extension seam for both; if the `ready()` import is removed the
feature silently stops working while all direct unit tests still pass, because those tests import the module themselves.

## Cross-app import edges

The edges below are the complete set of project-app imports found in source. They matter because they define the
coupling you must respect when changing a model or a serializer.

| From | To | Evidence |
|---|---|---|
| `users` | `activity` | `users/views/auth.py` imports `EventType` and `log_with_req` |
| `media` | `activity` | `media/views.py` imports `EventType` and `log_with_req` |
| `reviews` | `media`, `activity` | `reviews/models.py` foreign key to `Media`; `reviews/views.py` imports the activity logger |
| `social` | `users`, `activity` | `social/serializers.py` imports `UserPublicSerializer`; `social/views.py` imports activity helpers |
| `notifications` | `activity` (choices only), `django.contrib.contenttypes` | `notifications/models.py` reuses `EventType` and defines a `GenericForeignKey`; there is **no** `notifications` → `reviews` or → `social` import |
| `ai_gateway` | `activity`, `media` | `ai_gateway/signals.py` listens to `Activity`; `ai_gateway/mappers.py` imports `Media` to resolve a review's `tmdb_id` |

Notable consequences:

- `activity.choices.EventType` is the shared vocabulary for both the analytics log and notifications, so adding an event
  type changes two apps' contracts at once.
- `ai_gateway` depends on `media` only to translate a review's media primary key into a TMDB identity; deleting the
  `Media` row before a review-derived interaction is enqueued makes that event unmappable and it is dropped.
- Nothing imports `ai_gateway`; it is a pure sink (signals + Celery) plus its own HTTP surface.

## Authentication posture

`REST_FRAMEWORK` in `core/settings.py` sets a JWT authentication class, a schema class, the project renderer, the custom
exception handler, and a default pagination class — but **no** `DEFAULT_PERMISSION_CLASSES`. DRF therefore defaults to
`AllowAny`, and every protected endpoint opts in explicitly:

- Protected by `@permission_classes([IsAuthenticated])`: all of `social`, all of `notifications`, `auth/logout/`,
  `users/me/`, `users/<username>/`, review create, and review detail.
- Public: every `media` endpoint, the two review listing endpoints, register, the three SimpleJWT views,
  forgot-password, reset-password, and `ai_gateway`'s proxy view for non-identity paths.

The default `LimitOffsetPagination` class is never actually used, because every paginating view instantiates
`PageNumberPagination` itself. See [API Response Conventions](../architecture/api-conventions.md) for what that means
for response shapes, and [Identity and Authorization](../architecture/identity-and-authorization.md) for the full
permission matrix and the boundaries that are not enforced.

## Project layout notes

- `users/views/` has **no** `__init__.py` (it works as an implicit namespace package); `users/urls.py` imports
  `.views.auth` and `.views.profile` directly.
- `backend/media/` is the `media` Django app package (TMDB catalog code), **not** a conventional upload directory. Because
  settings define no `MEDIA_ROOT`/`MEDIA_URL`, `User.avatar`'s `upload_to="avatars/"` resolves against Django's empty
  default root and no route serves the files — see [users](../apps/users.md#avatar-and-file-storage).
- `backend/db.sqlite3` is present locally but listed in `backend/.gitignore`.
- `core/__init__.py` exports the Celery app (`from .celery import app as celery_app`) so `shared_task` decorators bind
  when Django starts.
- Tooling-supplied directories at the repository root — `skills/` and `conversation_history/` — are not part of the
  service. The transcript under `conversation_history/` documents an unrelated project and mentions none of this
  repository's symbols.

## Related pages

- [API Response Conventions](../architecture/api-conventions.md) — the envelope every endpoint inherits.
- [Identity and Authorization](../architecture/identity-and-authorization.md) — token planes and the permission matrix.
- [Data Model](../architecture/data-model.md) — all seven models, constraints, indexes.
- [Configuration and Runtime](../architecture/configuration-and-runtime.md) — settings, env, Celery, entrypoints.
- [AI Interaction Delivery](../workflows/ai-interaction-delivery.md) — the cross-system pipeline at a glance.
