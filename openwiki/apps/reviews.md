---
type: app-service
title: reviews - Ratings, Review CRUD and Ownership
description: Review creation with the one-review-per-user-and-title rule, the paginated listing endpoints, ownership checks on update and delete, and the activity events the app emits.
tags: [reviews, ratings, crud, ownership, pagination]
---

# `reviews` — Ratings, Review CRUD and Ownership

`reviews` is the bridge between the [TMDB catalog](../apps/media.md) and user opinion. It owns one model, four views, and
the only place in the project where a per-object ownership check gates a mutation. Files:
`backend/reviews/models.py`,
`backend/reviews/serializers.py`,
`backend/reviews/views.py`, `backend/reviews/urls.py`,
`backend/reviews/tests.py`. The model's constraints are documented in
[Data Model](../architecture/data-model.md#review).

## Endpoints

All paths are prefixed with `/api/v1/reviews/`. Note that the create route is the collection root itself.

| Method | Path | View | Auth | Paginated |
|---|---|---|---|---|
| POST | `/api/v1/reviews/` | `create_review` | `IsAuthenticated` | — |
| GET | `/api/v1/reviews/media/<int:tmdb_id>/` | `list_reviews` | **public** | Yes, 20/page |
| GET | `/api/v1/reviews/user/<username>` | `list_user_reviews` | **public** | Yes, 20/page |
| GET, PATCH, DELETE | `/api/v1/reviews/review/<int:pk>/` | `review_detail` | `IsAuthenticated` | — |

Two URL details matter to clients:

- `list_user_reviews` is registered **without** a trailing slash. Verified against the running stack:
  `GET /api/v1/reviews/user/alice` → `200`, `GET /api/v1/reviews/user/alice/` → `404`. Django's `APPEND_SLASH` only
  appends a slash, it never strips one.
- `review_detail` requires authentication even for `GET`, while the two list endpoints are public. Reading a single review
  requires a token; reading a page of them does not.

## Creating a review

`create_review` runs three layers of protection, in this order:

```python
if Review.objects.filter(user=request.user, media=request.data.get("media")).exists():
    return Response({"errors": "You already reviewed this media"}, status=400)

serializer = ReviewWriteSerializer(data=request.data)
if not serializer.is_valid():
    return Response({"errors": serializer.errors}, status=400)

review = serializer.save(user=request.user)     # inside try/except
```

1. **An application-level duplicate pre-check** that returns the string `"You already reviewed this media"` (a plain
   string, not a list, under an `errors` key that the renderer does not treat specially).
2. **Serializer validation** over `ReviewWriteSerializer`'s fields `["media", "rating", "content"]`. `media` must be an
   existing `Media` primary key; `rating` is constrained to 1–5 by the model's `IntegerChoices` and is optional.
3. **The database-level `unique_user_media_reviews` constraint**, which is the real guarantee under concurrency. A racing
   duplicate bypasses step 1 and raises inside `serializer.save(...)`, which the broad `except Exception` turns into
   `{"errors": "Could not create review"}` with a `500`.

The pre-check has a sharp edge: `request.data.get("media")` is passed to the ORM unchecked. A non-numeric value raises
`ValueError` from the queryset before any validation runs, so the request never reaches the serializer. Verified on the
running stack: `{"media": "abc", ...}` → **500**, while a missing `media` → **400**. The same input handed to
`ReviewWriteSerializer` alone would be a clean `400`.

`create_review` also contains a `print(e)` on the failure path, which is the only debug print left in the codebase and
writes to the server's stdout rather than a logger.

A successful create returns `201` with `ReviewSerializer` data — the `user` field is a nested object
(`{"id", "username", "avatar"}`) produced by `SerializerMethodField`, the `media` field is the **local `Media` primary
key** (not `tmdb_id`), and `avatar` is returned relative because no serializer receives request context.

## Listing reviews

Both list endpoints build a queryset, `order_by("-created_at")`, and page it manually with a locally constructed
`PageNumberPagination` of 20 — the project's global `LimitOffsetPagination` default is never used by any view (see
[API Response Conventions](../architecture/api-conventions.md)).

- `list_reviews` filters `media__tmdb_id=tmdb_id` and **does not filter `media_type`**. Because the local catalog is keyed
  on the composite `(tmdb_id, media_type)`, a tmdb id that exists as both a movie and a TV show returns the reviews of
  both titles in one page, with no way for the client to tell them apart. The `ReviewSerializer` exposes only the local
  `media` pk, so the client cannot disambiguate either.
- `list_user_reviews` filters `user__username=username` and returns an empty page for unknown users rather than a `404` —
  unlike the [social](../apps/social.md) list endpoints, which do 404 on an unknown username.
- Both wrap everything in `except Exception` and return `500` with `{"error": "Could not retrieve reviews"}`; the
  `result_page is not None` branch is defensive against a paginator that declines to page, and the fallback serializes the
  whole unpaginated queryset.

Verified rendered shape for a public listing:

```json
{
  "success": true, "status_code": 200, "message": "OK",
  "data": [],
  "errors": null,
  "meta": { "api_version": "v1", "request_id": "…", "timestamp": "…",
            "pagination": { "count": 0, "next": null, "previous": null } }
}
```

