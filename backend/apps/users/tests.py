from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken
from unittest.mock import patch

from apps.users.views.auth import create_reset_token

User = get_user_model()


class APIAuthMixin:
    def _get_token(self, user):
        return str(AccessToken.for_user(user))

    def _get_refresh_token(self, user):
        return str(RefreshToken.for_user(user))

    def _auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self._get_token(user)}")


class RegisterAPITests(APIAuthMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.register_url = reverse("register")

    def test_register_success(self):
        response = self.client.post(
            self.register_url,
            {
                "username": "newuser",
                "email": "newuser@example.com",
                "password": "test1234",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(username="newuser")
        self.assertTrue(user.check_password("test1234"))

    def test_register_duplicate_username(self):
        User.objects.create_user(username="taken", email="taken@example.com", password="test1234")
        response = self.client.post(
            self.register_url,
            {
                "username": "taken",
                "email": "other@example.com",
                "password": "test1234",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_missing_fields(self):
        response = self.client.post(
            self.register_url, {"username": "nopassword"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_password_not_returned(self):
        response = self.client.post(
            self.register_url,
            {
                "username": "secret",
                "email": "secret@example.com",
                "password": "test1234",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("password", response.data)


class TokenAPITests(APIAuthMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.token_url = "/api/v1/auth/token/"
        self.token_refresh_url = "/api/v1/auth/token/refresh/"
        self.token_verify_url = "/api/v1/auth/token/verify/"
        self.user = User.objects.create_user(
            username="tokenuser", email="token@example.com", password="test1234"
        )

    def test_obtain_token_success(self):
        response = self.client.post(
            self.token_url,
            {"username": "tokenuser", "password": "test1234"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_obtain_token_invalid_credentials(self):
        response = self.client.post(
            self.token_url,
            {"username": "tokenuser", "password": "wrongpassword"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_token_success(self):
        refresh = self._get_refresh_token(self.user)
        response = self.client.post(
            self.token_refresh_url, {"refresh": refresh}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)

    def test_refresh_token_invalid(self):
        response = self.client.post(
            self.token_refresh_url, {"refresh": "not-a-token"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_token_blacklisted(self):
        refresh_token = RefreshToken.for_user(self.user)
        refresh_token.blacklist()
        response = self.client.post(
            self.token_refresh_url, {"refresh": str(refresh_token)}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_verify_token_success(self):
        token = self._get_token(self.user)
        response = self.client.post(
            self.token_verify_url, {"token": token}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_verify_token_invalid(self):
        response = self.client.post(
            self.token_verify_url, {"token": "not-a-token"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class LogoutAPITests(APIAuthMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.logout_url = reverse("logout")
        self.token_refresh_url = "/api/v1/auth/token/refresh/"
        self.user = User.objects.create_user(
            username="logoutuser", email="logout@example.com", password="test1234"
        )

    def test_logout_success(self):
        self._auth(self.user)
        refresh = self._get_refresh_token(self.user)
        response = self.client.post(
            self.logout_url, {"refresh": refresh}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_logout_blacklists_token(self):
        self._auth(self.user)
        refresh = self._get_refresh_token(self.user)
        self.client.post(self.logout_url, {"refresh": refresh}, format="json")
        response = self.client.post(
            self.token_refresh_url, {"refresh": refresh}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_missing_refresh(self):
        self._auth(self.user)
        response = self.client.post(self.logout_url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_logout_invalid_refresh(self):
        self._auth(self.user)
        response = self.client.post(
            self.logout_url, {"refresh": "not-a-token"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_logout_unauthenticated(self):
        response = self.client.post(self.logout_url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class PasswordResetAPITests(APIAuthMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.forgot_password_url = reverse("forgot-password")
        self.reset_password_url = reverse("reset-password")
        self.token_url = "/api/v1/auth/token/"
        self.user = User.objects.create_user(
            username="resetuser", email="reset@example.com", password="oldpassword"
        )

    def test_forgot_password_existing_email(self):
        response = self.client.post(
            self.forgot_password_url, {"email": "reset@example.com"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("reset_token", response.data)

    def test_forgot_password_unknown_email(self):
        response = self.client.post(
            self.forgot_password_url, {"email": "nobody@example.com"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertNotIn("reset_token", response.data)

    def test_forgot_password_missing_email(self):
        response = self.client.post(self.forgot_password_url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reset_password_success(self):
        reset_token = create_reset_token(self.user)
        response = self.client.post(
            self.reset_password_url,
            {
                "reset_token": reset_token,
                "password": "newpassword",
                "confirm_password": "newpassword",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("newpassword"))

    def test_reset_password_allows_login_with_new_password(self):
        reset_token = create_reset_token(self.user)
        self.client.post(
            self.reset_password_url,
            {
                "reset_token": reset_token,
                "password": "newpassword",
                "confirm_password": "newpassword",
            },
            format="json",
        )
        response = self.client.post(
            self.token_url,
            {"username": "resetuser", "password": "newpassword"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_reset_password_missing_token(self):
        response = self.client.post(
            self.reset_password_url,
            {"password": "new", "confirm_password": "new"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reset_password_mismatched_passwords(self):
        reset_token = create_reset_token(self.user)
        response = self.client.post(
            self.reset_password_url,
            {
                "reset_token": reset_token,
                "password": "newpassword",
                "confirm_password": "different",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reset_password_invalid_token(self):
        response = self.client.post(
            self.reset_password_url,
            {
                "reset_token": "not-a-token",
                "password": "newpassword",
                "confirm_password": "newpassword",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reset_password_wrong_token_type(self):
        access_token = self._get_token(self.user)
        response = self.client.post(
            self.reset_password_url,
            {
                "reset_token": access_token,
                "password": "newpassword",
                "confirm_password": "newpassword",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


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
        self.assertFalse(self.user.is_verified)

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
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_get_user_unauthenticated(self):
        response = self.client.get(self._user_url("target"))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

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
        self.client.patch(
            reverse("me"), {"display_name": "New Name"}, format="json"
        )
        third = self.client.get(self._profile_url("cacheuser"))
        self.assertEqual(third.data["display_name"], "New Name")

    def test_username_change_invalidates_both_keys(self):
        self._auth(self.user)
        self.client.get(self._profile_url("cacheuser"))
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
        self._auth(self.user)
        private = self.client.get(self._profile_url("flipuser"))
        self.assertEqual(private.status_code, status.HTTP_204_NO_CONTENT)
        self._auth(target)
        self.client.patch(reverse("me"), {"is_private": False}, format="json")
        self._auth(self.user)
        public = self.client.get(self._profile_url("flipuser"))
        self.assertEqual(public.status_code, status.HTTP_200_OK)

    def test_toggle_follow_invalidates_both_profiles(self):
        self._auth(self.user)
        before_target = self.client.get(self._profile_url("otheruser"))
        before_self = self.client.get(self._profile_url("cacheuser"))
        self.assertEqual(before_target.data["followers_count"], 0)
        self.assertEqual(before_self.data["following_count"], 0)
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
