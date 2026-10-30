import uuid
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.social.models import Follow

User = get_user_model()


class SocialAPITests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.user1 = User.objects.create_user(
            username="user1", password="test1234", display_name="User One"
        )
        self.user2 = User.objects.create_user(
            username="user2", password="test1234", display_name="User Two"
        )
        self.user3 = User.objects.create_user(
            username="user3", password="test1234", display_name="User Three"
        )
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self._get_token(self.user1)}"
        )
        self._auth_header = f"Bearer {self._get_token(self.user1)}"
        cache.clear()

    def _get_token(self, user):
        return str(AccessToken.for_user(user))

    def _auth_as(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self._get_token(user)}")

    def _follow_url(self, target_id):
        return reverse("toggle-follow", args=[target_id])

    def _following_list_url(self, username):
        return reverse("following-list", args=[username])

    def _follower_list_url(self, username):
        return reverse("follower-list", args=[username])

    def _followers_count_url(self, username):
        return reverse("follwers-count", args=[username])

    def _following_count_url(self, username):
        return reverse("following-count", args=[username])

    # --- toggle_follow ---

    def test_toggle_follow_success(self):
        res = self.client.post(self._follow_url(self.user2.id))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "followed")
        self.assertTrue(
            Follow.objects.filter(follower=self.user1, following=self.user2).exists()
        )

    def test_toggle_follow_unfollow(self):
        self.client.post(self._follow_url(self.user2.id))
        res = self.client.post(self._follow_url(self.user2.id))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["status"], "unfollowed")
        self.assertFalse(
            Follow.objects.filter(follower=self.user1, following=self.user2).exists()
        )

    def test_toggle_follow_idempotent(self):
        self.client.post(self._follow_url(self.user2.id))
        self.client.post(self._follow_url(self.user2.id))
        self.client.post(self._follow_url(self.user2.id))
        self.assertEqual(
            Follow.objects.filter(follower=self.user1, following=self.user2).count(),
            1,
        )

    def test_toggle_follow_self_returns_validation_error(self):
        url = self._follow_url(self.user1.id)
        res = self.client.post(url)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_toggle_follow_nonexistent_user(self):
        res = self.client.post(self._follow_url(str(uuid.uuid4())))
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_toggle_follow_unauthenticated(self):
        self.client.credentials()
        res = self.client.post(self._follow_url(self.user2.id))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_toggle_follow_creates_activity(self):
        res = self.client.post(self._follow_url(self.user2.id))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        from apps.activity.models import Activity

        self.assertTrue(Activity.objects.filter(event_type="followed_user").exists())

    def test_toggle_follow_unfollow_creates_activity(self):
        self.client.post(self._follow_url(self.user2.id))
        self.client.post(self._follow_url(self.user2.id))
        from apps.activity.models import Activity

        self.assertTrue(Activity.objects.filter(event_type="unfollowed_user").exists())

    # --- following_list ---

    def test_following_list_empty(self):
        res = self.client.get(self._following_list_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["results"]), 0)

    def test_following_list_populated(self):
        self.client.post(self._follow_url(self.user2.id))
        res = self.client.get(self._following_list_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["results"]), 1)
        self.assertEqual(res.data["results"][0]["following"]["username"], "user2")

    def test_following_list_unauthenticated(self):
        self.client.credentials()
        res = self.client.get(self._following_list_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_following_list_nonexistent_user(self):
        res = self.client.get(self._following_list_url("ghost"))
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_following_list_pagination(self):
        for i in range(25):
            u = User.objects.create_user(username=f"target_{i}", password="test1234")
            Follow.objects.create(follower=self.user1, following=u)
        res = self.client.get(self._following_list_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["results"]), 20)
        self.assertIn("next", res.data)
        self.assertIn("previous", res.data)
        self.assertIn("count", res.data)
        self.assertEqual(res.data["count"], 25)

    def test_following_list_includes_created_at(self):
        self.client.post(self._follow_url(self.user2.id))
        res = self.client.get(self._following_list_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("created_at", res.data["results"][0])

    # --- follower_list ---

    def test_follower_list_empty(self):
        res = self.client.get(self._follower_list_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["results"]), 0)

    def test_follower_list_populated(self):
        self._auth_as(self.user2)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self._get_token(self.user1)}"
        )
        self.client.post(self._follow_url(self.user2.id))
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self._get_token(self.user2)}"
        )
        res = self.client.get(self._follower_list_url(self.user2.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["results"]), 1)
        self.assertEqual(res.data["results"][0]["follower"]["username"], "user1")

    def test_follower_list_unauthenticated(self):
        self.client.credentials()
        res = self.client.get(self._follower_list_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_follower_list_nonexistent_user(self):
        res = self.client.get(self._follower_list_url("ghost"))
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # --- followers_count ---

    def test_followers_count_zero(self):
        res = self.client.get(self._followers_count_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["followers"], 0)

    def test_followers_count_increments_on_follow(self):
        self.client.post(self._follow_url(self.user2.id))
        self.user2.refresh_from_db()
        res = self.client.get(self._followers_count_url(self.user2.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["followers"], 1)
        self.assertEqual(self.user2.followers_count, 1)

    def test_followers_count_decrements_on_unfollow(self):
        self.client.post(self._follow_url(self.user2.id))
        self.client.post(self._follow_url(self.user2.id))
        self.user2.refresh_from_db()
        res = self.client.get(self._followers_count_url(self.user2.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["followers"], 0)
        self.assertEqual(self.user2.followers_count, 0)

    def test_followers_count_unauthenticated(self):
        self.client.credentials()
        res = self.client.get(self._followers_count_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_followers_count_nonexistent_user(self):
        res = self.client.get(self._followers_count_url("ghost"))
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # --- following_count ---

    def test_following_count_zero(self):
        res = self.client.get(self._following_count_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["following"], 0)

    def test_following_count_increments_on_follow(self):
        self.client.post(self._follow_url(self.user2.id))
        self.user1.refresh_from_db()
        res = self.client.get(self._following_count_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["following"], 1)
        self.assertEqual(self.user1.following_count, 1)

    def test_following_count_decrements_on_unfollow(self):
        self.client.post(self._follow_url(self.user2.id))
        self.client.post(self._follow_url(self.user2.id))
        res = self.client.get(self._following_count_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["following"], 0)
        self.assertEqual(self.user1.following_count, 0)

    def test_following_count_unauthenticated(self):
        self.client.credentials()
        res = self.client.get(self._following_count_url(self.user1.username))
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_following_count_nonexistent_user(self):
        res = self.client.get(self._following_count_url("ghost"))
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    # --- Multi-user follow ---

    def test_follow_multiple_users(self):
        self.client.post(self._follow_url(self.user2.id))
        url3 = self._follow_url(self.user3.id)
        self.client.post(url3)
        self.user1.refresh_from_db()
        self.user2.refresh_from_db()
        self.user3.refresh_from_db()
        self.assertEqual(self.user1.following_count, 2)
        self.assertEqual(self.user2.followers_count, 1)
        self.assertEqual(self.user3.followers_count, 1)

    def test_follower_following_counts_consistent(self):
        self.client.post(self._follow_url(self.user2.id))
        self.user1.refresh_from_db()
        self.user2.refresh_from_db()
        self.assertEqual(self.user1.following_count, 1)
        self.assertEqual(self.user1.followers_count, 0)
        self.assertEqual(self.user2.following_count, 0)
        self.assertEqual(self.user2.followers_count, 1)

    def test_toggle_follow_switches_to_unfollow(self):
        self.client.post(self._follow_url(self.user2.id))
        self.user1.refresh_from_db()
        self.user2.refresh_from_db()
        self.assertEqual(
            Follow.objects.filter(follower=self.user1, following=self.user2).count(),
            1,
        )
        self.assertEqual(self.user1.following_count, 1)
        self.assertEqual(self.user2.followers_count, 1)

        self.client.post(self._follow_url(self.user2.id))
        self.user1.refresh_from_db()
        self.user2.refresh_from_db()
        self.assertEqual(
            Follow.objects.filter(follower=self.user1, following=self.user2).count(),
            0,
        )
        self.assertEqual(self.user1.following_count, 0)
        self.assertEqual(self.user2.followers_count, 0)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
)
class SocialCacheTests(APITestCase):
    def setUp(self):

        self.client = APIClient()
        self.user1 = User.objects.create_user(
            username="cache1", password="test1234", display_name="Cache One"
        )
        self.user2 = User.objects.create_user(
            username="cache2", password="test1234", display_name="Cache Two"
        )
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {str(AccessToken.for_user(self.user1))}"
        )
        cache.clear()

    def test_following_list_serves_stale_until_toggle_invalidates(self):
        url = reverse("following-list", args=["cache1"])
        first = self.client.get(url)
        self.assertEqual(len(first.data["results"]), 0)
        Follow.objects.create(follower=self.user1, following=self.user2)
        second = self.client.get(url)
        self.assertEqual(len(second.data["results"]), 0)

    def test_toggle_invalidates_both_parties_lists(self):
        self.client.get(reverse("following-list", args=["cache1"]))
        self.client.get(reverse("follower-list", args=["cache2"]))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("toggle-follow", args=[self.user2.id]))
        following = self.client.get(reverse("following-list", args=["cache1"]))
        followers = self.client.get(reverse("follower-list", args=["cache2"]))
        self.assertEqual(len(following.data["results"]), 1)
        self.assertEqual(
            following.data["results"][0]["following"]["username"], "cache2"
        )
        self.assertEqual(len(followers.data["results"]), 1)
        self.assertEqual(followers.data["results"][0]["follower"]["username"], "cache1")

    def test_unfollow_invalidates_lists(self):
        self.client.post(reverse("toggle-follow", args=[self.user2.id]))
        self.client.get(reverse("following-list", args=["cache1"]))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("toggle-follow", args=[self.user2.id]))
        self.assertEqual(
            len(
                self.client.get(reverse("following-list", args=["cache1"])).data[
                    "results"
                ]
            ),
            0,
        )

    def test_cache_failure_falls_back_to_database(self):
        self.client.post(reverse("toggle-follow", args=[self.user2.id]))
        with patch("core.cache.cache") as mock_cache:
            mock_cache.get.side_effect = Exception("redis down")
            mock_cache.set.side_effect = Exception("redis down")
            response = self.client.get(reverse("following-list", args=["cache1"]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)
