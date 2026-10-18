"""Local HTTP regression probes for authentication trust boundaries."""

from datetime import timedelta

import pyotp
from allauth.account.forms import default_token_generator
from allauth.account.utils import user_pk_to_url_str
from dj_rest_auth.mfa.totp import TOTP
from dj_rest_auth.mfa.utils import create_ephemeral_token
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.authentication.tests.base import BASE, PASSWORD, AuthTestMixin


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AuthenticationBoundaryTests(AuthTestMixin, APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = self.make_user()
        self.other = self.make_user(username="other")

    def test_password_login_rejects_cross_origin_cookie_planting(self):
        browser = APIClient(enforce_csrf_checks=True)
        response = browser.post(
            BASE + "token/",
            {"username": "other", "password": PASSWORD},
            format="multipart",
            HTTP_ORIGIN="https://attacker.invalid",
        )
        identity = browser.get(reverse("me"))
        self.assertEqual(
            (
                response.status_code,
                "access-token" in response.cookies,
                identity.data.get("username"),
            ),
            (403, False, None),
        )

    def test_registration_rejects_cross_origin_cookie_planting(self):
        browser = APIClient(enforce_csrf_checks=True)
        response = browser.post(
            BASE + "register/",
            {
                "username": "planted",
                "email": "planted@example.invalid",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
            format="multipart",
            HTTP_ORIGIN="https://attacker.invalid",
        )
        self.assertEqual(response.status_code, 403, response.data)
        self.assertNotIn("access-token", response.cookies)

    def test_other_cookie_entry_points_require_csrf_before_validation(self):
        for path in (
            "mfa/verify/",
            "passkeys/login/begin/",
            "passkeys/login/complete/",
        ):
            with self.subTest(path=path):
                browser = APIClient(enforce_csrf_checks=True)
                response = browser.post(BASE + path, {}, format="json")
                self.assertEqual(response.status_code, 403, response.data)
                self.assertNotIn("access-token", response.cookies)

    def test_slashless_entry_points_enforce_the_same_csrf_policy(self):
        for path in ("mfa/verify", "passkeys/login/begin", "passkeys/login/complete"):
            with self.subTest(path=path):
                browser = APIClient(enforce_csrf_checks=True)
                response = browser.post(
                    BASE + path,
                    {},
                    format="json",
                    HTTP_ORIGIN="https://attacker.invalid",
                )
                self.assertEqual(response.status_code, 403, response.data)
                self.assertNotIn("access-token", response.cookies)

    def test_slashless_totp_activation_uses_uuid_safe_view(self):
        client = APIClient()
        self.login_ok(client)
        response = client.get(BASE + "mfa/totp/activate")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["activation_token"])

    def test_registration_accepts_a_valid_csrf_header(self):
        browser = APIClient(enforce_csrf_checks=True)
        browser.get("/api/v1/health/live/")
        response = browser.post(
            BASE + "register/",
            {
                "username": "registered",
                "email": "registered@example.invalid",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
            format="json",
            HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
        )
        self.assertEqual(response.status_code, 201, response.data)
        # Upstream registration completes allauth signup with a Django session,
        # not JWT cookies. Redeem that session through the existing CSRF bridge.
        self.assertIn("sessionid", response.cookies)
        response = browser.post(
            BASE + "session/",
            {},
            format="json",
            HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("access-token", response.cookies)

    def test_mfa_verification_accepts_valid_csrf_and_factor(self):
        secret = pyotp.random_base32()
        TOTP.activate(self.user, secret)
        browser = APIClient(enforce_csrf_checks=True)
        browser.get("/api/v1/health/live/")
        response = browser.post(
            BASE + "mfa/verify/",
            {
                "ephemeral_token": create_ephemeral_token(self.user),
                "code": pyotp.TOTP(secret).now(),
            },
            format="json",
            HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("access-token", response.cookies)

    def test_valid_csrf_cannot_override_an_untrusted_origin(self):
        browser = APIClient(enforce_csrf_checks=True)
        browser.get("/api/v1/health/live/")
        response = browser.post(
            BASE + "token/",
            {"username": "user", "password": PASSWORD},
            format="json",
            HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value,
            HTTP_ORIGIN="https://attacker.invalid",
        )
        self.assertEqual(response.status_code, 403, response.data)

    def test_login_works_with_a_revoked_access_cookie_and_valid_csrf(self):
        browser = APIClient(enforce_csrf_checks=True)
        self.login_ok(browser)
        self.user.set_password("AnotherCinema!42")
        self.user.save(update_fields=["password"])
        self.login_ok(browser, password="AnotherCinema!42")
        self.assertEqual(browser.get(reverse("me")).status_code, 200)

    def test_refresh_requires_csrf_without_an_access_cookie(self):
        client = APIClient(enforce_csrf_checks=True)
        self.login_ok(client)
        del client.cookies["access-token"]
        response = client.post(BASE + "token/refresh/", {}, format="json")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertNotIn("access-token", response.cookies)

    def test_refresh_with_csrf_works_even_with_an_expired_access_cookie(self):
        client = APIClient(enforce_csrf_checks=True)
        self.login_ok(client)
        expired = AccessToken.for_user(self.user)
        expired.set_exp(lifetime=timedelta(seconds=-1))
        client.cookies["access-token"] = str(expired)
        response = client.post(
            BASE + "token/refresh/",
            {},
            format="json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn("access", response.data)
        self.assertEqual(client.get(reverse("me")).status_code, 200)

    def test_refresh_rejects_bad_csrf_and_untrusted_origins(self):
        for headers in (
            {"HTTP_X_CSRFTOKEN": "x" * 32},
            {"HTTP_ORIGIN": "https://attacker.invalid"},
        ):
            with self.subTest(headers=headers):
                client = APIClient(enforce_csrf_checks=True)
                self.login_ok(client)
                del client.cookies["access-token"]
                response = client.post(
                    BASE + "token/refresh/", {}, format="json", **headers
                )
                self.assertEqual(response.status_code, 403)
                self.assertNotIn("access-token", response.cookies)

    def test_body_refresh_cannot_plant_another_users_login_cookie(self):
        attacker = APIClient()
        self.login_ok(attacker, username="other")
        victim_browser = APIClient(enforce_csrf_checks=True)
        response = victim_browser.post(
            BASE + "token/refresh/",
            {"refresh": attacker.cookies["refresh-token"].value},
            format="multipart",
            HTTP_ORIGIN="https://attacker.invalid",
        )
        identity = victim_browser.get(reverse("me"))
        observed = (
            response.status_code,
            "access-token" in response.cookies,
            identity.data.get("username"),
        )
        self.assertEqual(observed, (403, False, None))
        self.assertNotIn("access-token", response.cookies)

    def test_password_change_revokes_original_access_token(self):
        client, old_access, _ = self.change_password()
        replay = APIClient()
        replay.credentials(HTTP_AUTHORIZATION=f"Bearer {old_access}")
        response = replay.get(reverse("me"))
        self.assertEqual(response.status_code, 401, response.data)
        self.login_ok(client, password="AnotherCinema!42")
        self.assertEqual(client.get(reverse("me")).status_code, 200)

    def test_password_change_revokes_original_refresh_token(self):
        _, _, old_refresh = self.change_password()
        replay = APIClient()
        replay.cookies["refresh-token"] = old_refresh
        response = replay.post(BASE + "token/refresh/", {}, format="json")
        identity = replay.get(reverse("me"))
        self.assertEqual(
            (response.status_code, identity.data.get("username")), (401, None)
        )
        self.assertNotIn("access-token", response.cookies)

    def test_password_reset_revokes_both_original_tokens(self):
        client = APIClient()
        self.login_ok(client)
        old_access = client.cookies["access-token"].value
        old_refresh = client.cookies["refresh-token"].value
        response = APIClient().post(
            BASE + "password/reset/confirm/",
            {
                "uid": user_pk_to_url_str(self.user),
                "token": default_token_generator.make_token(self.user),
                "new_password1": "AnotherCinema!42",
                "new_password2": "AnotherCinema!42",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        replay = APIClient()
        replay.credentials(HTTP_AUTHORIZATION=f"Bearer {old_access}")
        self.assertEqual(replay.get(reverse("me")).status_code, 401)
        replay.credentials()
        replay.cookies["refresh-token"] = old_refresh
        response = replay.post(BASE + "token/refresh/", {}, format="json")
        self.assertEqual(response.status_code, 401, response.data)

    def test_legacy_tokens_without_a_password_binding_fail_closed(self):
        for token_class in (AccessToken, RefreshToken):
            with self.subTest(token_class=token_class):
                token = token_class.for_user(self.user)
                del token["hash_password"]
                replay = APIClient()
                if token_class is AccessToken:
                    replay.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
                    response = replay.get(reverse("me"))
                else:
                    replay.cookies["refresh-token"] = str(token)
                    response = replay.post(BASE + "token/refresh/", {}, format="json")
                self.assertEqual(response.status_code, 401, response.data)

    def test_refresh_of_deleted_or_disabled_account_is_rejected(self):
        for delete in (False, True):
            with self.subTest(delete=delete):
                user = self.make_user(username=f"gone-{delete}")
                token = str(RefreshToken.for_user(user))
                if delete:
                    user.delete()
                else:
                    user.is_active = False
                    user.save(update_fields=["is_active"])
                replay = APIClient()
                replay.cookies["refresh-token"] = token
                response = replay.post(BASE + "token/refresh/", {}, format="json")
                self.assertEqual(response.status_code, 401, response.data)
                self.assertNotIn("access-token", response.cookies)

    def change_password(self):
        client = APIClient()
        self.login_ok(client)
        old_access = client.cookies["access-token"].value
        old_refresh = client.cookies["refresh-token"].value
        response = client.post(
            BASE + "password/change/",
            {
                "old_password": PASSWORD,
                "new_password1": "AnotherCinema!42",
                "new_password2": "AnotherCinema!42",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        return client, old_access, old_refresh

    def test_profile_cannot_change_email_without_a_verified_change_flow(self):
        client = APIClient()
        self.login_ok(client)
        original = self.user.email
        response = client.patch(
            reverse("me"), {"email": "attacker@example.invalid"}, format="json"
        )
        self.user.refresh_from_db()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.user.email, original)

    def test_profile_cannot_claim_another_users_verified_email(self):
        client = APIClient()
        self.login_ok(client)
        original = self.user.email
        response = client.patch(
            reverse("me"), {"email": self.other.email}, format="json"
        )
        self.user.refresh_from_db()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.user.email, original)
