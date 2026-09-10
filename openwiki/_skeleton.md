# Wiki skeleton — ft_transcendence (working tree = branch `backend`)

Repo brief: 18-byte root `README.md`, `AGENTS.md`/`CLAUDE.md` (OpenWiki bootstrap text),
`.github/workflows/openwiki-update.yml` (doc regeneration only — no test job), and `backend/` — a single Django 6 +
DRF service (README title: "Planet Movie Recommendation Platform API"). 5,782 tracked lines of Python, `core` + 7 apps,
188 tests currently passing (`venv/bin/python manage.py test`, ~44s).

## Inventory (evidence-grounded)

- **Composition root**: `backend/core/{settings,urls,__init__,asgi,wsgi,celery,renderers,responses,exceptions,tests}.py`
- **Apps**: `users`, `media`, `reviews`, `social`, `activity`, `notifications`, `ai_gateway` (7) + the `core` package
- **Models**: `User(AbstractUser)`, `Media`, `Review`, `Follow`, `Activity`, `Notification`, `Interaction`
- **Runtime entrypoints**: `manage.py`, `core.asgi:application`, `core.wsgi:application`, `core.celery:app`
- **Cross-service boundary**: `ai_gateway` → external FastAPI AI service (`AI_SERVICE_URL`), whose source is absent from
  this branch and lives under `apps/ai` on `origin/main`; the shared `AI_SERVICE_SECRET` / `X-Internal-Auth` HS256 contract
- **Operational config**: `backend/.env.example` (placeholders only), Redis as Celery broker, Celery beat
  `drain-ai-outbox` every 10s, sqlite DB hardcoded in `settings.py` (Postgres block commented out)
- **Design docs**: `backend/docs/ai-data-delivery.mmd` + `-sequence.mmd` (aspirational; diverge from the implementation —
  no `InteractionOutbox` class, no `sync_ai_interactions` backfill command, no dead-letter queue)
- **Not repository content**: `/skills` and `/conversation_history` are tooling-supplied directories; the transcript in
  `conversation_history/` is from an unrelated project (`/home/joseph/Documents/igudar/platform`) and mentions none of
  this repo's symbols — excluded as evidence

## Critic ledger — prior requests and resolutions

