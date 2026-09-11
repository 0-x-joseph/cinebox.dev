---
type: app-service
title: social - Follow Graph and Denormalized Counters
description: The Follow model with its self-follow guard, the toggle-follow endpoint, the follower/following listings, and the post_save/post_delete signals that maintain User.followers_count and following_count.
tags: [social, follow, counters, signals, denormalization]
---

# `social` — Follow Graph and Denormalized Counters

`social` owns the one-directional follow edge and the two counters that make it cheap to render. It is the only app whose
write path depends on model signals rather than a service call. Files:
`backend/social/models.py`, `backend/social/services.py`,
`backend/social/signals.py`, `backend/social/serializers.py`,
`backend/social/views.py`, `backend/social/apps.py`,
`backend/social/tests.py`. The entity is described in
[Data Model](../architecture/data-model.md#follow).

Every route requires authentication. The app imports `users.serializers.UserPublicSerializer` for its nested payloads
and `activity.services.log_with_req` for its events, and it does **not** import `notifications` — following someone
creates an activity row but no notification.

## Endpoints

All paths are prefixed with `/api/v1/social/`.

| Method | Path | View | Purpose |
|---|---|---|---|
| POST | `toggle-follow/<str:user_id>/` | `toggle_follow` | Follow if not following, otherwise unfollow. |
| GET | `followers/<str:username>/` | `follower_list` | Page of `Follow` rows where this user is followed. |
| GET | `followings/<str:username>/` | `following_list` | Page of `Follow` rows where this user is the follower. |
| GET | `followers/<str:username>/count/` | `followers_count` | `{"followers": n}`. |
| GET | `following/<str:username>/count/` | `following_count` | `{"following": n}`. |

Two naming inconsistencies are part of the contract: the list route is **`followings/`** (plural) while the count route
is **`following/`** (singular), and the follower-count URL name is the misspelled `follwers-count`
(`name="follwers-count"` in `backend/social/urls.py`, asserted via `reverse` in the tests).
`<str:user_id>` is a string converter, so the toggle path accepts any token, not just digits.

## Toggle semantics

`toggle_follow` reads the current edge and inverts it:

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant V as social.views.toggle_follow
    participant S as social.services
    participant SG as social.signals
    participant DB as DB
    participant L as activity.services

    C->>V: POST /api/v1/social/toggle-follow/42/
    V->>DB: get_object_or_404(User, id=42)
    V->>S: is_following(request.user, target)
    alt edge exists
        S->>DB: delete Follow(follower, following)
        DB->>SG: post_delete decrement_follow_count
        SG->>DB: following_count -1, followers_count -1 (guarded at 0)
        V->>V: follow_status = "unfollowed"
    else no edge
        S->>DB: get_or_create Follow(follower, following)
        DB->>SG: post_save increment_follow_count (created only)
        SG->>DB: following_count +1, followers_count +1
        V->>V: follow_status = "followed"
    end
    V->>L: log_with_req(FOLLOWED_USER or UNFOLLOWED_USER)
    V-->>C: 200 {"status": "followed" | "unfollowed"}
```

The toggle's counter update path, including the signal branching and the activity write.

Properties of this flow:

- **Toggle, not idempotent follow.** Calling the endpoint twice returns to the starting state. `test_toggle_follow_idempotent`
  proves a third call leaves exactly one row.
- **Self-follow fails with `500`, not `400`.** `get_object_or_404` resolves the caller as the target, then
  `Follow.save()` calls `self.full_clean()`, which raises `ValidationError` from `clean()`. The broad `except Exception`
  in the view converts it to `{"error": "Internal Server Error - Sorry"}` with status `500`. Verified on the running stack.
- **A non-numeric `user_id` also returns `500`.** `get_object_or_404(User, id="abc")` raises `ValueError`, which is not
  `Http404`, so it misses the 404 branch.
- **Only a genuine miss returns `404`**, with `{"error": "UserId does not exist"}`.
- **The activity properties use the raw path string**: `{"target_user_id": "42"}` — a string, not an integer. Verified
  from a live request. `EventType.FOLLOWED_USER`/`UNFOLLOWED_USER` are not consumed by the AI pipeline.

## The `Follow` model guards

`backend/social/models.py` enforces its rules at the model layer, so they hold for
`Follow.objects.create(...)` too, not just for API traffic:

- `clean()` raises `ValidationError("Users cannot follow themselves.")` when `follower == following`.
- `save()` calls `self.full_clean()` before `super().save(...)`, so `clean()` and the `unique_together` check run on every
  save. This converts would-be `IntegrityError`s into `ValidationError`s at the cost of a validation pass per write.
- `unique_together = ["follower", "following"]` is the durable uniqueness guarantee, paired with
  `models.Index(fields=["follower", "-created_at"])` and `models.Index(fields=["following", "-created_at"])` for the two
  list queries.
- `created_at = models.DateTimeField(auto_now=True)` — `auto_now`, **not** `auto_now_add`. The column is named
  `created_at` but is rewritten on every save of the row, so it is really "last modified". The two list endpoints order by
  `-created_at` and therefore order by last modification.
- `Meta.ordering = ["-created_at"]` is a global default that the service layer's querysets inherit.

## Counters and signals

The counters are a denormalization of the edge table, maintained in
`backend/social/signals.py`, wired by `SocialConfig.ready()` importing the module.

```python
@receiver(post_save, sender=Follow)
def increment_follow_count(sender, instance, created=False, **kwargs):
    if created:
        User.objects.filter(pk=instance.follower.id).update(following_count=F("following_count") + 1)
        User.objects.filter(pk=instance.following.id).update(followers_count=F("followers_count") + 1)
```

Invariants and caveats:

- **`F()` expressions, so increments are atomic** and do not lose concurrent updates — but they bypass model validation
  and do not call `save()`, so `User.updated_at`/`last_active` are not touched by a follow.
- **Increment is guarded by `created=True`**, so re-saving a `Follow` does not double count.
- **Decrement is guarded by a read-then-write.** `decrement_follow_count` re-fetches the user
  (`User.objects.get(pk=instance.follower.id).following_count > 0`) before issuing `F()`-based decrements. That is two
  extra `SELECT`s per delete and it is not atomic with the update, so two concurrent unfollows can both observe `1` and
  both decrement — the counters can drift low under concurrency. Nothing reconciles them: there is no management command,
  no periodic task, and no admin action that recomputes from `Follow`.
- **Cascade deletes are handled by the signal, and this was verified.** Deleting a followed user removes the `Follow`
  rows, `post_delete` fires while both users still exist, and the counters decrement correctly
  (`u1.following_count` returns to `0`). There is no separate cleanup path.
- **The service accessors re-read the row instead of returning the in-memory value**:
  `get_following_count(user)` returns `User.objects.get(pk=user.id).following_count`, so the count endpoints issue an extra
  query even when handed a fully populated `User`.
- **Counters can drift** if any path writes `Follow` via raw SQL or `bulk_create` (neither is used today) or if the
  guarded decrement races.

## Listings and payloads

`follower_list` and `following_list` resolve the username with `get_object_or_404`, so an unknown username returns `404`
here (unlike [reviews](../apps/reviews.md), which returns an empty page). Both page at 20 with a locally constructed
`PageNumberPagination` and return `FollowSerializer` rows:

```python
class FollowSerializer(ModelSerializer):
    follower = UserPublicSerializer(read_only=True)
    following = UserPublicSerializer(read_only=True)
```

Each item therefore carries **two embedded public profiles** plus `id` and `created_at`. For `followings/<username>/` the
interesting profile is the nested `following`; for `followers/<username>/` it is the nested `follower`. Both lists are
readable by **any** authenticated user, regardless of the target's `is_private` — see
[Identity and Authorization](../architecture/identity-and-authorization.md#not-enforced).

`get_following`/`get_followers` use `select_related("following")`/`select_related("follower")`, so the nested profile is
fetched in the same query rather than one per row. The two count endpoints return bare `{"followers": n}` /
`{"following": n}` objects, which the renderer wraps as `data`.

## Focused tests

`backend/social/tests.py` — `SocialAPITests`, 282 lines, three seeded users with real
access tokens and a credential-swapping `_auth_as` helper for multi-user scenarios.

| Group | What it pins |
|---|---|
| `toggle_follow` | Follow creates the edge and returns `"followed"`; a second call returns `"unfollowed"` and removes it; three calls leave exactly one row; self-follow is a `500`; an unknown id is `404`; unauthenticated is `401`; both follow and unfollow write the matching `Activity.event_type`. |
| `following_list` | Empty list for a fresh user; populated with the nested `following.username`; unauthenticated `401`; unknown username `404`; 25 follows paginate to 20 items with `count=25` and `next`/`previous` present; the item includes `created_at`. |
| `follower_list` | Empty, populated with the nested `follower.username`, unauthenticated `401`, unknown `404`. |
| `followers_count` / `following_count` | Zero initially, increment on follow, decrement on unfollow (asserted on both the endpoint payload and the refreshed `User` column), `401` and `404` cases. |
| Multi-user | Following two users updates all four counters correctly; the follower/following counters stay mutually consistent (the follower gains `following_count`, not `followers_count`). |

The suite asserts unrendered `response.data`, so it never observes the envelope, and it does not cover the counter-drift
or `auto_now` behaviours described above.

## Validation

```bash
cd backend
poetry run python manage.py test social
poetry run python manage.py test social.tests.SocialAPITests.test_follower_following_counts_consistent
```

The last command is the narrowest proof that the signals keep the denormalized counters consistent.

## Scope boundaries

- **No follow requests, no approval flow, no blocking.** `is_private` does not restrict who may follow whom.
- **No notifications are produced.** `notifications.services.notify` exists and is tested, but no caller in the codebase
  invokes it, so a follow is silent.
- **No mutual/close-friend relationships**, no follower activity feed, and no suggestion endpoint.
- **No counter reconciliation path** (no command, task, or admin action) exists if the counters drift.
- The `Follow.created_at` `auto_now` semantics are preserved by migrations; changing it to `auto_now_add` would be a
  schema-neutral behaviour change worth a dedicated migration check.

## Related pages

- [Data Model](../architecture/data-model.md#follow) — columns, constraint, and indexes.
- [Data Model - migration caveat](../architecture/data-model.md#migration-inventory) — the pending `social` migration.
- [users](../apps/users.md) — the profile payloads embedded in every list item.
- [activity](../apps/activity.md) — where the follow and unfollow events land.
- [notifications](../apps/notifications.md) — the `notify` service that this app does not yet call.
