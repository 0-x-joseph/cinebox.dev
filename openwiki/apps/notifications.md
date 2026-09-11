---
type: app-service
title: notifications - Recipient-Scoped Notification Records
description: The Notification model with a GenericForeignKey target, the notify service with its self-suppression rule, the list and toggle-read endpoints, and the fact that no producer currently calls notify.
tags: [notifications, generic-foreign-key, pagination, ownership]
---

# `notifications` — Recipient-Scoped Notification Records

`notifications` provides the storage, read API, and read-state toggle for user notifications, backed by a
`GenericForeignKey` so a notification can point at any model. Files:
`backend/notifications/models.py`,
`backend/notifications/services.py`,
`backend/notifications/serializers.py`,
`backend/notifications/views.py`,
`backend/notifications/urls.py`,
`backend/notifications/tests.py`.

**The important structural fact: nothing produces notifications.** `notify()` has no caller anywhere in the backend —
verified across the whole tree — so following a user, reviewing a title, or any other action creates an `Activity` row but
no `Notification`. The app is a complete, tested, and currently unwired capability. This is the single most likely
integration to be completed next; see [Extension points](#extension-points).

## Endpoints

All paths are prefixed with `/api/v1/notifications/`, all require `IsAuthenticated`, and the URL order in
`backend/notifications/urls.py` matters: `toggle-read/` is registered before the
catch-all-looking `<str:username>/`.

| Method | Path | View | Auth check |
|---|---|---|---|
| POST | `/api/v1/notifications/toggle-read/` | `toggle_read` | Caller must be the notification's `recipient`. |
| GET | `/api/v1/notifications/<username>/` | `get_notifications` | Caller must be that username. |

`get_notifications` resolves the path username with `get_object_or_404(User, username=…)`, so an unknown user is `404`
with `{"error": "Username does not exist"}`. Requesting **another** user's list returns `401`
(`{"error": "Unauthorized"}`) — note the status: the caller is authenticated and the resource exists, so `403` would be
the conventional choice. Both endpoints fall back to `500 {"error": "Internal Server Error - Sorry!"}` on any unexpected
exception.

`get_notifications` orders by `-timestamp` and pages at 20 through a locally constructed `PageNumberPagination`, then
**always** returns `paginator.get_paginated_response(serializer.data)`. The `if result_page:` / `else` branch is
effectively dead: an empty page falls into `else` and serializes the whole queryset, which is empty whenever the page is
empty, so the response is identical either way.

`toggle_read` takes the id in the request body:

| Input | Response |
|---|---|
| `{"id": <id>}` for an owned notification | `200 {"read": <new boolean>}` — it toggles, so calling it twice returns to the original state |
| missing id | `400 {"error": "missing id"}` |
| unknown id | `404 {"error": "Notification does not exist"}` |
| another user's notification | `401 {"error": "Unauthorized"}` |
| non-numeric id (e.g. `"abc"`) | `500` — `filter(id="abc")` raises `ValueError` inside the bare `except` |

## The model

```python
class Notification(models.Model):
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notification")
    actor = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notification_created")
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE,
                                     limit_choices_to={"app_label__in": ["social", "users"]})
    object_id = models.PositiveIntegerField()
    target = GenericForeignKey("content_type", "object_id")
    event_type = models.CharField(max_length=50, choices=EventType.choices)
    read = models.BooleanField(default=False, db_index=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
```

Points to note when changing it (columns and indexes are in
[Data Model](../architecture/data-model.md#notification)):

- **`event_type` reuses the [activity](../apps/activity.md#eventtype-catalog) `EventType` vocabulary** but with
  `max_length=50` instead of `100`. All current values are short, but the two fields are not the same width, so a future
  long event name would fit in one table and not the other.
- **`target` is polymorphic and unenforced.** Any model instance can be assigned; the `limit_choices_to` only filters the
  Django admin's choices and does not constrain writes. A `CASCADE` on `content_type` means deleting a `ContentType` row
  (which happens when an app and its models are removed) deletes every notification pointing at it.
- **`object_id` is `PositiveIntegerField`**, so a target with a non-integer or large-integer pk cannot be referenced.
- **`__str__` touches both FKs** (`self.actor.username`, `self.recipient.username`), producing up to two extra queries
  when the admin or a shell prints a row.
- **`get_target_url` is hardcoded and ignores its own argument.**
  `def get_target_url(self, target=None)` returns `http://localhost:8000/api/v1/users/{self.recipient.username}` for every
  notification: the host is fixed to the Django development default, and the subject is the *recipient*, not the actor or
  the generic target. The serializer calls it with no arguments, so the parameter is dead. This is what
  `NotificationSerializer.target_url` exposes to clients.

## `notify` — the intended producer contract

```python
def notify(recipient, actor, event_type, target):
    if actor == recipient:
        return None
    obj = Notification.objects.create(recipient=recipient, actor=actor, event_type=event_type, target=target)
    return obj
```

- Assigning a model instance to `target` is what makes the `GenericForeignKey` write path work: the descriptor derives
  `content_type` and `object_id` from the instance.
- **Self-suppression is the only business rule**: an actor acting on themselves produces no notification and no row.
- It is **not atomic** with whatever change triggered it. When a caller adds `notify(...)` to a mutation, the notification
  insert is a second `INSERT` with no transaction wrapping — the same shape as the
  [activity → interaction](../workflows/ai-interaction-delivery.md) gap.
- The tests place it in `notifications/tests.py` as a service-level contract, and the docstring documents the intended
  call shape with a review example (`recipient=review.author`, `target=review`). Note that `Review` lives in the `reviews`
  app, whose label is **not** in `limit_choices_to` — so that documented example would be immediately visible in the
  admin without the choice filter. The `limit_choices_to` list only names `social` and `users`.

## Serializer payload

`NotificationSerializer` exposes a deliberately flattened view:

| Field | Source |
|---|---|
| `id` | Model pk |
| `actor_username` | `actor.username` (the actor is not exposed as an object, unlike `ReviewSerializer.user`) |
| `event_type_label` | `get_event_type_display()` — the human label from `EventType` |
| `read` | Boolean flag |
| `target_url` | `get_target_url()` — the hardcoded URL described above |
| `timestamp` | Creation time |

No notification id for the target model is exposed, so a client cannot navigate to the underlying object other than
through `target_url`.

## Focused tests

`backend/notifications/tests.py` — 234 lines, four test classes (one of which contains no active assertions), sharing an
`AuthMixin`, with a module
docstring that states the tests describe **intended** behaviour rather than current behaviour: *"Any failure of these
tests against the current code points to a bug."* Read the file with that in mind; it is a specification, and one
assertion (`NotificationModelTests.test_get_target_url_points_at_the_target`) is commented out precisely because
`get_target_url` does not behave as intended. `NotificationModelTests` therefore has no active test at all, which is why
[Testing Reference](../reference/testing.md) counts this module's 17 tests from its three classes that do contain active
assertions.

| Class | What it pins |
|---|---|
| `NotifyServiceTests` | `notify` creates a row and returns it; `recipient`, `actor`, `event_type`, and the generic `target` are all persisted; `actor == recipient` returns `None` and creates nothing. |
| `GetNotificationsAPITests` | Returns only the caller's own rows; empty list with `count == 0`; newest-first ordering (asserted by forcing an older `timestamp` with a direct `.update()`); 25 rows paginate to 20 with `next`/`previous`; the payload exposes `id`, `actor_username`, `event_type_label`, `target_url`, `read`, `timestamp`; another user's list is `401`; unauthenticated is `401`; unknown username is `404`. |
| `ToggleReadAPITests` | Unread → read and read → unread; another user's notification is `401`; unknown id is `404`; missing id is `400`; unauthenticated is `401`. |

The suite never asserts the rendered envelope, and the non-numeric-id `500` is uncovered.

## Extension points

To make notifications real, the smallest complete change set is:

1. **Call `notify(...)` from a producer.** The natural seams already exist and already write activity rows:
   [`social.views.toggle_follow`](../apps/social.md#toggle-semantics) (follow) and
   [`reviews.views.create_review`](../apps/reviews.md#activity-events) (review). A signal-based approach is also open —
   `notifications` has no `apps.py` `ready()` hook today, so it would need one, plus the corresponding `signal` module.
2. **Revisit `get_target_url`.** It must stop hardcoding `localhost:8000` and start using the notification's actual
   target (the actor or the generic `target`), which requires deciding the client-facing URL scheme. The commented-out
   test in `NotificationModelTests` is the specification.
3. **Add a `Notification` admin.** None exists, so notifications are unreadable outside the shell. See
   [Operations](../reference/operations.md#django-admin-inventory).
4. **Consider a `Meta` index for unread counts.** The existing `(recipient, read, timestamp)` index already supports
   "this user's unread, newest first"; there is no unread-count endpoint yet.
5. **Decide whether `reviews` belongs in `limit_choices_to`** if review notifications are added, and whether `object_id`
   can represent every intended target.

## Validation

```bash
cd backend
poetry run python manage.py test notifications
poetry run python manage.py test notifications.tests.NotifyServiceTests     # the producer contract
```

## Scope boundaries

- **No producer, no delivery channel.** No email, push, or websocket; notifications are only readable through the list
  endpoint.
- **No mark-all-read, no delete, no unread count.** `toggle_read` flips exactly one row.
- **No bulk creation helper** and no deduplication — calling `notify` twice creates two rows.
- **No retention policy**; rows are kept until the recipient or actor user is deleted (`CASCADE`).

## Related pages

- [Data Model](../architecture/data-model.md#notification) — the generic target columns and indexes.
- [social](../apps/social.md) and [reviews](../apps/reviews.md) — the producers that would call `notify`.
- [activity](../apps/activity.md) — the event vocabulary `Notification.event_type` reuses.
- [Identity and Authorization](../architecture/identity-and-authorization.md#permission-matrix) — the ownership checks here and their `401`-vs-`403` convention.
