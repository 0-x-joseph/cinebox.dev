from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

User = get_user_model()


class APIAuthMixin:
    def _get_token(self, user):
        return str(AccessToken.for_user(user))

    def _get_refresh_token(self, user):
        return str(RefreshToken.for_user(user))

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self._get_token(user)}")


class MeAPITests(APIAuthMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.me_url = reverse("me")
        self.user = User.objects.create_user(
            username="meuser", email="me@example.com", password="test1234"
        )

    def test_me_get_authenticated(self):
        self._auth(self.user)
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "meuser")
        self.assertEqual(response.data["email"], "me@example.com")
        for field in [
            "id",
            "username",
            "display_name",
            "email",
            "avatar",
            "bio",
            "is_private",
            "language",
            "timezone",
            "followers_count",
            "created_at",
        ]:
            self.assertIn(field, response.data)

    def test_me_get_unauthenticated(self):
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_patch_updates_fields(self):
        self._auth(self.user)
        response = self.client.patch(
            self.me_url,
            {
                "display_name": "New Name",
                "bio": "My new bio",
                "language": "fr",
                "timezone": "Europe/Paris",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.display_name, "New Name")
        self.assertEqual(self.user.bio, "My new bio")
        self.assertEqual(self.user.language, "fr")
        self.assertEqual(self.user.timezone, "Europe/Paris")

    def test_me_patch_read_only_fields_ignored(self):
        self._auth(self.user)
        response = self.client.patch(
            self.me_url,
            {"followers_count": 999, "is_verified": True},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.followers_count, 0)
        # is_verified is derived from allauth, not a writable column, so the
        # PATCH value is ignored and the flag still reflects email state.
        response = self.client.get(self.me_url)
        self.assertFalse(response.data["is_verified"])

    def test_is_verified_reflects_email_verification(self):
        from allauth.account.models import EmailAddress

        self._auth(self.user)
        response = self.client.get(self.me_url)
        self.assertFalse(response.data["is_verified"])

        EmailAddress.objects.create(
            user=self.user, email=self.user.email, verified=True, primary=True
        )
        response = self.client.get(self.me_url)
        self.assertTrue(response.data["is_verified"])

    def test_is_verified_cannot_be_set_by_patch(self):
        self._auth(self.user)
        response = self.client.patch(self.me_url, {"is_verified": True}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response = self.client.get(self.me_url)
        self.assertFalse(response.data["is_verified"])

    def test_first_and_last_name_included_in_response(self):
        self.user.first_name = "Ada"
        self.user.last_name = "Lovelace"
        self.user.save(update_fields=["first_name", "last_name"])
        self._auth(self.user)
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["first_name"], "Ada")
        self.assertEqual(response.data["last_name"], "Lovelace")

    def test_me_patch_invalid_data(self):
        self._auth(self.user)
        response = self.client.patch(
            self.me_url,
            {"display_name": "x" * 51},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_me_patch_unauthenticated(self):
        response = self.client.patch(
            self.me_url, {"display_name": "Hacker"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class UserRetrievalAPITests(APIAuthMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="viewer", email="viewer@example.com", password="test1234"
        )
        self.target = User.objects.create_user(
            username="target",
            email="target@example.com",
            password="test1234",
            display_name="The Target",
            bio="public bio",
        )
        self.private_user = User.objects.create_user(
            username="private", email="private@example.com", password="test1234"
        )
        self.private_user.is_private = True
        self.private_user.save()

    def _user_url(self, username):
        return reverse("get-user", args=[username])

    def test_get_public_user(self):
        self._auth(self.user)
        response = self.client.get(self._user_url("target"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "target")
        self.assertEqual(response.data["display_name"], "The Target")
        self.assertNotIn("email", response.data)

    def test_get_user_not_found(self):
        self._auth(self.user)
        response = self.client.get(self._user_url("ghost"))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_get_private_user(self):
        self._auth(self.user)
        response = self.client.get(self._user_url("private"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "private")
        self.assertNotIn("email", response.data)

    def test_get_user_unauthenticated(self):
        response = self.client.get(self._user_url("target"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "target")


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
)
class UserCacheTests(APIAuthMixin, APITestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="cacheuser",
            email="cache@example.com",
            password="test1234",
            display_name="Old Name",
        )
        self.other = User.objects.create_user(
            username="otheruser", email="other@example.com", password="test1234"
        )

    def _profile_url(self, username):
        return reverse("get-user", args=[username])

    def test_profile_serves_stale_until_patch_invalidates(self):
        self._auth(self.user)
        first = self.client.get(self._profile_url("cacheuser"))
        self.assertEqual(first.data["display_name"], "Old Name")
        User.objects.filter(username="cacheuser").update(display_name="Direct")
        second = self.client.get(self._profile_url("cacheuser"))
        self.assertEqual(second.data["display_name"], "Old Name")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.patch(
                reverse("me"), {"display_name": "New Name"}, format="json"
            )
        third = self.client.get(self._profile_url("cacheuser"))
        self.assertEqual(third.data["display_name"], "New Name")

    def test_username_change_invalidates_both_keys(self):
        self._auth(self.user)
        self.client.get(self._profile_url("cacheuser"))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.patch(reverse("me"), {"username": "renamed"}, format="json")
        renamed = self.client.get(self._profile_url("renamed"))
        self.assertEqual(renamed.status_code, status.HTTP_200_OK)
        gone = self.client.get(self._profile_url("cacheuser"))
        self.assertEqual(gone.status_code, status.HTTP_404_NOT_FOUND)

    def test_privacy_flip_invalidates_marker(self):
        target = User.objects.create_user(
            username="flipuser", email="flip@example.com", password="test1234"
        )
        target.is_private = True
        target.save()
        private = self.client.get(self._profile_url("flipuser"))
        self.assertEqual(private.status_code, status.HTTP_401_UNAUTHORIZED)
        self._auth(target)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.patch(reverse("me"), {"is_private": False}, format="json")
        self.client.credentials()
        public = self.client.get(self._profile_url("flipuser"))
        self.assertEqual(public.status_code, status.HTTP_200_OK)

    def test_toggle_follow_invalidates_both_profiles(self):
        self._auth(self.user)
        before_target = self.client.get(self._profile_url("otheruser"))
        before_self = self.client.get(self._profile_url("cacheuser"))
        self.assertEqual(before_target.data["followers_count"], 0)
        self.assertEqual(before_self.data["following_count"], 0)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("toggle-follow", args=[self.other.id]))
        after_target = self.client.get(self._profile_url("otheruser"))
        after_self = self.client.get(self._profile_url("cacheuser"))
        self.assertEqual(after_target.data["followers_count"], 1)
        self.assertEqual(after_self.data["following_count"], 1)

    def test_cache_failure_falls_back_to_database(self):
        self._auth(self.user)
        with patch("core.cache.cache") as mock_cache:
            mock_cache.get.side_effect = Exception("redis down")
            mock_cache.set.side_effect = Exception("redis down")
            response = self.client.get(self._profile_url("cacheuser"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "cacheuser")
