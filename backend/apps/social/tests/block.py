from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.social.models import Block
from apps.social.services.block import (
    BlockService,
    _blocked_ids_key,
    _blocker_ids_key,
    _pair_key,
)

User = get_user_model()


class BlockCachingServiceTests(TestCase):
    """
    Unit tests focused on verifying the caching and cache-invalidation
    behavior of BlockService methods.
    """

    def setUp(self):
        cache.clear()
        self.user_a = User.objects.create_user(username="alice", password="password123")
        self.user_b = User.objects.create_user(username="bob", password="password123")
        self.user_c = User.objects.create_user(
            username="charlie", password="password123"
        )

    def test_is_blocked_caches_negative_result(self):
        """is_blocked should cache False for an unblocked pair."""
        result = BlockService.is_blocked(self.user_a, self.user_b)
        self.assertFalse(result)

        # Verify key exists in cache
        cached_val = cache.get(_pair_key(self.user_a.id, self.user_b.id))
        self.assertIs(cached_val, False)

    def test_is_blocked_invalidated_on_block(self):
        """
        When user_a blocks user_b after is_blocked was cached as False,
        is_blocked must immediately return True.
        """
        # 1. Warm cache with negative result
        self.assertFalse(BlockService.is_blocked(self.user_a, self.user_b))

        # 2. Block user_b
        BlockService.block(self.user_a, self.user_b)

        # 3. is_blocked must return True (cache must have been invalidated)
        self.assertTrue(
            BlockService.is_blocked(self.user_a, self.user_b),
            "Cache was not invalidated after block(); is_blocked returned stale False.",
        )
        # Symmetry check: is_blocked(B, A) must also return True
        self.assertTrue(
            BlockService.is_blocked(self.user_b, self.user_a),
            "Symmetric is_blocked(B, A) returned stale False.",
        )

    def test_is_blocked_invalidated_on_unblock(self):
        """
        When user_a unblocks user_b after is_blocked was cached as True,
        is_blocked must immediately return False.
        """
        BlockService.block(self.user_a, self.user_b)
        self.assertTrue(BlockService.is_blocked(self.user_a, self.user_b))

        # Unblock
        BlockService.unblock(self.user_a, self.user_b)

        self.assertFalse(
            BlockService.is_blocked(self.user_a, self.user_b),
            "Cache was not invalidated after unblock(); is_blocked returned stale True.",
        )

    def test_blocked_user_ids_invalidation_on_block_and_unblock(self):
        """
        blocked_user_ids must be invalidated when a new block is created or removed.
        """
        # Warm cache when no blocks exist
        self.assertEqual(BlockService.blocked_user_ids(self.user_a), [])

        # Block user_b
        BlockService.block(self.user_a, self.user_b)
        self.assertEqual(
            BlockService.blocked_user_ids(self.user_a),
            [self.user_b.id],
            "blocked_user_ids returned stale empty list after block().",
        )

        # Unblock user_b
        BlockService.unblock(self.user_a, self.user_b)
        self.assertEqual(
            BlockService.blocked_user_ids(self.user_a),
            [],
            "blocked_user_ids returned stale list containing unblocked user.",
        )

    def test_blocker_user_ids_invalidation_on_block_and_unblock(self):
        """
        blocker_user_ids for the blocked user must be invalidated when blocked or unblocked.
        """
        # Warm cache for user_b
        self.assertEqual(BlockService.blocker_user_ids(self.user_b), [])

        # user_a blocks user_b
        BlockService.block(self.user_a, self.user_b)
        self.assertEqual(
            BlockService.blocker_user_ids(self.user_b),
            [self.user_a.id],
            "blocker_user_ids returned stale empty list after block().",
        )

        # user_a unblocks user_b
        BlockService.unblock(self.user_a, self.user_b)
        self.assertEqual(
            BlockService.blocker_user_ids(self.user_b),
            [],
            "blocker_user_ids returned stale list containing unblocked user.",
        )

    def test_blocked_ids_paginated_invalidation_on_block(self):
        """
        Tests whether blocked_ids_paginated cache is invalidated when a block is created.
        """
        # 1. Warm paginated cache with empty list
        initial = BlockService.blocked_ids_paginated(self.user_a, page=1, page_size=20)
        self.assertEqual(len(initial), 0)

        # 2. Block user_b
        BlockService.block(self.user_a, self.user_b)

        # 3. Call paginated list again
        after_block = BlockService.blocked_ids_paginated(
            self.user_a, page=1, page_size=20
        )
        self.assertEqual(
            len(after_block),
            1,
            "blocked_ids_paginated returned stale cache (0 items) after block().",
        )

    def test_blocked_ids_paginated_invalidation_on_unblock(self):
        """
        Tests whether blocked_ids_paginated cache is invalidated when a user is unblocked.
        """
        BlockService.block(self.user_a, self.user_b)
        # Warm cache with 1 item
        initial = BlockService.blocked_ids_paginated(self.user_a, page=1, page_size=20)
        self.assertEqual(len(initial), 1)

        # Unblock user_b
        BlockService.unblock(self.user_a, self.user_b)

        # Call paginated list again
        after_unblock = BlockService.blocked_ids_paginated(
            self.user_a, page=1, page_size=20
        )
        self.assertEqual(
            len(after_unblock),
            0,
            "blocked_ids_paginated returned stale cache (1 item) after unblock().",
        )


