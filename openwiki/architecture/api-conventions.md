---
type: api-conventions
title: API Response Conventions
description: The StandardJSONRenderer success/error envelope every DRF endpoint inherits, its applicability boundaries, the two incompatible meta.pagination shapes, and the pagination-class split.
tags: [api, response-envelope, pagination, drf, renderer]
---

# API Response Conventions

Every DRF JSON response in this service is rewritten by a single custom renderer, so the envelope is a project-wide
contract rather than a per-view decision. This page is the canonical home for that contract. It is the most
cross-cutting thing in the codebase: a change here changes every endpoint's payload at once.

Owned by `backend/core/renderers.py` (`StandardJSONRenderer`),
`backend/core/responses.py` (`success_response`, `error_response`), and
`backend/core/exceptions.py` (`custom_exception_handler`). Wired in
`core/settings.py` `REST_FRAMEWORK`.

## The envelope

```json
{
  "success": true,
  "status_code": 200,
  "message": "OK",
  "data": { "...": "..." },
  "errors": null,
  "meta": {
    "api_version": "v1",
    "request_id": "a6e26606-019f-4f06-b2ba-bbd39e2a133e",
    "timestamp": "2026-05-16T17:53:33.306896+00:00"
  }
}
```

Rules implemented in `StandardJSONRenderer.render`:

- **Success is derived from status, not from the view.** `success = 200 <= status_code < 300`. On success `data` holds
  the payload and `errors` is `null`; on failure `data` is `null` and `errors` holds the payload. A view cannot opt out.
- `message` is `HTTPStatus(status_code).phrase`, so it is always the canonical HTTP phrase (`"OK"`, `"Created"`,
  `"Not Found"`). It is *not* the caller-supplied `X-Message` header — that is a separate response header set by
  `success_response`/`error_response`.
- `meta.api_version` comes from `settings.API_VERSION` (currently `"v1"`), so bumping `API_VERSION` re-labels the
  envelope and all URLs together.
- `meta.request_id` is *intended* to echo the caller's `X-Request-Id` header and otherwise generate a `uuid4`. **It never
  echoes it.** The lookup is `request.META.get("HTTP_X_Request_Id")`, but Django normalises header names into WSGI `META`
  keys in upper case — an `X-Request-Id: req-abc` request arrives as `HTTP_X_REQUEST_ID`, so the key is missing and a fresh
  `uuid4` is generated every time. Verified end to end: `GET /api/v1/media/genres/` with `X-Request-Id: req-abc` returned
  `meta.request_id = "6e5a35fd-…"`. `StandardJSONRendererTests.test_request_id_from_header` passes only because it feeds the
  renderer a `Mock` whose `META` uses the same mis-cased key, so it cannot catch this. This is the only request-correlation
  identifier in the service; it is not persisted anywhere.
- `meta.timestamp` is a UTC ISO-8601 timestamp generated at render time.
- If `data` is a dict containing a `"meta"` key, that key is **popped** from the payload and merged into the envelope's
  `meta`. `success_response(..., meta={...})` uses that path.

```mermaid
sequenceDiagram
    participant Caller
    participant View as DRF view function
    participant Exc as custom_exception_handler
    participant Renderer as StandardJSONRenderer
    participant Client

    Caller->>View: HTTP request
    alt view raises APIException
        View->>Exc: exception
        Exc->>Exc: wrap non-dict payload as detail
        Exc-->>Renderer: Response with error status
    else view returns Response
        View-->>Renderer: Response object
    end
    Renderer->>Renderer: success equals 200 to 299 check
    Renderer->>Renderer: hoist pagination or custom meta
    Renderer-->>Client: envelope with success, data or errors, meta
```

Where the envelope is produced, and how handled exceptions rejoin the same path.

## Scope of the envelope

The envelope is a **DRF renderer**, so it only applies where DRF renders the response. These route families bypass it:

| Route family | Why it is outside the envelope |
|---|---|
| `/admin/` | Django admin HTML templates, rendered by Django's template machinery. |
| `/api/v1/schema/`, `/api/v1/docs/`, `/api/v1/redoc/` | drf-spectacular views override `renderer_classes` (`SpectacularAPIView`, `SwaggerView`, `RedocView`). |
| `POST /api/v1/ai/chat/` | `ai_gateway.views.ai_chat_relay` returns a raw `StreamingHttpResponse` with `content_type="text/event-stream"`; upstream SSE bytes are yielded verbatim, so there is no envelope, no `meta`, and no `request_id`. |
| `ANY /api/v1/ai/<path>` | `ai_gateway.views.ai_proxy_view` returns a plain `django.http.HttpResponse` that echoes the upstream **status code and content-type** unchanged, and on its own failure paths returns bare `{"detail": "..."}` bodies with status 401 / 502. |

Anything an AI-service consumer sees through the proxy is the AI service's own body, not this envelope.

## The two pagination shapes

`StandardJSONRenderer` promotes pagination into `meta.pagination` and replaces `data` with the results list whenever
the payload is a dict containing **both** `"count"` and `"results"`. Two producers satisfy that test with different
semantics, so clients must know which endpoint family they are calling.

| Producer | Endpoints | `count` | `next` / `previous` |
|---|---|---|---|
| DRF `PageNumberPagination` (`paginator.get_paginated_response`) | `reviews` list endpoints, `social` follower/following lists, `notifications` list | true total number of items | absolute page URLs, or `null` |
| TMDB passthrough (`media/services.py` builds the dict) | `media` search / discover | **`total_pages`**, i.e. a page count, not an item count | integers: `page + 1`, and `page - 1` or `null` on the first page |

Two further shape facts:

