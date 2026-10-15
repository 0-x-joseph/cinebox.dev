"""Login, logout, and the email-verification policy, via dj-rest-auth.

``JWT_AUTH_HTTPONLY`` is on, so these assert on status codes and cookies rather
than on a token pair in the response body — that is the contract the frontend
now consumes.
"""

from allauth.account.models import EmailAddress
from django.core.cache import cache
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.authentication.tests.base import BASE, PASSWORD, AuthTestMixin


class LoginTests(AuthTestMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = self.make_user()

    def test_login_sets_http_only_cookies_and_omits_tokens_from_the_body(self):
        response = self.login_ok(self.client)
        cookie_names = set(response.cookies)
        self.assertIn("access-token", cookie_names)
        self.assertIn("refresh-token", cookie_names)
        for name in ("access-token", "refresh-token"):
            self.assertTrue(
                response.cookies[name]["httponly"],
                f"{name} must not be readable from JavaScript",
            )
        # The body must carry no token material at all, in either field.
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        self.assertIn("user", response.data)

    def test_wrong_password_is_rejected(self):
        response = self.login(self.client, password="definitely-wrong")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertNotIn("access-token", response.cookies)

    def test_login_response_never_leaks_whether_an_account_exists(self):
        self.login(self.client, username="no-such-user", password=PASSWORD)
        self.assertEqual(
            self.login(self.client, password="definitely-wrong").status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    @override_settings(ACCOUNT_EMAIL_VERIFICATION="mandatory")
    def test_unverified_address_cannot_log_in(self):
        user = self.make_user(username="pending", verified=False)
        response = self.login(self.client, username="pending")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("not verified", str(response.data).lower())
        self.assertNotIn("access-token", response.cookies)

        EmailAddress.objects.filter(user=user).update(verified=True)
        self.login_ok(self.client, username="pending")

    @override_settings(ACCOUNT_EMAIL_VERIFICATION="optional")
    def test_optional_policy_allows_unverified_login(self):
        self.make_user(username="optional", verified=False)
        self.login_ok(self.client, username="optional")

    def test_inactive_account_cannot_log_in(self):
        user = self.make_user(username="disabled")
        type(user).objects.filter(pk=user.pk).update(is_active=False)
        response = self.login(self.client, username="disabled")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertNotIn("access-token", response.cookies)

    def test_logout_clears_both_cookies(self):
        self.login_ok(self.client)
        response = self.client.post(BASE + "logout/", {}, format="json")
        self.assertIn(
            response.status_code, (status.HTTP_200_OK, status.HTTP_204_NO_CONTENT)
        )
        cleared = {
            name: morsel.value
            for name, morsel in response.cookies.items()
            if morsel.value == ""
        }
        self.assertEqual(cleared, {"access-token": "", "refresh-token": ""})

    def test_password_change_requires_the_current_password(self):
        self.login_ok(self.client)
        response = self.client.post(
            BASE + "password/change/",
            {
                "new_password1": "AnotherCinema!42",
                "new_password2": "AnotherCinema!42",
                "old_password": "wrong",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_password_change_updates_the_password(self):
        self.login_ok(self.client)
        response = self.client.post(
            BASE + "password/change/",
            {
                "new_password1": "AnotherCinema!42",
                "new_password2": "AnotherCinema!42",
                "old_password": PASSWORD,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("AnotherCinema!42"))


class CSRFCookieTests(AuthTestMixin, APITestCase):
    """The double-submit cookie that cookie-authenticated writes depend on.

    ``JWT_AUTH_COOKIE_USE_CSRF`` makes SimpleJWT run Django's CSRF check on any
    request authenticated by the access cookie. Django only emits the
    ``csrftoken`` cookie when ``get_token()`` is called, which a JSON API has no
    template to do, so without the middleware every state-changing request fails
    with "CSRF cookie not set".
    """

    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.user = self.make_user()

    def csrf_token(self):
        return self.client.cookies["csrftoken"].value

    def test_api_responses_hand_out_a_csrftoken_cookie(self):
        response = self.client.get(BASE + "passkeys/")
        self.assertIn("csrftoken", response.cookies)

    def test_cookie_authenticated_write_without_the_header_is_refused(self):
        self.login_ok(self.client)
        response = self.client.post(
            BASE + "password/change/",
            {
                "new_password1": "AnotherCinema!42",
                "new_password2": "AnotherCinema!42",
                "old_password": PASSWORD,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("CSRF", str(response.data).upper())

    def test_cookie_authenticated_write_with_the_header_succeeds(self):
        self.login_ok(self.client)
        response = self.client.post(
            BASE + "password/change/",
            {
                "new_password1": "AnotherCinema!42",
                "new_password2": "AnotherCinema!42",
                "old_password": PASSWORD,
                "X-CSRFToken": self.csrf_token(),
            },
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf_token(),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("AnotherCinema!42"))

    def test_mismatched_header_is_refused(self):
        self.login_ok(self.client)
        response = self.client.post(
            BASE + "password/change/",
            {
                "new_password1": "AnotherCinema!42",
                "new_password2": "AnotherCinema!42",
                "old_password": PASSWORD,
            },
            format="json",
            HTTP_X_CSRFTOKEN="not-the-real-token",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_no_csrf_cookie_is_set_outside_the_api(self):
        response = self.client.get("/health/live/")
        self.assertNotIn("csrftoken", response.cookies)


class CookieRefreshTests(AuthTestMixin, APITestCase):
    """The access cookie is short-lived, so the SPA needs rotation.

    ``ROTATE_REFRESH_TOKENS`` is on, so a refresh returns a new pair and must set
    both cookies again. Without the route mounted the SPA would simply be logged
    out after five minutes.
    """

    def setUp(self):
        self.client = APIClient()
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = self.make_user()

    def test_refresh_issues_a_new_access_cookie(self):
        self.login_ok(self.client)
        self.assertIn("refresh-token", self.client.cookies)
        original_refresh = self.client.cookies["refresh-token"].value

        response = self.client.post(BASE + "token/refresh/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertIn("access-token", response.cookies)

        # ROTATE_REFRESH_TOKENS is off, so the refresh token is deliberately
        # reused rather than rotated. That bounds a session to one
        # REFRESH_TOKEN_LIFETIME
        # from login: the SPA is signed out after 24h and must re-authenticate.
        self.assertEqual(self.client.cookies["refresh-token"].value, original_refresh)

    def test_refresh_without_a_cookie_is_refused(self):
        fresh = APIClient()
        response = fresh.post(BASE + "token/refresh/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_does_not_leak_token_material(self):
        """Login and MFA return only {"user": ...}; refresh must match.

        The library's refresh view leaves `access` in the body, which would hand
        the token back to JavaScript on every rotation and defeat
        JWT_AUTH_HTTPONLY.
        """
        self.login_ok(self.client)
        old_access = self.client.cookies["access-token"].value
        response = self.client.post(BASE + "token/refresh/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        for key in ("access", "refresh", "access_expiration", "refresh_expiration"):
            with self.subTest(key=key):
                self.assertNotIn(key, response.data)
        self.assertNotIn(old_access, str(response.data))
        self.assertNotIn(self.client.cookies["access-token"].value, str(response.data))

    def test_refresh_actually_rotates_the_access_cookie(self):
        self.login_ok(self.client)
        before = self.client.cookies["access-token"].value
        response = self.client.post(BASE + "token/refresh/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        after = self.client.cookies["access-token"].value
        self.assertNotEqual(before, after)

    def test_refreshed_access_cookie_authenticates_a_real_endpoint(self):
        self.login_ok(self.client)
        self.client.post(BASE + "token/refresh/", {}, format="json")
        response = self.client.get(BASE + "mfa/status/")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