| ID | Request (abbreviated) | Resolution in this skeleton |
|---|---|---|
| RQ-01 | Configuration page must cover dependency-manifest drift, `CELERY_RESULT_BACKEND` key aliasing, variable reconciliation across `settings.py`/`.env`/`.env.example`/README, authoritative entrypoint + absent deployment surface, root layout note | `architecture/configuration-and-runtime.md` scope expanded with five labelled subsections: (a) manifest vs installed drift, (b) Celery key aliasing + where the broker/beat values really come from, (c) variable-by-variable reconciliation table marking `DB_*` unused, (d) entrypoint/deployment reality, (e) repo-root layout. Quickstart bootstrap points at it. **Correction applied:** verified by running `ALLOWED_HOSTS=example.com DEBUG=False manage.py test users.tests.MeAPITests` → 6 tests pass, so the suite does *not* require `testserver` in `ALLOWED_HOSTS` (Django appends it in `setup_test_environment`); the page states this with the command used. |
| RQ-02 | Envelope applicability boundary + the two incompatible `meta.pagination` shapes | `architecture/api-conventions.md` gains "scope of the envelope" (admin HTML, schema/swagger/redoc, `ai/chat/` SSE passthrough, `ai/<path>` proxy with verbatim upstream status/content-type and non-enveloped `{"detail"}` 401/502) and a side-by-side `meta.pagination` shape table (DRF `PageNumberPagination` true counts + absolute URLs vs TMDB passthrough `count == total_pages` with integer `next`/`previous`, and absent for `trending`). `reference/endpoints.md` gains an envelope column. |
| RQ-03 | No canonical home for identity/authorization | New page `architecture/identity-and-authorization.md`: the three identity planes (DRF JWT access/refresh, custom password-reset `AccessToken`, internal `X-Internal-Auth` token) with lifetimes, verification points and revocation gaps; the permission matrix per endpoint family; an explicit "not enforced" list (`is_private` honoured only in `GET /users/<username>/`, no presence/privacy gating on follow lists, review lists, review detail; proxy identity allowlist of four prefixes; anonymous forwarding). Cross-linked from `workflows/authentication-lifecycle.md`, `apps/users.md`, `apps/social.md`, `apps/reviews.md`, `apps/ai-gateway.md`. |
| RQ-04 | Delivery guarantees mis-stated; missing transaction boundary, silent drops, duplicate window, no operator surface | `workflows/ai-interaction-delivery.md` and `apps/ai-gateway.md` now document: two separate autocommit writes with an unrecoverable gap and no replay command; silent drop on unmapped/invalid events and on `REVIEWED` with missing `media`/`rating`; at-least-once per-user batch with a re-send window after upstream success (mark-delivered happens after the HTTP call); `attempts` saturation at `MAX_ATTEMPTS=5` as a terminal state with no DLQ/alert/admin; `forward_interaction` as dead code; and that only `view` and `rate` actions are ever produced on this branch. The `docs/*.mmd` fidelity table keeps the design-vs-implementation argument. |
| RQ-05 | Operational/data-lifecycle concerns unowned | New page `reference/operations.md`: `Activity` growth + stored request PII (`ip`, `user_agent`, `referrer`, `path`, session key) with no retention/anonymization task; write-once `Media` cache with no refresh path; the complete Django-admin inventory (media, social, activity, reviews registered; no admin for `User`, `Notification`, `Interaction`) plus the `ActivityAdmin` search-key mismatch (`properties__movie_id` vs the `tmdb_id`/`media_type` actually written) and the read-only add/delete guards; how an operator would currently inspect or unstick saturated outbox rows (there is no path); missing `LOGGING` config for Celery worker output. Cross-linked from quickstart, activity, ai-gateway, configuration. |
| RQ-06 | Testing page missing CI-gate status, env prerequisites, layer coverage, intent-vs-implementation suites | `reference/testing.md` gains: explicit "no CI gate, run locally" note; env prerequisites (verified: `DEBUG`/`ALLOWED_HOSTS` do not need `testserver`; required-at-import settings; sqlite test DB); a per-module "what layer does this prove" column (app suites assert pre-render `response.data`; the envelope is exercised only by `core/tests.py`; `media/clients.py` captures TMDB settings at import so `override_settings` cannot retarget it); and the "results may describe intended behavior" caveat for `notifications/tests.py` incl. its disabled `get_target_url` assertion. |
| RQ-07 | AI contract page asserts branch-absent specifics | `integrations/ai-service-contract.md` restructured into two provenance-labelled halves: "verified in this working tree" (routes called/proxied, payload shapes, token construction, config keys, `:8001` default) and "claimed from `origin/main` `apps/ai`" with the exact command used (`git show origin/main:<path>`) returning that file's content, plus an explicit statement that the AI service is absent from this branch and nothing on the page is locally executable. Every AI-side symbol name is attributed to that command, and file-path/symbol claims are limited to files that command actually printed. |
| RQ-08 | Overview edge list wrong; avatar/file-storage contract unowned | `architecture/overview.md` replaces the planned chain with the enumerated import edges from source (users→activity; media→activity; reviews→media+activity; social→users+activity; notifications→`activity.choices`+contenttypes, *no* reviews edge; ai_gateway→activity+media) and fixes header/inventory app arithmetic. `apps/users.md` gains an avatar/file-storage subsection: writable via `PATCH /users/me/`, no `MEDIA_ROOT`/`MEDIA_URL` and no serve route so uploads are not addressable through this service, relative `avatar` URLs because no serializer receives request context, and the docstring/serializer disagreement on read-only fields (`email` and `avatar` are in fact writable). |

## Pages

### /openwiki/quickstart.md
Entrypoint. What the repository is (one Django/DRF backend serving auth, a TMDB-backed media catalog, reviews, a follow
graph, an activity log, notifications, and an AI-service gateway). High-level map linking every page. Compact
task-routing table: change intent → page → source entrypoints/symbols → focused tests → narrowest validation command.
Global validation (`venv/bin/python manage.py test`, per-app/per-class invocation), bootstrap (`cp .env.example .env`,
required keys, `migrate`, `runserver`, `uvicorn core.asgi:application`). Explicit scope boundaries (backend-only working
tree; AI service on `origin/main`; tooling dirs). Backlog section recording deferrals with source anchors and reasons.