- `GET /api/v1/media/trending/` returns only `{"results": [...]}`. Because there is no `count` key the renderer does not
  hoist anything, so `data` stays `{"results": [...]}` and **no `meta.pagination` appears at all**.
- `GET /api/v1/media/genres/` returns `{"movies": [...], "tv": [...]}` and likewise is passed through verbatim.

When the paginator returns `None` the views fall back to serializing the whole queryset without a `count`, which again means
no `meta.pagination`. Those fallback branches (`if result_page is not None:` / `if result_page:`) are unreachable today
because every call site sets `page_size = 20`; they exist for a paginator without a page size.

## Response helpers

`core/responses.py` provides two constructors used by the hand-written views. Both are thin: they choose the payload and
status and optionally set the `X-Message` response header. Neither builds the envelope — the renderer still does.

- `success_response(data=None, message=None, meta=None, status_code=200)` — `data` defaults to `{}` when omitted;
  `meta` is merged into dict payloads only (passing `meta` with a list payload silently drops it, which is asserted by
  `SuccessResponseTests.test_meta_not_merged_for_non_dict_data`).
- `error_response(errors=None, message=None, status_code=400)` — `errors` defaults to `{}`.

Note that most views in this codebase call `rest_framework.response.Response` directly rather than these helpers; the
helpers are used in tests and available for new code.

## Exception handling

`custom_exception_handler` subclasses DRF's default:

1. Delegate to DRF's `exception_handler`.
2. If it produced a response whose `data` is not a dict, wrap it as `{"detail": <original>}` so the envelope's `errors`
   field is always an object.
3. If DRF could not handle the exception (a non-`APIException` such as `ValueError` from a queryset lookup), return a
   500 with `{"detail": "An unexpected error occurred. Please try again later."}`.

Step 3 is why deliberately narrowed views still return an envelope on unexpected errors — but because several views
wrap their bodies in a bare `except:` and return their own `Response` (for example `media/views.py`'s search views
returning `{}` with a 500), those responses arrive as `{"success": false, "data": null, "errors": {}}`.

## Pagination classes

`REST_FRAMEWORK` configures `DEFAULT_PAGINATION_CLASS = LimitOffsetPagination` with `PAGE_SIZE = 20`, but **no view in
the repository relies on it**: every paginating view constructs `PageNumberPagination()` and sets
`page_size = 20` explicitly. Consumers therefore get `?page=N` semantics, not `?limit=&offset=`. Changing the default
class has no effect today; changing the per-view class does.

## Schema documentation

`drf-spectacular` is installed and configured (`DEFAULT_SCHEMA_CLASS = drf_spectacular.openapi.AutoSchema`,
`SPECTACULAR_SETTINGS` with title "Movie Platform API", version 1.0.0). Views document themselves with
`@extend_schema` and `OpenApiParameter`/`OpenApiResponse`/`OpenApiExample` decorators. The schema itself is served at
`/api/v1/schema/`, the Swagger UI at `/api/v1/docs/`, and ReDoc at `/api/v1/redoc/`.

Documented request/response serializers are **not** the envelope shape — the schema describes the pre-render payloads.
This is a known documentation limitation: a generated client created from the schema will not expect `success`,
`status_code`, `errors`, or `meta`.

The schema is also incomplete by app. `@extend_schema` exists only in `media/views.py`, `reviews/views.py`,
`reviews/serializers.py`, and `users/views/{auth,profile}.py`; the nine `@api_view` function views in `social`,
`notifications`, and `ai_gateway` generate paths with auth but **no** request or response bodies. The affected views are
enumerated in [Endpoint Reference — schema coverage](../reference/endpoints.md#what-the-generated-openapi-document-actually-covers),
and `poetry run python manage.py spectacular --validate` is the check that surfaces them.

Where `media` *does* declare a response serializer, the declaration is stale: `MediaSearchResponseSerializer` names
`page`/`total_pages`/`results` while `media/services.py` returns `next`/`previous`/`count`/`results`. The field-by-field
comparison is in [Endpoint Reference — stale media response schemas](../reference/endpoints.md#stale-media-response-schemas).
Because the runtime dict has `count` and `results`, that same payload is what the renderer hoists into `meta.pagination`
below — so the schema and the envelope disagree with each other about the same response.

## Focused tests

Everything about this contract lives in one module,
`backend/core/tests.py` — 188-test suite's only renderer-level coverage.

| Class | What it proves |
|---|---|
| `StandardJSONRendererTests` | Success/error envelopes, status-derived `message`, `meta.api_version`/`timestamp`, pagination hoisting, partial pagination (`count` without `previous`) left alone, custom `meta` merged and popped, `None` payload handling, 204 boundary, and the default-to-200 path when no response is in the context. `test_request_id_from_header` asserts header echoing but supplies the mis-cased `META` key itself, so it passes while the real request path does not (see `meta.request_id` above). |
| `SuccessResponseTests` | Default status/data, custom status, empty data becoming `{}`, `X-Message` header, and the dict-only `meta` merge. |
| `ErrorResponseTests` | Default 400, custom status, empty errors becoming `{}`, `X-Message` header. |
| `RendererResponsesIntegrationTests` | The helpers' output rendered through the real renderer into the envelope. |

The rest of the suite asserts `response.data` **before** rendering, so those tests do not exercise the envelope. If you
change the renderer, run `core` tests explicitly and expect other suites to stay green even if you break the envelope.

```bash
cd backend && poetry run python manage.py test core
```

## Related pages

- [Backend Architecture Overview](../architecture/overview.md) — where the renderer sits in the request path.
- [Identity and Authorization](../architecture/identity-and-authorization.md) — what the `401` envelope body contains.
- [Endpoint Reference](../reference/endpoints.md) — the envelope-applies column per route.
- [Testing Reference](../reference/testing.md) — why only `core` tests cover this layer.
