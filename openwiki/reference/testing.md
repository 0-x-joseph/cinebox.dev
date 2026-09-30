---
type: testing-reference
title: Testing Reference - Suites, Layers, Gaps and Narrowest Proofs
description: How to run the 188-test Django suite, what layer each module actually proves, the environment prerequisites, the intent-versus-implementation caveat, and the smallest command that proves a given change.
tags: [testing, reference, validation, django-test, coverage-gaps]
---

# Testing Reference — Suites, Layers, Gaps and Narrowest Proofs

The project uses **Django's own test runner**, not pytest. There is no `pytest.ini`, `conftest.py`, or `tox.ini`.
Every app ships a single `tests.py` containing `Test`/`APITestCase` classes.

```bash
cd backend
poetry run python manage.py test                       # 188 tests, ~45 s, OK
poetry run python manage.py test <app>                 # one app
poetry run python manage.py test <app>.<module>.<Class>[.<method>]
```

The suite uses SQLite's default in-memory test database, so running it never touches `backend/db.sqlite3`.

## There is no CI gate

The only workflow in the repository is `.github/workflows/openwiki-update.yml`,
which regenerates this wiki on a schedule and opens a pull request. **No job runs the test suite**, and there is no lint,
type-check, or `makemigrations --check` job either. Running tests is entirely a developer action, so treat any statement
in this wiki about "what the tests guarantee" as a statement about what *would* be checked, not what *is* checked on every
change.

One consequence worth knowing: `poetry run python manage.py makemigrations --check --dry-run` currently **reports pending
work** — `social/migrations/0003_alter_follow_follower_alter_follow_following.py` — because
`backend/social/models.py` declares `related_name="following_relations"` /
`"follower_relations"` while `backend/social/migrations/0002_…`
changed them to `"following"` / `"follower"`. `related_name` is not a column, so this is migration-*state* drift only: the
database needs no change, but the check fails and the reverse accessors at runtime are the model's `*_relations` names.

## Environment prerequisites

`backend/core/settings.py` resolves `SECRET_KEY`, `ALLOWED_HOSTS`, `TMDB_API_KEY`, and `TMDB_BASE_URL` **without defaults**
at import time, so any of them missing raises `ImproperlyConfigured` before a single test runs. They come from
`backend/.env` (git-ignored, read by `environ.Env.read_env`) or from real environment variables, which take precedence.

`backend/.env` is not tracked and must not be committed; `backend/.env.example` is the tracked template. Because
`read_env` does not override variables already present in the environment, you can point a run at different values
inline:

```bash
cd backend
ALLOWED_HOSTS=example.com DEBUG=False poetry run python manage.py test users.tests.MeAPITests   # verified: 6 tests, OK
```

That command is also the evidence that **the suite does not require `testserver` in `ALLOWED_HOSTS`**: Django's
`setup_test_environment` appends `"testserver"` to `ALLOWED_HOSTS` for every test run, so the host is always allowed
regardless of configuration. `DEBUG` matters for one thing only in tests: `SIMPLE_JWT` access-token lifetime (30 min vs
5 min), which no test asserts.

## Suite map

| Module | Tests | Layer / what it proves |
|---|---|---|
| `core` | 24 | **Renderer and response helpers only.** The only tests that assert the rendered envelope (`success`, `status_code`, `message`, `data`, `errors`, `meta`) and the pagination-hoisting and custom-`meta`-merge rules; plus `success_response`/`error_response` construction and two renderer/helper integration cases. Also includes the `request_id` header/generation cases. |
| `users` | 35 | HTTP layer via `APIClient`: registration, all three SimpleJWT views, logout blacklisting proven through a later refresh failing, the full reset-token flow, `me` GET/PATCH including read-only-field rejection, and public-profile visibility (found, private `204`, missing `404`, unauthenticated `401`). Asserts unrendered `response.data`. |
| `media` | 39 | Four layers in one file: mapper unit tests (`map_movie`, `map_tv`, `map_search_item` including the unknown-type → `None` case), client tests with `requests.get` patched (URL construction, default params, `page` inclusion, param merging, `raise_for_status` propagation), service tests against a hand-written `FakeClient` that records calls, and view tests with `views.TMDBClient` patched. Proves cache-on-first-fetch by asserting `_get` is called once across two requests. |
| `reviews` | 19 | HTTP layer: create/duplicate/create-unauthenticated, both list endpoints and their ordering, detail GET/PATCH/DELETE with ownership `403`s, invalid-data `400`, the serializer's nested `user` dict, and the unique constraint enforced by the model. |
| `social` | 31 | HTTP layer plus the denormalised counters: toggle follow/unfollow/idempotence, self-follow `500`, unknown user `404`, the activity row written by each toggle, list pagination at 20 with `count`, `created_at` presence, count endpoints before/after follow and unfollow, and multi-user counter consistency. |
| `activity` | 2 | **Service layer only.** `log_with_req` builds `context` from the request, stores the session key, attaches the authenticated user, and stores `None` for an anonymous user. Built with `APIRequestFactory` + `SessionMiddleware` because the service needs a real session. |
| `notifications` | 17 | Specified behaviour rather than current behaviour — see the caveat below. Service-level `notify` contract plus HTTP layer for both endpoints. |
| `ai_gateway` | 21 | Model defaults, mapper table, serializer validation rules, the `post_save` enqueue (including that an update does not re-enqueue), and Celery tasks executed eagerly with `bulk_forward_interactions` patched, asserting both the outbound payload and the row state afterwards. |

### The envelope is only covered by `core`

