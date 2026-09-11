---
type: app-service
title: activity - Event Log and Request Logging Service
description: The Activity model, the EventType catalog, the log_with_req service used by every other app, its queryset helpers, the read-only admin, and how logging failures couple to API responses.
tags: [activity, events, logging, analytics, event-catalog]
---

# `activity` — Event Log and Request Logging Service

`activity` is the project's behavioural event log and the source of truth for everything the
[AI interaction pipeline](../workflows/ai-interaction-delivery.md) learns from. It has **no HTTP surface** — it is a
library that the other apps call. Files: `backend/activity/models.py`,
`backend/activity/choices.py`,
`backend/activity/services.py`,
`backend/activity/managers.py`, `backend/activity/admin.py`,
`backend/activity/tests.py`. `backend/activity/views.py` is an untouched Django stub
(`from django.shortcuts import render` plus `# Create your views here.`) and is not routed anywhere.

The entity is documented in [Data Model](../architecture/data-model.md#activity); this page covers the event
vocabulary, the service contract, and the cross-app call sites.

## The log_with_req write API

```python
def log_with_req(request, event_type, properties=None):
    context = {
        "ip": request.META.get("REMOTE_ADDR"),
        "user_agent": request.META.get("HTTP_USER_AGENT"),
        "referrer": request.META.get("HTTP_REFERER"),
        "path": request.path,
    }
    session_key = request.session.session_key or ""
    user = request.user if request.user.is_authenticated else None
    return Activity.objects.create(
        user=user, session=session_key, event_type=event_type, properties=properties, context=context,
    )
```

Contract details that matter when changing it:

- **It returns the created `Activity`.** The service tests assert on the returned row; every production caller discards it.
  That return value is the natural hook for anything that needs the row after logging (including a transaction-aware
  refactor of the AI enqueue, which today re-reads nothing and relies on the `post_save` signal).
- **`properties` is caller-supplied and untyped.** `if properties is None: properties = {}` is the only coercion, so a
  caller can store any JSON-serializable shape and the shapes are inconsistent across apps (see the table below). The
  `JSONField` gives no schema enforcement.
- **`context` always records IP, user agent, referrer, and path.** That is PII written on every logged request, including
  anonymous public catalog traffic — see [Operations](../reference/operations.md#data-lifecycle).
- **`session` is `request.session.session_key`, which is empty for token-authenticated clients.** The session cookie is
  never set by JWT authentication, and reading `session_key` does not create a session, so the value is falsy for typical
  API traffic and the source substitutes `""`. The column is effectively only populated for callers that also carry a
  session cookie; the activity tests create one explicitly by running the request through `SessionMiddleware` and calling
  `request.session.save()`.
- **Anonymous requests are stored with `user = NULL`.** The `user` FK is nullable precisely for this reason (migrations
  `0004`/`0005`), and anonymous rows are what the public [media](../apps/media.md) routes produce. The
  [AI mapper](../apps/ai-gateway.md#mapping-events-to-interactions) drops them.
- **It never raises deliberately.** There is no `try/except`, so a database error propagates into the calling view. This
  is a real coupling: in `media/views.py` and
  `reviews/views.py` the call sits *inside* the request's `try`, so a logging failure
  turns a successful read into `500` and turns an already-committed review creation into
  `500 {"errors": "Could not create review"}` even though the row exists. In `logout` it lands in the bare
  `except:` and reports "invalid token" after the refresh token was already blacklisted.

## EventType catalog

`backend/activity/choices.py` defines 19 values in three commented groups. The
column is `CharField(max_length=100, choices=EventType.choices)`, so adding a value is a model change (the stored value is
the string, and the human label is only used in admin/serializer display).

| Group | Value | Label | Produced? |
|---|---|---|---|
| Content | `page_view` | Page View | **No producer** |
| Content | `movie_view` | Movie Viewed | `media.get_movie` → feeds AI as `view` |
| Content | `tv_view` | TV Show Viewed | `media.get_tvshow` → feeds AI as `view` |
| Content | `reviewed_movie` (`EventType.REVIEWED`) | Reviewed Movie/TV | `reviews.create_review` → feeds AI as `rate` |
| Content | `edit_review` | Review Edited | `reviews.review_detail` PATCH |
| Content | `delete_review` | Review Deleted | `reviews.review_detail` DELETE |
| Content | `added_watchlist` | Added to Watchlist | **No producer** (mapped in `ai_gateway.mappers`, unreachable) |
| Content | `removed_watchlist` | Removed from Watchlist | **No producer, not mapped either** |
| Content | `search_query` | Searched | `media.search`, `search_movie`, `search_tv` |
| Social | `followed_user` | Followed User | `social.toggle_follow` |
| Social | `unfollowed_user` | Unfollowed User | `social.toggle_follow` |
| Social | `liked_review` (`UPVOTE_COMMENT`) | Upvote Comment | **No producer** (no mapper entry) |
| Social | `downvote_comment` | Downvote Comment | **No producer** |
| Social | `commented` | Commented on Review | **No producer** |
| Social | `reply_comment` | Replied to Comment | **No producer** |
| Session | `login` | User Logged In | **No producer** (the SimpleJWT token view is not instrumented) |
| Session | `logout` | User Logged Out | `users.views.auth.logout` |
| Session | `reset_passwd` | Reset Password | `users.views.auth.reset_password` |
| Session | `forgot_passwd` | Forgot Password | `users.views.auth.forgot_password` |

Note the mismatch between the attribute name and the stored value for three entries: `REVIEWED` stores
`"reviewed_movie"`, `UPVOTE_COMMENT` stores `"liked_review"`, and `REMOVED_WATCHLIST` stores `"removed_watchlist"`. The
[Ai mapper](../apps/ai-gateway.md#mapping-events-to-interactions) keys off the enum members, not the strings, so this is
safe internally — but raw SQL or a client filtering on `event_type` must use the stored values.

## Call sites

| Caller | Events | `properties` shape |
|---|---|---|
| `media/views.py` | `MOVIE_VIEW`, `TV_VIEW` | The whole serialized `Media` dict (`tmdb_id`, `media_type`, `title`, `genres`, …) |
| `media/views.py` | `SEARCH_QUERY` ×3 | `{"type": "movie", "query": …}` for the movie route; **`None`** (→ `{}`) for TV and multi because `dict.update()` returns `None` |
| `reviews/views.py` | `REVIEWED`, `EDIT_REVIEW`, `DELETE_REVIEW` | The serialized review, including `media` (local pk) and `rating` |
| `social/views.py` | `FOLLOWED_USER`, `UNFOLLOWED_USER` | `{"target_user_id": "<path string>"}` |
| `users/views/auth.py` | `LOGOUT`, `FORGOT_PASSWD`, `RESET_PASSWD` | `{}` |

`MOVIE_VIEW`, `TV_VIEW`, and `REVIEWED` are the three shapes the AI mapper depends on
(`properties["tmdb_id"]`, `properties["media_type"]`, `properties["media"]`, `properties["rating"]`). Changing those keys
is a cross-service breaking change; treat them as a published contract and see
[AI Interaction Delivery](../workflows/ai-interaction-delivery.md#contract-with-the-mapper).

The `SEARCH_QUERY` `None` bug means search terms are recorded only for the movie-only route.

## Queryset helpers

`Activity.objects` is `ActivityQuerySet.as_manager()`, which adds four chainable filters used for ad-hoc analysis (and by
nothing in the codebase today):

| Method | Behaviour |
|---|---|
| `for_user(user_id)` | `filter(user_id=…)` |
| `for_event(event_type)` | `filter(event_type=…)` |
| `since(hours=24)` | `filter(timestamp__gte=now - hours)` |
| `recent(limit=50)` | `order_by("-timestamp")[:limit]` |

There is no writing helper on the manager, no bulk logging, and no retention or aggregation helper. `Meta.ordering` is
`["-timestamp"]`, so every unfiltered read is newest-first.

## Admin

`backend/activity/admin.py` is the project's most carefully configured admin: the log
is inspectable but immutable (`has_add_permission → False`, `has_delete_permission → False`, all interesting fields in
`readonly_fields`), with `list_filter` on `event_type`/`timestamp` and a truncated `properties` preview in `short_props`.

Its `search_fields = ["user_id", "properties__movie_id"]` is **broken twice over**, and the first one is not a silent
no-match:

- `user_id` is the foreign key's column attribute (`user` is the field name), and Django's admin applies `__icontains` to
  every entry. Verified: `Activity.objects.filter(user_id__icontains="x")` raises
  `FieldError: Unsupported lookup 'icontains' for ForeignKey or join on the field not permitted.` Driving the changelist at
  `/admin/activity/activity/?q=550` with a superuser reproduces the same `FieldError`, so **searching the Activity admin
  errors out** rather than returning results. Use `user__username` or `user__id` instead.
- `properties__movie_id` is a valid JSON key lookup but **matches nothing**, because no producer has ever written
  `movie_id` — the payloads carry `tmdb_id`. Verified: `properties__movie_id__icontains` returns 0 rows, and the working
  lookup is `properties__tmdb_id__icontains`.

See [Operations](../reference/operations.md#django-admin-inventory).

## Focused tests

`backend/activity/tests.py` — `ActivityServiceTest`, 48 lines, two tests, both
building a real DRF request through `APIRequestFactory` and processing it through `SessionMiddleware` so a `session_key`
exists:

| Test | What it proves |
|---|---|
| `test_log_with_req` | An authenticated request produces a row whose `event_type` is the requested event, whose `session` is the session's key, whose `context["path"]` is the request path, and whose `user` is the requesting user. |
| `test_log_with_req_anonymous` | With an `AnonymousUser`, the row is written with `user = None` and the session key is still captured. |

There is no test for the caller-side behaviour (that logging failures surface as `500`), for the `properties` shapes, or
for the `EventType` producers, and the four queryset helpers are untested.

## Validation

```bash
cd backend
poetry run python manage.py test activity
```

To see the effect end to end, any call to a media detail or search endpoint writes a row; the
[ai_gateway tests](../apps/ai-gateway.md#focused-tests) are what prove the resulting `Interaction` enqueue.

## Scope boundaries

- **No read API.** There is no endpoint to query activity, no per-user timeline, and no analytics aggregation in this
  app.
- **No retention, sampling, or anonymisation.** Every logged request is kept forever — see
  [Operations](../reference/operations.md#data-lifecycle).
- **No login event.** Token issuance is not instrumented, so session start is invisible while session end (`logout`) is
  recorded.
- **No page-view instrumentation.** `PAGE_VIEW` exists with no producer and no middleware.

## Related pages

- [Data Model](../architecture/data-model.md#activity) — columns, nullable user, and indexes.
- [ai-gateway](../apps/ai-gateway.md) — the `post_save` receiver that turns these rows into outbox rows.
- [ai-interaction-delivery](../workflows/ai-interaction-delivery.md) — the full pipeline.
- [Operations](../reference/operations.md) — growth, PII, and admin caveats.