## Updating and deleting: the ownership invariant

`review_detail` is one view function handling `GET`/`PATCH`/`DELETE`, and ownership is checked **after** the object is
fetched and only for the mutating methods:

```python
review = get_object_or_404(Review, pk=pk)
if request.method == "PATCH":
    if review.user != request.user:
        return Response({"error": "You do not have permission to edit this review"}, status=403)
```

- `GET` is readable by any authenticated user.
- `PATCH` and `DELETE` compare `review.user` to `request.user` and return `403` with a method-specific message otherwise.
  This is **object-level authorization**, not a permission class, and it is the pattern to copy for any new per-object
  mutation.
- The comparison reads `review.user`, which triggers a lazy fetch of the author. No `select_related` is used anywhere in
  this app.
- `DELETE` returns `204` **with an empty body**: the view sets `{"message": "Review deleted successfully."}` in the
  `Response`, but status `204` causes Django to emit no content. Verified on the running stack (`b''`). The message is
  therefore dead payload.
- `PATCH` uses `partial=True`, returns the updated `ReviewSerializer` data, and validates through the same
  `ReviewWriteSerializer`, so `rating` outside 1–5 → `400`.

## Activity events

Every mutation logs to the [activity log](../apps/activity.md) **after** the write succeeds, and `REVIEWED` is one of the
two event types the [AI interaction pipeline](../workflows/ai-interaction-delivery.md) consumes:

| Operation | Event | `properties` |
|---|---|---|
| Create | `EventType.REVIEWED` (`"reviewed_movie"`) | Full serialized review: `id`, `user`, `media`, `rating`, `content`, `created_at`, `updated_at` |
| Update | `EventType.EDIT_REVIEW` | Same shape, post-update |
| Delete | `EventType.DELETE_REVIEW` | Same shape, captured **before** `review.delete()` |

The `properties` shape is load-bearing: `ai_gateway.mappers.activity_to_interaction` reads `properties["media"]` (the
local pk) and `properties["rating"]` to build a `rate` interaction with the rating scaled ×2 (5 stars → 10). Renaming
either key here silently stops review ratings from reaching the AI service. The delete event must be logged before the
row disappears, which is why `res_data` is built first.

## Focused tests

`backend/reviews/tests.py` — `ReviewAPITests`, 253 lines, one class with two seeded
`Media` rows and two users, authenticating with real `AccessToken.for_user` tokens.

| Test | What it pins |
|---|---|
| `test_create_review_authenticated` / `_missing_fields` / `_unauthenticated_returns_401` | The create contract and its auth gate. |
| `test_create_review_duplicate_returns_400` | The one-review-per-title rule at the HTTP layer. |
| `test_create_review_different_media_allowed` | The rule is per title, not per user. |
| `test_unique_user_media_constraint` | The database constraint fires on direct model creation. |
| `test_list_reviews_for_media` / `_no_reviews` / `_ordered_by_created_at` | Filtering by `tmdb_id` and newest-first ordering across two authors. |
| `test_list_user_reviews` / `_no_reviews` | The per-user listing, including the empty case for another user. |
| `test_get_review`, `test_get_review_not_found` | Detail read and 404. |
| `test_update_own_review`, `test_update_another_users_review_returns_403` | The ownership check on PATCH. |
| `test_delete_own_review`, `test_delete_another_users_review_returns_403` | The ownership check on DELETE plus row survival. |
| `test_update_review_invalid_data` | `rating=99` → 400 (the `IntegerChoices` bound). |
| `test_review_serializer_user_returns_dict` | The nested `user` object's `id`/`username`/`avatar` keys. |

The pre-check's non-numeric `media` behaviour (500) and the trailing-slash 404 are **not** covered by the suite.

## Validation

```bash
cd backend
poetry run python manage.py test reviews
poetry run python manage.py test reviews.tests.ReviewAPITests.test_update_another_users_review_returns_403
```

## Scope boundaries

- **No likes, upvotes, comments, or replies.** `EventType.UPVOTE_COMMENT`, `DOWNVOTE_COMMENT`, `COMMENTED`, and
  `REPLY_COMMENT` exist in the event catalog with no producer, and `Interaction.Action.LIKE`/`DISLIKE` have no mapper
  entry from any event.
- **No review editing history and no soft delete.** `DELETE` is a hard `CASCADE`-impacting row removal.
- **No rating aggregation.** There is no average rating per `Media`, and nothing consumes `rating` except the AI mapper.
- **`ReviewSerializer` never exposes `tmdb_id` or `media_type`**, so a client must already know the local `Media` pk to
  read the review's subject back.
- The `media` field's pk-vs-`tmdb_id` ambiguity is an open question recorded in the source itself:
  `# TODO: Decide what media id to choose (ether tmdb_id/pk) to link with Review`.

## Related pages

- [media](../apps/media.md) — where `Media` rows come from and why identity is `(tmdb_id, media_type)`.
- [users](../apps/users.md) — the `avatar` values embedded in review responses.
- [ai-interaction-delivery](../workflows/ai-interaction-delivery.md) — how a rating becomes an AI interaction.
- [Identity and Authorization](../architecture/identity-and-authorization.md) — why review listings ignore `is_private`.