### /openwiki/architecture/overview.md
Topology and layering: request → `core/urls.py` versioned root → app `urls.py` → function views → services/mappers →
models → `StandardJSONRenderer` envelope. App responsibility table; the enumerated import edges (RQ-08); `INSTALLED_APPS`
order and app-config `ready()` hooks (`social.signals`, `ai_gateway.signals`); namespace-package note for `users/views/`
(no `__init__.py`); default-permission posture (no `DEFAULT_PERMISSION_CLASSES`). Mermaid `flowchart` of the runtime
topology. Links to api-conventions, identity-and-authorization, data-model, configuration-and-runtime and every app page.
Scope boundary note about `apps/ai`.

### /openwiki/architecture/api-conventions.md
`core/renderers.py::StandardJSONRenderer` envelope (`success`, `status_code`, `message`, `data`, `errors`, `meta`),
pagination unwrapping, custom `meta` merge, `request_id` from `HTTP_X_Request_Id`, `api_version`, timestamp.
**Scope of the envelope** (RQ-02) and the **two `meta.pagination` shapes** side by side (RQ-02).
`core/responses.py::success_response`/`error_response` and the `X-Message` header.
`core/exceptions.py::custom_exception_handler` non-dict wrapping and 500 fallback. drf-spectacular schema/docs/redoc.
Pagination-class split (global `LimitOffsetPagination` never used by a view vs explicit `PageNumberPagination(20)`).
Mermaid `sequenceDiagram` of the render path. Tests: `core/tests.py` classes and what each asserts.

### /openwiki/architecture/identity-and-authorization.md  (RQ-03)
The three identity planes and their boundaries. Plane 1: DRF SimpleJWT access/refresh (`SIMPLE_JWT` lifetimes keyed on
`DEBUG`, `token_blacklist` installed, `ROTATE_REFRESH_TOKENS`/`BLACKLIST_AFTER_ROTATION` off, logout blacklists refresh
only so a live access token survives). Plane 2: the custom password-reset `AccessToken` (10-minute lifetime,
`type="password_reset"`, verified in `reset_password`, never single-use, not invalidated on password change).
Plane 3: the 60-second internal `X-Internal-Auth` HS256 token. Permission matrix per endpoint family
(AllowAny media/review-read, `IsAuthenticated`, in-view ownership checks, internal-token-only). Explicit
"not enforced" list: `is_private` honoured only in `GET /users/<username>/` while follow lists, review lists and review
detail expose private accounts to any authenticated caller; the proxy's four identity-required prefixes and its
anonymous-forwarding path. Mermaid `flowchart` of which gate applies to a request.

### /openwiki/architecture/configuration-and-runtime.md
`core/settings.py` in full (RQ-01): (a) dependency-manifest drift — `requirements.txt` lists neither `celery` nor `redis`
though `core/celery.py` imports Celery and settings configure a broker, while the local `venv` has celery 5.6.3,
kombu, redis installed, so `pip install -r requirements.txt` is not sufficient for the worker; (b) Celery wiring and the
`CELERY_RESULT_BACKEND = env.str("CELERY_BROKER_URL", ...)` key aliasing, the beat entry `drain-ai-outbox` at 10s, and
where the broker value actually comes from; (c) variable-by-variable reconciliation of `settings.py`, `.env.example` and
the README, marking `DB_*` as unused (sqlite hardcoded) and the `DB_PASSWD`/`DB_PASSWORD` divergence; (d) entrypoints —
`WSGI_APPLICATION` is set, no `ASGI_APPLICATION` exists although `core/asgi.py` is the README-recommended runner, no
Dockerfile/compose in the tree despite the README's Docker and Postgres sections, and the verified test-env behaviour
(`ALLOWED_HOSTS`/`DEBUG` need not list `testserver`); (e) repo-root layout note for `AGENTS.md`/`CLAUDE.md`,
`.github/workflows/openwiki-update.yml`, `openwiki/`, and the tooling-supplied `skills/`+`conversation_history/`
directories. `core/__init__.py` celery-app export, `core/celery.py` autodiscovery, ASGI/WSGI modules, `manage.py`.

