from __future__ import annotations

import uuid

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q

from apps.social.exceptions import (
    AlreadyBlockedError,
    CannotBlockSelfError,
    NotBlockedError,
)
from apps.social.models import Block, Follow
from core.cache import cache_delete, cache_get, cache_set, cached, params_hash

CACHE_VERSION = "v1"
BLOCKED_IDS_TTL = 60 * 10
PAIR_BLOCKED_TTL = 60 * 10


def _blocked_ids_key(user_id):
    return f"social:{CACHE_VERSION}:user:{user_id}:blocked_ids"


def _blocker_ids_key(user_id):
    return f"social:{CACHE_VERSION}:user:{user_id}:blocker_ids"


def _user_block_version_key(user_id):
    return f"social:{CACHE_VERSION}:user:{user_id}:block_version"


def _pair_key(user_a_id, user_b_id):
    # Normalize to str: ids arrive as UUID objects from the ORM and as strings
    # from request payloads, and sorting a mixed tuple raises TypeError.
    lo, hi = sorted((str(user_a_id), str(user_b_id)))
    return f"social:{CACHE_VERSION}:pair:{lo}:{hi}:blocked"


def lock_user_pair(user_a, user_b):
    """Serialize follow/block writes on the same pair, in deterministic order."""
    user_model = type(user_a)
    list(
        user_model.objects.filter(pk__in=[user_a.pk, user_b.pk])
        .order_by("pk")
        .select_for_update()
        .values_list("pk", flat=True)
    )


class BlockService:
    @classmethod
    def _invalidate_user(cls, user_id):
        cache_delete(_blocked_ids_key(user_id))
        cache_delete(_blocker_ids_key(user_id))
        curr_v = cache_get(_user_block_version_key(user_id)) or 1
        cache_set(_user_block_version_key(user_id), curr_v + 1, BLOCKED_IDS_TTL)

    @classmethod
    def _invalidate_pair(cls, user_a_id, user_b_id):
        cache_delete(_pair_key(user_a_id, user_b_id))

    @classmethod
    def _invalidate(cls, user_a_id, user_b_id):
        cls._invalidate_user(user_a_id)
        cls._invalidate_user(user_b_id)
        cls._invalidate_pair(user_a_id, user_b_id)

    @classmethod
    @transaction.atomic
    def block(cls, blocker: User, blocked: User, reason: str = "") -> Block:
        if blocker.id == blocked.id:
            raise CannotBlockSelfError("You cannot block yourself.")

        lock_user_pair(blocker, blocked)

        block, created = Block.objects.get_or_create(
            blocker=blocker,
            blocked=blocked,
            defaults={"reason": reason},
        )
        if not created:
            raise AlreadyBlockedError("User is already blocked.")

        # Do not leave pre-existing follower authority active after a block.
        Follow.objects.filter(
            Q(follower=blocker, following=blocked)
            | Q(follower=blocked, following=blocker)
        ).delete()
        from apps.social.services.follow import invalidate_follow_caches
        from apps.users.services import invalidate_user_profile

        invalidate_follow_caches(blocker, blocked)
        invalidate_user_profile(blocker.username)
        invalidate_user_profile(blocked.username)
        cls._invalidate(blocker.id, blocked.id)
        return block

    @classmethod
    @transaction.atomic
    def unblock(cls, blocker: User, blocked: User) -> bool:
        deleted, _ = Block.objects.filter(blocker=blocker, blocked=blocked).delete()
        if not deleted:
            raise NotBlockedError("User is not blocked.")

        cls._invalidate(blocker.id, blocked.id)
        return True

    @classmethod
    def has_blocked(cls, blocker: User, blocked: User) -> bool:
        if blocker.id == blocked.id:
            return False
        return Block.objects.filter(blocker=blocker, blocked=blocked).exists()

    @classmethod
    def is_blocked(cls, user_a: User, user_b: User) -> bool:
        if user_a.id == user_b.id:
            return False

        def loader():
            return Block.objects.filter(
                Q(blocker=user_a, blocked=user_b) | Q(blocker=user_b, blocked=user_a)
            ).exists()

        return cached(_pair_key(user_a.id, user_b.id), PAIR_BLOCKED_TTL, loader)

    @classmethod
    def list_blocked_by(cls, user: User):
        return Block.objects.filter(blocker=user).select_related("blocked")

    @classmethod
    def list_blockers_of(cls, user: User):
        return Block.objects.filter(blocked=user).select_related("blocker")

    @classmethod
    def blocked_user_ids(cls, user: User) -> list[uuid.UUID]:
        def loader():
            return list(
                Block.objects.filter(blocker=user).values_list("blocked_id", flat=True)
            )

        return cached(_blocked_ids_key(user.id), BLOCKED_IDS_TTL, loader)

    @classmethod
    def blocker_user_ids(cls, user: User) -> list[uuid.UUID]:
        def loader():
            return list(
                Block.objects.filter(blocked=user).values_list("blocker_id", flat=True)
            )

        return cached(_blocker_ids_key(user.id), BLOCKED_IDS_TTL, loader)

    @classmethod
    def blocked_both_ways_ids(cls, user: User) -> list[uuid.UUID]:
        return list(set(cls.blocked_user_ids(user)) | set(cls.blocker_user_ids(user)))

    @classmethod
    def exclude_blocked(cls, queryset, user: User, user_field: str = "user"):
        ids = cls.blocked_both_ways_ids(user)
        if not ids:
            return queryset
        return queryset.exclude(**{f"{user_field}_id__in": ids})

    @classmethod
    def blocked_ids_paginated(cls, user: User, page: int = 1, page_size: int = 20):
        def loader():
            offset = max(page - 1, 0) * page_size
            rows = (
                Block.objects.filter(blocker=user)
                .select_related("blocked")
                .order_by("-created_at")[offset : offset + page_size]
            )
            return [
                {
                    "user_id": b.blocked_id,
                    "username": b.blocked.username,
                    "reason": b.reason,
                    "created_at": b.created_at.isoformat(),
                }
                for b in rows
            ]

        v = cache_get(_user_block_version_key(user.id)) or 1
        key = (
            f"social:{CACHE_VERSION}:user:{user.id}:v{v}:blocked_page:"
            f"{params_hash({'page': page, 'size': page_size})}"
        )
        return cached(key, BLOCKED_IDS_TTL, loader)
