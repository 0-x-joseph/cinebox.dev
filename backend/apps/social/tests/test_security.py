"""Regressions discovered through the real PostgreSQL/Redis API lab."""

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.media.models import Media
from apps.social.models import Block, Follow
from apps.social.services.block import BlockService
from apps.users.models import User
from apps.watchlists.models import WatchlistItem
from apps.watchlists.services import WatchlistService


class PrivacyBoundaryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.owner = User.objects.create_user(username="owner", password="testpass")
        self.attacker = User.objects.create_user(
            username="attacker", password="testpass"
        )
        self.client = APIClient()
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.attacker)}"
        )
        self.media = Media.objects.create(
            tmdb_id=990001, media_type="movie", title="Lab"
        )

    def test_blocked_account_cannot_follow_blocker(self):
        BlockService.block(self.owner, self.attacker, reason="Private author note")
        response = self.client.post(reverse("toggle-follow", args=[self.owner.pk]))
        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(
            Follow.objects.filter(follower=self.attacker, following=self.owner).exists()
        )

    def test_blocker_cannot_follow_blocked_account(self):
        BlockService.block(self.attacker, self.owner)
        response = self.client.post(reverse("toggle-follow", args=[self.owner.pk]))
        self.assertEqual(response.status_code, 403, response.data)

    def test_block_removes_existing_follows_in_both_directions(self):
        Follow.objects.create(follower=self.attacker, following=self.owner)
        Follow.objects.create(follower=self.owner, following=self.attacker)
        BlockService.block(self.owner, self.attacker)
        self.assertFalse(Follow.objects.exists())
        for user in (self.owner, self.attacker):
            user.refresh_from_db()
            self.assertEqual((user.followers_count, user.following_count), (0, 0))

    def test_blocker_note_only_visible_to_its_author(self):
        BlockService.block(self.owner, self.attacker, reason="PRIVATE-NOTE")
        response = self.client.get(reverse("list-blockers"))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("reason", response.data[0])
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.owner)}"
        )
        response = self.client.get(reverse("list-blocked"))
        self.assertEqual(response.data[0]["reason"], "PRIVATE-NOTE")

    def test_existing_legacy_follow_does_not_override_block_for_private_reads(self):
        wl = WatchlistService.create_watchlist(
            self.owner, "Restricted", visibility="followers_only"
        )
        Follow.objects.create(follower=self.attacker, following=self.owner)
        # Simulate a legacy/inconsistent pair without invoking the repaired service.
        Block.objects.create(blocker=self.owner, blocked=self.attacker)
        for path in (
            reverse("watchlists:watchlist-detail", args=[wl.pk]),
            reverse("watchlists:watchlist-items", args=[wl.pk]),
            reverse("watchlists:watchlist-stats", args=[wl.pk]),
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 403, response.data)

    def test_cached_user_lists_revalidate_visibility_for_every_viewer(self):
        wl = WatchlistService.create_watchlist(
            self.owner, "No longer public", visibility="public"
        )
        self.assertIn(
            wl.pk,
            [
                row.pk
                for row in WatchlistService.get_user_watchlists(
                    self.owner, self.attacker
                )
            ],
        )
        WatchlistService.update_watchlist(self.owner, wl.pk, visibility="private")
        self.assertNotIn(
            wl.pk,
            [
                row.pk
                for row in WatchlistService.get_user_watchlists(
                    self.owner, self.attacker
                )
            ],
        )

    def test_cached_by_media_revalidates_for_guests_and_users(self):
        for viewer in (None, self.attacker):
            with self.subTest(viewer=viewer):
                cache.clear()
                wl = WatchlistService.create_watchlist(
                    self.owner, f"Public {viewer}", visibility="public"
                )
                WatchlistItem.objects.create(watchlist=wl, media=self.media)
                self.assertIn(
                    wl.pk,
                    [
                        row.pk
                        for row in WatchlistService.get_watchlists_containing(
                            self.media, viewer
                        )
                    ],
                )
                WatchlistService.update_watchlist(
                    self.owner, wl.pk, visibility="private"
                )
                self.assertNotIn(
                    wl.pk,
                    [
                        row.pk
                        for row in WatchlistService.get_watchlists_containing(
                            self.media, viewer
                        )
                    ],
                )

    def test_cached_follower_collections_revoke_after_unfollow_and_block(self):
        for revoke in ("unfollow", "block"):
            with self.subTest(revoke=revoke):
                cache.clear()
                Follow.objects.filter(
                    follower=self.attacker, following=self.owner
                ).delete()
                Block.objects.all().delete()
                Follow.objects.create(follower=self.attacker, following=self.owner)
                wl = WatchlistService.create_watchlist(
                    self.owner, revoke, visibility="followers_only"
                )
                WatchlistItem.objects.create(watchlist=wl, media=self.media)
                WatchlistService.get_user_watchlists(self.owner, self.attacker)
                WatchlistService.get_watchlists_containing(self.media, self.attacker)
                if revoke == "unfollow":
                    Follow.objects.filter(
                        follower=self.attacker, following=self.owner
                    ).delete()
                else:
                    BlockService.block(self.owner, self.attacker)
                self.assertNotIn(
                    wl.pk,
                    [
                        row.pk
                        for row in WatchlistService.get_user_watchlists(
                            self.owner, self.attacker
                        )
                    ],
                )
                self.assertNotIn(
                    wl.pk,
                    [
                        row.pk
                        for row in WatchlistService.get_watchlists_containing(
                            self.media, self.attacker
                        )
                    ],
                )