### /openwiki/architecture/data-model.md
`erDiagram` across all 7 models with keys, nullability and relationships; per-model constraint/index catalogue
(`Media` unique `(tmdb_id, media_type)`, `Review` unique `(user, media)`, `Follow` unique `(follower, following)`,
`Activity`/`Notification`/`Interaction` indexes); denormalized `User` counters; `Interaction.user_id` as a string, not an
FK (deliberate decoupling); `Notification` generic FK limited to the `social`/`users` content types; per-app migration
history including `activity/0003` field renames and `media/0001 → 0002` unique-constraint change. State the invariant each
constraint buys and which test proves it. Cross-link the avatar storage gap to `apps/users.md`.

### /openwiki/apps/users.md
`User` model fields, which are client-writable, and the avatar/file-storage subsection (RQ-08). `users/serializers.py`
(`UserRegisterSerializer` custom `create` with `set_password`, `LogoutSerializer`, `ForgotPasswordSerializer`,
`ResetPasswordSerializer`, `UserPublicSerializer`, `UserMeSerializer` + read-only list and the docstring disagreement about
`email`). Endpoints in `users/views/auth.py` (`register`, `logout`, `forgot_password`, `reset_password`,
`create_reset_token`) and `users/views/profile.py` (`me` GET/PATCH, `get_user` 204-on-private). `users/urls.py` route
table. Focused tests in `users/tests.py` (`RegisterAPITests`, `TokenAPITests`, `LogoutAPITests`,
`PasswordResetAPITests`, `MeAPITests`, `UserRetrievalAPITests`) and the invariants they prove. Links to
identity-and-authorization and the auth lifecycle.

### /openwiki/apps/media.md
The TMDB integration and cache-on-first-fetch design. `media/clients.py::TMDBClient._get` (URL/param assembly, `page > 0`
rule, `raise_for_status`, module-level `BASE_URL`/`API_KEY` captured at import), `media/mappers.py` (`_image_url`,
`map_movie`, `map_tv`, `map_search_item` returning `None` for unmapped types), `media/services.py`
(`get_or_create_movie`, `get_or_create_tv`, `search_movies`, `search_tv`, `search_multi`, `trending` validation,
`discover_movies`, `discover_tv`, `get_genres`), `media/views.py` (9 endpoints, the swallowing `except` → 500s, the
`trending` ValueError → 400), `media/serializers.py`, `media/models.py` + unique constraint. Document TMDB passthrough
query params overriding the path `query`, the missing-poster/overview validation-failure path, and public (unauthenticated)
exposure. Mermaid `sequenceDiagram` for cache-miss then cache-hit. Tests in `media/tests.py`.

### /openwiki/apps/reviews.md
`Review` model and its unique constraint/indexes. `ReviewWriteSerializer` vs `ReviewSerializer`
(`SerializerMethodField` user projection, relative avatar URL) vs `ReviewPageSerializer`. `reviews/views.py`:
`create_review` (raw-`media` duplicate pre-check and its failure mode on non-integer input), `list_reviews` by `tmdb_id`,
`list_user_reviews`, `review_detail` GET/PATCH/DELETE with author-only 403, `PageNumberPagination(page_size=20)`,
newest-first. `reviews/urls.py`. Activity events emitted (`REVIEWED`, `EDIT_REVIEW`, `DELETE_REVIEW`) and how the
payload (`media` pk + 1-5 `rating`) becomes an AI `rate` interaction. Tests in `reviews/tests.py`.

### /openwiki/apps/social.md
`Follow` model with `clean()`/`save()` self-follow guard. `social/signals.py` counter maintenance with `F()` expressions
wired by `SocialConfig.ready()`. `social/services.py` (`follow_user`, `unfollow_user`, `is_following`, `get_following`,
`get_followers` with `select_related`, `get_*_count` reading the denormalized column). `social/views.py` `toggle_follow`
(idempotent toggle; 500 on self-follow because `full_clean` raises inside the try), `following_list`, `follower_list`,
`followers_count`, `following_count` with per-view `PageNumberPagination`. `social/urls.py` incl. the misspelled
`follwers-count` route name that tests depend on. Tests in `social/tests.py` (counter consistency, pagination,
idempotence). Note the absent `notify()` call. Mermaid `sequenceDiagram` for follow/unfollow.

