from __future__ import annotations

import uuid

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q

from apps.social.exceptions import (
    AlreadyBlockedError,
    CannotBlockSelfError,
    NotBlockedError,
)
from apps.social.models import Block, Follow
from apps.social.services.common import lock_user_pair
from apps.social.services.follow import FollowService
from core.cache import (
    CACHE_VERSION,
    cache_delete,
    cache_get,
    cache_set,
    cached,
    params_hash,
)

User = get_user_model()
BLOCKED_IDS_TTL = 60 * 10
PAIR_BLOCKED_TTL = 60 * 10


def _blocked_ids_key(user_id):
    return f"social:{CACHE_VERSION}:user:{user_id}:blocked_ids"


def _blocker_ids_key(user_id):
    return f"social:{CACHE_VERSION}:user:{user_id}:blocker_ids"


def _user_block_version_key(user_id):
    return f"social:{CACHE_VERSION}:user:{user_id}:block_version"


def _pair_key(user_a_id, user_b_id):
    lo, hi = sorted((str(user_a_id), str(user_b_id)))
    return f"social:{CACHE_VERSION}:pair:{lo}:{hi}:blocked"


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

        Follow.objects.filter(
            Q(follower=blocker, following=blocked)
            | Q(follower=blocked, following=blocker)
        ).delete()
        FollowService.invalidate_follow_caches(blocker, blocked)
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
    def get_blockers(cls, user: User):
        return [
            {
                "user_id": block.blocker_id,
                "username": block.blocker.username,
                "created_at": block.created_at.isoformat(),
            }
            for block in cls.list_blockers_of(user)
        ]

    @classmethod
    def get_status(cls, user: User, target: User):
        return {
            "user_id": target.id,
            "is_blocked": cls.is_blocked(user, target),
            "has_blocked": cls.has_blocked(user, target),
            "is_blocked_by": cls.has_blocked(target, user),
        }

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
                    "user_id": b.blocked.id,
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