Every app suite asserts `response.data`, which is the data **before** `StandardJSONRenderer` runs. So a change to the
renderer is proven only by `core/tests.py`, and a change to an endpoint's *payload* is proven without any statement about
the envelope. If you alter the renderer, run `core`; if you alter the renderer *and* an endpoint, remember that no test
covers their interaction.

## Testing patterns to reuse

- **Patch at the view module, not the class.** `media` view tests do `patch.object(views, "TMDBClient")` and drive the
  stub's `_get`. Patching `media.clients.TMDBClient` would not affect the view, because
  `backend/media/views.py` imported the name into its own namespace.
- **Module-level settings capture cannot be overridden.** `backend/media/clients.py`
  binds `BASE_URL = settings.TMDB_BASE_URL` and `API_KEY = settings.TMDB_API_KEY` at import, so `override_settings` has no
  effect on the client. Use the `FakeClient` pattern from `media/tests.py`
  (`_get(endpoint, params=None)` recording `self.calls`) or patch `requests.get`.
- **`FakeClient(payload, responses=[...])`** returns queued responses in order and then repeats the payload — that is how
  `get_genres` (two upstream calls) is tested.
- **Celery tasks run eagerly in tests** via
  `@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)`, and are invoked as
  `task.run(...)` rather than `.delay(...)`, with `ai_gateway.tasks.bulk_forward_interactions` patched. Copy this shape
  for new tasks. `drain_outbox` is verified by patching `deliver_user_batch.delay` and asserting the per-user call groups.
- **Auth in tests** is `AccessToken.for_user(user)` with `client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")`;
  `users/tests.py` wraps this in an `APIAuthMixin`, and `social`/`notifications` use equivalent local helpers.
- **Direct model writes are used to set up state that the API cannot produce**, such as forcing an older `timestamp` with
  `Notification.objects.filter(pk=…).update(...)` to prove ordering.

## Read this file differently: `notifications/tests.py`

`backend/notifications/tests.py` opens with a docstring that says its tests
"describe the *intended* behavior of the app, not its current implementation" and that "any failure of these tests against
the current code points to a bug". It is a specification written ahead of the implementation:

- `NotifyServiceTests` and `ToggleReadAPITests` pass against today's code.
- `NotificationModelTests.test_get_target_url_points_at_the_target` is **commented out** — the assertion (that the URL
  contains the actor's username) does not hold, because `get_target_url` hardcodes the host and points at the recipient.
- The entire app has no producer: `notify` is never called by any other app, which no test asserts because the tests
  exercise `notify` directly.

When a test in this file fails, read the docstring before changing the test.

## Untested surface

Be explicit about this when reasoning about confidence:

- **The `ai_gateway` HTTP views have no tests at all** — neither `ai_chat_relay` (SSE relay, upstream status unchecked) nor
  `ai_proxy_view` (method/path/body pass-through, the four-prefix identity allowlist, the `502` path).
- **No admin tests** despite four registrations and a deliberately read-only `ActivityAdmin`.
- **`core.exceptions.custom_exception_handler`** is not directly tested; its behaviour is only observed indirectly where a
  view returns `500`.
- **No test renders a real endpoint through the renderer**, so envelope integration (renderer + pagination + endpoint) is
  unverified.
- **`ActivityQuerySet` helpers** (`for_user`, `for_event`, `since`, `recent`) have no tests.
- **Failure paths are mostly uncovered**: non-numeric path/body values that produce `500`s
  (`social/toggle-follow/abc/`, `reviews/` with a non-numeric `media`, `notifications/toggle-read/` with a non-numeric
  `id`), the media view's `500`-on-sparse-TMDB-payload path, and the `sparse payload → ValidationError` transition from
  mapper to serializer.
- **Avatar upload** is never exercised, and the notifications app's dead `else` branch in `get_notifications` is not
  distinguishable by any test.

## Narrowest proof per change area

| Change area | Narrowest command |
|---|---|
| Response envelope, pagination hoisting, `meta` merging | `poetry run python manage.py test core` |
| Any auth, token, reset, or profile endpoint | `poetry run python manage.py test users` |
| TMDB client params, mapping, caching, search/discover envelopes | `poetry run python manage.py test media` |
| Review CRUD, ownership, rating validation, review pagination | `poetry run python manage.py test reviews` |
| Follow/unfollow, follower lists, denormalised counters | `poetry run python manage.py test social` |
| `log_with_req` context/session/user capture | `poetry run python manage.py test activity` |
| Notification records, list, read toggle | `poetry run python manage.py test notifications` |
| Activity → outbox mapping, validation, delivery, drain grouping | `poetry run python manage.py test ai_gateway` |
| Celery settings, beat schedule, broker keys | `poetry run python manage.py test ai_gateway.tests.TaskTests` plus a manual worker start |
| Migrations or model constraints | `poetry run python manage.py makemigrations --check --dry-run` (currently non-zero for `social`) |
| OpenAPI surface after adding a route, serializer, or view | `poetry run python manage.py spectacular --validate --file /tmp/schema.yaml` — exits `0` and writes 32 paths, but logs 47 errors / 9 unique views for the undescribed `social`, `notifications`, and `ai_gateway` function views. It is not a test and gates nothing; use it to see whether a route reached the schema at all. |
| Anything spanning apps | `poetry run python manage.py test` (full suite, ~45 s) |

`social`, `reviews`, and `notifications` are the slowest suites per test because each creates users through the password
hasher; `media`, `core`, and `ai_gateway` are fast. Prefer the narrowest suite when iterating, and the full suite before
finishing.

## Related pages

- [Operations](../reference/operations.md) — what is not observable or recoverable at runtime.
- [API Response Conventions](../architecture/api-conventions.md) — the contract `core/tests.py` pins.
- [Configuration and Runtime](../architecture/configuration-and-runtime.md) — the settings the test run depends on.