### /openwiki/apps/activity.md
`Activity` model (nullable `user`, `session`, `properties`/`context` JSON, indexed `timestamp`), the `EventType`
catalogue grouped by domain and annotated with which events production code actually emits today versus
declared-but-unused ones, `ActivityQuerySet` (`for_user`, `for_event`, `since`, `recent`) used as manager,
`activity/services.py::log_with_req` (request context capture, anonymous handling), the caller table across
users/social/reviews/media views, and the `{"..."}.update(...)` bug that silently drops search properties in two media
views. `activity/admin.py` read-only admin. Tests in `activity/tests.py`. Links to operations (retention/PII) and the AI
delivery workflow.

### /openwiki/apps/notifications.md
`Notification` model (generic foreign-key target, `limit_choices_to`, per-recipient indexes, hardcoded `get_target_url`
host). `notifications/services.py::notify` contract and the fact that **no production path calls it** — follow and review
flows create no notifications, so the feature is exercised only by tests. `notifications/serializers.py` projection
(`actor_username`, `event_type_label`, `target_url`). `notifications/views.py` `get_notifications` (ownership 401, 404,
`PageNumberPagination`) and `toggle_read` (toggle semantics, ownership 401, 404, 400). `notifications/urls.py`. Tests in
`notifications/tests.py`, including its docstring declaring the tests describe intended behaviour.

### /openwiki/apps/ai-gateway.md
`ai_gateway/models.py::Interaction` (string `user_id`, `delivered`, `attempts`, index).
`ai_gateway/mappers.py::activity_to_interaction` (`_EVENT_ACTION` table, `REVIEWED` → `rate` with rating ×2, `None` for
anonymous/unmapped/missing `tmdb_id`). `ai_gateway/signals.py` `post_save` on `Activity` creating the outbox row through
`InteractionSerializer`. `ai_gateway/tasks.py::drain_outbox` (beat entry, `BATCH_SIZE=500`, `attempts < MAX_ATTEMPTS`,
grouping by user) and `deliver_user_batch` (`max_retries=5`, `30 * 2**retries` backoff, attempts on failure, delivered on
success). `ai_gateway/client.py` (`_headers`, `forward_interaction` dead code, `bulk_forward_interactions` single-user
token constraint). `ai_gateway/token.py::mint_internal_ai_token`. `ai_gateway/views.py` `ai_chat_relay` (SSE passthrough)
and `ai_proxy_view` (universal proxy, identity prefixes, 401/502). `ai_gateway/urls.py` ordering. Delivery guarantees and
failure states per RQ-04. Mermaid `stateDiagram-v2` of the `Interaction` row lifecycle. Tests in `ai_gateway/tests.py`.

### /openwiki/workflows/authentication-lifecycle.md
End-to-end identity flow across `users` + `rest_framework_simplejwt` + `token_blacklist` + settings: obtain/refresh/verify
(library views reachable only through `users/urls.py`), lifetimes by `DEBUG`, logout blacklisting and what it does not
revoke, the custom reset token (10-min `AccessToken` with `type="password_reset"`, issued in the `forgot_password`
response body with the in-code warning that it must be emailed), and reset verification. Mermaid `sequenceDiagram` for
login→refresh→logout and a `flowchart` for the reset flow. Failure modes (401 envelope shape, blacklisted refresh,
unknown-email response). Focused tests. Delegates authorization policy to identity-and-authorization.