class BlockAPICachingTests(APITestCase):
    """
    Integration tests verifying cache consistency across REST API endpoints.
    """

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user_a = User.objects.create_user(username="alice", password="password123")
        self.user_b = User.objects.create_user(username="bob", password="password123")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.user_a)}"
        )

    def test_list_blocked_view_caching_after_block_and_unblock(self):
        """
        GET /api/v1/social/blocks/list/ must immediately reflect blocks and unblocks,
        without returning stale cached pages.
        """
        list_url = reverse("list-blocked")

        # 1. Warm cache: initially empty
        res_empty = self.client.get(list_url)
        self.assertEqual(res_empty.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_empty.data), 0)

        # 2. Block user_b via API
        block_url = reverse("block-user")
        res_block = self.client.post(block_url, {"user_id": self.user_b.id})
        self.assertEqual(res_block.status_code, status.HTTP_201_CREATED)

        # 3. GET list again -> must show user_b
        res_after_block = self.client.get(list_url)
        self.assertEqual(
            len(res_after_block.data),
            1,
            "list_blocked_view returned stale empty list after block!",
        )

        # 4. Unblock user_b via API
        unblock_url = reverse("unblock-user", args=[self.user_b.id])
        res_unblock = self.client.delete(unblock_url)
        self.assertEqual(res_unblock.status_code, status.HTTP_204_NO_CONTENT)

        # 5. GET list again -> must be empty
        res_after_unblock = self.client.get(list_url)
        self.assertEqual(
            len(res_after_unblock.data),
            0,
            "list_blocked_view returned stale list containing unblocked user!",
        )

    def test_block_status_view_consistency(self):
        """
        GET /api/v1/social/blocks/<id>/status/ must maintain internal consistency
        between is_blocked (cached) and has_blocked (uncached).
        """
        status_url = reverse("block-status", args=[self.user_b.id])

        # 1. Warm cache when not blocked
        res1 = self.client.get(status_url)
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertFalse(res1.data["is_blocked"])
        self.assertFalse(res1.data["has_blocked"])

        # 2. Block user_b
        BlockService.block(self.user_a, self.user_b)

        # 3. Check status: both is_blocked and has_blocked must be True
        res2 = self.client.get(status_url)
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertTrue(
            res2.data["has_blocked"], "has_blocked should be True after blocking."
        )
        self.assertTrue(
            res2.data["is_blocked"],
            "is_blocked returned stale False while has_blocked is True!",
        )