### /openwiki/workflows/ai-interaction-delivery.md
The cross-system pipeline, Mermaid `sequenceDiagram` grounded in `activity` → `ai_gateway` → Celery/Redis → FastAPI:
view logs `Activity` → `post_save` maps to the `Interaction` outbox row → beat `drain-ai-outbox` every 10s → per-user
fan-out → `bulk_forward_interactions` → `POST /ai/data/import?format=json` with a per-user token → mark delivered, or
increment `attempts` and retry with backoff → rows stall at `MAX_ATTEMPTS=5`. Guarantees section per RQ-04 (two autocommit
writes with an unrecoverable gap, no replay/backfill command, silent drops, at-least-once batch semantics with a re-send
window, saturation as a terminal state with no DLQ/alert/admin). Event coverage table (what flows: movie/TV view, review
rating; what does not: search, follow, logout, edit/delete review). Fidelity table comparing
`backend/docs/ai-data-delivery*.mmd` against the implementation. Focused tests and a local validation recipe
(eager-mode tests vs. worker + beat).

### /openwiki/integrations/ai-service-contract.md  (RQ-07)
Two provenance-labelled halves. **Verified in this working tree**: the calls the backend makes
(`ai_gateway/client.py` → `/ai/interactions`, `/ai/data/import?format=json`; `ai_gateway/views.py` → `/ai/chat` SSE and
the `ai/<path>` catch-all proxy), the payload shapes sent, `X-Internal-Auth` construction in `ai_gateway/token.py`,
`AI_SERVICE_URL`/`AI_SERVICE_SECRET` keys and the `http://127.0.0.1:8001` default versus the README's `:8000` examples,
and the identity-required prefix allowlist. **Claimed from `origin/main` `apps/ai`** (not present in this branch; every
statement labelled with the `git show origin/main:<path>` command that produced it): the FastAPI route prefixes, the
HS256 verification path, the mirrored `rating_value` 0-10 rule, and the shared `AI_SERVICE_SECRET`. Explicit statement
that nothing on the page is executable locally and that AI-side module paths/symbols are attributed rather than asserted
as working-tree facts.

### /openwiki/reference/endpoints.md
Complete route table for every URL the service exposes, grouped by prefix, with method, view symbol, auth requirement,
pagination style, **envelope yes/no** (RQ-02), and the models touched. Includes the unauthenticated surface (all media
routes, `list_reviews`, `list_user_reviews`) and the admin/schema/docs routes. Notes route-name typos (`follwers-count`)
and the `list-user-reviews` path lacking a trailing slash, and the catch-all proxy's semantics.

### /openwiki/reference/testing.md
Test strategy: Django test runner (no pytest), `APITestCase`/`APIRequestFactory`, per-suite JWT helpers,
`unittest.mock.patch` seams, `FakeClient`, `override_settings(CELERY_TASK_ALWAYS_EAGER=True)` + `task.run(...)`. Table of
the 8 test modules with classes, behavioral focus, **what layer each proves** (RQ-06), the 188-test baseline and runtime,
how to run a module/class/single test, the narrowest proof per change area, the no-CI-gate note, env prerequisites
(verified: `testserver` need not be in `ALLOWED_HOSTS`; `media/clients.py` captures TMDB settings at import so
`override_settings` cannot retarget it), and the intent-vs-implementation caveat for `notifications/tests.py`.

### /openwiki/reference/operations.md  (RQ-05)
Operational and data-lifecycle ownership: `Activity` unbounded growth and the request PII stored in `context`/`session`
with no retention or anonymization task; write-once `Media` cache with no refresh path and an unused `updated_at`;
the Django-admin inventory (registered: `Media`, `Follow`, `Activity`, `Review`; not registered: `User`, `Notification`,
`Interaction`) plus the `ActivityAdmin` search-key mismatch and read-only guards; the absence of any operator surface for
saturated outbox rows or replay; missing `LOGGING` configuration for Celery worker output; the sqlite-vs-Postgres and
no-container reality repeated as operational consequences. Each item carries a source anchor.

## Cross-page relationship links planned
- quickstart → every page
- overview → api-conventions, identity-and-authorization, data-model, configuration-and-runtime, each app page
- data-model → each page that owns a model; users (avatar storage gap)
- activity → ai-interaction-delivery → ai-gateway → ai-service-contract
- users → authentication-lifecycle → identity-and-authorization → api-conventions (401 envelope shape)
- social → notifications (unwired `notify`), → activity (event emission), → identity-and-authorization (privacy gap)
- reviews → media (FK target), → activity + ai-interaction-delivery (rating → `rate` mapping)
- configuration-and-runtime + ai-gateway + activity → operations (retention, admin, worker logging)
