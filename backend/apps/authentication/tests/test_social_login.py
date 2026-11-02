"""Social login still routes through allauth, now returning a session cookie.

Only the redirect and callback are ours; allauth performs the code exchange and
establishes the session. The 503 path for unconfigured providers is the part
this app still adds, so that is what is pinned here.
"""

from unittest.mock import Mock, patch

from allauth.socialaccount.providers import registry
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.test import SimpleTestCase, override_settings
from requests.exceptions import RequestException
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.authentication.providers import (
    FortyTwoOAuth2Adapter,
    FortyTwoProvider,
    GoogleProvider,
    ProviderProfileError,
)
from apps.authentication.tests.base import BASE, AuthTestMixin

UNCONFIGURED = {
    "google": {
        "APP": {"client_id": "", "secret": ""},
        "provider_class": "apps.authentication.providers.GoogleProvider",
    },
    "forty_two": {"APP": {"client_id": "", "secret": ""}},
}

CONFIGURED = {
    "google": {
        "APP": {"client_id": "test-google-client", "secret": "test-secret"},
        "provider_class": "apps.authentication.providers.GoogleProvider",
    },
    "forty_two": {
        "APP": {"client_id": "test-forty-two-client", "secret": "test-secret"},
    },
}


class SocialLoginRouteTests(AuthTestMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()
        self.addCleanup(cache.clear)
        self.make_user()

    @override_settings(SOCIALACCOUNT_PROVIDERS=UNCONFIGURED)
    def test_unconfigured_provider_answers_503_and_names_the_settings(self):
        for slug, variables in (
            ("google", ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")),
            ("42", ("FORTY_TWO_CLIENT_ID", "FORTY_TWO_CLIENT_SECRET")),
        ):
            with self.subTest(provider=slug):
                response = self.client.get(BASE + f"social/{slug}/login/")
                self.assertEqual(
                    response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE
                )
                self.assertEqual(response.data["error"], "provider_not_configured")
                self.assertEqual(
                    sorted(response.data["missing_settings"]), sorted(variables)
                )

    @override_settings(SOCIALACCOUNT_PROVIDERS=CONFIGURED)
    def test_configured_provider_redirects_to_the_provider(self):
        for slug, hostname in (
            ("google", "accounts.google.com"),
            ("42", "api.intra.42.fr"),
        ):
            with self.subTest(provider=slug):
                response = self.client.get(BASE + f"social/{slug}/login/")
                self.assertEqual(response.status_code, status.HTTP_302_FOUND)
                self.assertIn(hostname, response["Location"])

    def test_callback_without_state_is_refused(self):
        for slug in ("google", "42"):
            with self.subTest(provider=slug):
                response = self.client.get(BASE + f"social/{slug}/login/callback/")
                # A callback with no provider state cannot complete a login.
                self.assertNotEqual(response.status_code, status.HTTP_200_OK)

    def test_signup_notice_is_reachable_and_explains_the_fallback(self):
        response = self.client.get(BASE + "social/signup/")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"], "social_signup_required")

    def test_removed_token_exchange_is_no_longer_exposed(self):
        # The JWT cookie pair replaces the old JSON exchange endpoint.
        for path in ("social/csrf/", "social/token/"):
            with self.subTest(path=path):
                self.assertEqual(
                    self.client.get(BASE + path).status_code,
                    status.HTTP_404_NOT_FOUND,
                )


class SessionExchangeTests(AuthTestMixin, APITestCase):
    """Step 4 of the social flow: session in, JWT cookies out.

    A provider callback leaves an allauth Django session, and nothing upstream
    converts that into the cookie-based auth this project uses — dj-rest-auth's
    LoginSerializer only takes username/email + password, and SESSION_LOGIN only
    controls whether login *creates* a session, never whether one can be
    redeemed. Without this endpoint a Google or 42 login succeeds and then
    dead-ends at a session the API refuses to act on.

    Tests use ``enforce_csrf_checks=True`` because that is the real posture: the
    session cookie is ambient authority, and DRF's SessionAuthentication is what
    stops a cross-site POST from redeeming it.
    """

    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = self.make_user()

    def establish_session(self, user=None):
        """Leave behind exactly what allauth leaves after a provider callback."""
        from django.contrib.auth import (
            BACKEND_SESSION_KEY,
            HASH_SESSION_KEY,
            SESSION_KEY,
        )

        user = user or self.user
        session = self.client.session
        session[SESSION_KEY] = str(user.pk)
        session[BACKEND_SESSION_KEY] = "django.contrib.auth.backends.ModelBackend"
        session[HASH_SESSION_KEY] = user.get_session_auth_hash()
        session.save()
        return session

    def csrf(self):
        return self.client.cookies["csrftoken"].value

    def prime_csrf_cookie(self):
        """Any API response now sets the cookie; reuse that value as a header."""
        self.client.get(BASE + "passkeys/")
        return self.csrf()

    def test_session_is_redeemed_for_the_jwt_cookies(self):
        self.establish_session()
        token = self.prime_csrf_cookie()
        response = self.client.post(
            BASE + "session/", {}, format="json", HTTP_X_CSRFTOKEN=token
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertIn("access-token", response.cookies)
        self.assertIn("refresh-token", response.cookies)

    def test_response_body_matches_a_password_login(self):
        """A client must not need to branch on how the user authenticated."""
        self.establish_session()
        token = self.prime_csrf_cookie()
        via_session = self.client.post(
            BASE + "session/", {}, format="json", HTTP_X_CSRFTOKEN=token
        )
        # A password login needs no CSRF token (nothing ambient is presented),
        # so compare against a client that is not enforcing the check.
        via_password = self.login(APIClient())

        self.assertEqual(sorted(via_session.data), sorted(via_password.data))
        self.assertEqual(
            sorted(via_session.data["user"]), sorted(via_password.data["user"])
        )
        self.assertEqual(via_session.data["user"]["username"], self.user.username)

    def test_no_token_material_in_the_body(self):
        self.establish_session()
        token = self.prime_csrf_cookie()
        response = self.client.post(
            BASE + "session/", {}, format="json", HTTP_X_CSRFTOKEN=token
        )
        body = str(response.data)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        self.assertNotIn(self.client.cookies["access-token"].value, body)

    def test_access_cookie_authenticates_a_real_endpoint(self):
        self.establish_session()
        token = self.prime_csrf_cookie()
        self.client.post(BASE + "session/", {}, format="json", HTTP_X_CSRFTOKEN=token)
        response = self.client.get(BASE + "mfa/status/")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def test_without_a_session_it_is_unauthenticated(self):
        response = self.client.post(BASE + "session/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn("access-token", response.cookies)

    def test_get_is_not_allowed(self):
        """So a link or an image cannot trigger the exchange."""
        self.establish_session()
        response = self.client.get(BASE + "session/")
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_cross_site_post_is_refused(self):
        """The session cookie alone must not be enough to mint cookies.

        This is the reason the view uses SessionAuthentication rather than just
        reading ``request.user``: that authenticator runs Django's CSRF check, so
        a page on another origin cannot spend someone's session.
        """
        self.establish_session()
        self.prime_csrf_cookie()

        # No X-CSRFToken at all.
        without_header = self.client.post(
            BASE + "session/", {}, format="json", HTTP_REFERER="https://evil.test/"
        )
        self.assertEqual(without_header.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn("access-token", without_header.cookies)

        # And with a correct token but a cross-origin Referer. Django only
        # inspects Referer on secure requests, hence secure=True — otherwise
        # this passes over plain HTTP and proves nothing.
        cross_origin = self.client.post(
            BASE + "session/",
            {},
            format="json",
            secure=True,
            HTTP_REFERER="https://evil.test/",
            HTTP_X_CSRFTOKEN=self.csrf(),
        )
        self.assertEqual(cross_origin.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn("access-token", cross_origin.cookies)

    def test_a_mismatched_csrf_token_is_refused(self):
        self.establish_session()
        self.prime_csrf_cookie()
        response = self.client.post(
            BASE + "session/",
            {},
            format="json",
            HTTP_X_CSRFTOKEN="not-the-real-token",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn("access-token", response.cookies)

    def test_session_cookie_covers_admin_by_default(self):
        """The session must reach /admin/ or no staff member can log in.

        Cross-site redemption is stopped by CSRF enforcement on the exchange
        endpoint, not by cookie scoping -- confining the path to the auth
        routes breaks Django admin (see test_admin_session.py). Deployments
        that never serve admin logins may narrow SESSION_COOKIE_PATH via env.
        """
        from django.conf import settings

        self.assertEqual(settings.SESSION_COOKIE_PATH, "/")

    def test_session_cookie_is_secure(self):
        from django.conf import settings

        self.assertTrue(
            settings.SESSION_COOKIE_SECURE,
            "session cookie is redeemable authority and must not travel in clear",
        )

    def test_a_second_exchange_is_harmless_and_idempotent(self):
        self.establish_session()
        token = self.prime_csrf_cookie()
        first = self.client.post(
            BASE + "session/", {}, format="json", HTTP_X_CSRFTOKEN=token
        )
        second = self.client.post(
            BASE + "session/", {}, format="json", HTTP_X_CSRFTOKEN=token
        )
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(
            first.data["user"]["username"], second.data["user"]["username"]
        )

    def test_an_inactive_session_user_is_refused(self):
        self.establish_session()
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        token = self.prime_csrf_cookie()
        response = self.client.post(
            BASE + "session/", {}, format="json", HTTP_X_CSRFTOKEN=token
        )
        self.assertIn(
            response.status_code,
            (status.HTTP_403_FORBIDDEN, status.HTTP_401_UNAUTHORIZED),
        )

    def test_session_exchange_preserves_the_social_second_factor_policy(self):
        from dj_rest_auth.mfa.totp import TOTP, generate_totp_secret

        TOTP.activate(self.user, generate_totp_secret())
        self.establish_session()
        token = self.prime_csrf_cookie()
        response = self.client.post(
            BASE + "session/", {}, format="json", HTTP_X_CSRFTOKEN=token
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn("mfa_required", response.data)
        self.assertIn("access-token", response.cookies)


class ProviderIntegrationTests(SimpleTestCase):
    def test_startup_registers_both_project_providers(self):
        self.assertIs(registry.get_class("forty_two"), FortyTwoProvider)
        self.assertIs(registry.get_class("google"), GoogleProvider)

    def test_42_profile_accepts_object_and_single_item_list(self):
        for data in ({"id": 42}, [{"id": 42}]):
            with self.subTest(data=data):
                response = Mock()
                response.json.return_value = data
                session = Mock()
                session.get.return_value = response
                adapter = FortyTwoOAuth2Adapter(Mock())
                with (
                    patch(
                        "apps.authentication.providers.get_adapter"
                    ) as account_adapter,
                    patch.object(adapter, "get_provider") as provider,
                ):
                    context = (
                        account_adapter.return_value.get_requests_session.return_value
                    )
                    context.__enter__.return_value = session
                    token = Mock(token="test-only-token")
                    result = adapter.complete_login(Mock(), Mock(), token)
                self.assertIs(
                    result, provider.return_value.sociallogin_from_response.return_value
                )
                self.assertEqual(
                    provider.return_value.sociallogin_from_response.call_args.args[1],
                    {"id": 42},
                )
                self.assertEqual(session.get.call_args.kwargs["timeout"], 10)

    def test_42_profile_rejects_empty_or_invalid_data(self):
        for data in ([], {}, None, "invalid"):
            with self.subTest(data=data):
                with patch(
                    "apps.authentication.providers.get_adapter"
                ) as account_adapter:
                    context = (
                        account_adapter.return_value.get_requests_session.return_value
                    )
                    response = context.__enter__.return_value.get.return_value
                    response.json.return_value = data
                    with self.assertRaises(ProviderProfileError):
                        FortyTwoOAuth2Adapter(Mock()).complete_login(
                            Mock(), Mock(), Mock()
                        )

    def test_callback_url_uses_configured_public_uri(self):
        from apps.authentication.providers import GoogleOAuth2Adapter

        with override_settings(
            SOCIALACCOUNT_REDIRECT_URIS={
                "google": "https://public.example/google/callback",
                "forty_two": "https://public.example/42/callback/",
            }
        ):
            for adapter in (GoogleOAuth2Adapter, FortyTwoOAuth2Adapter):
                callback = adapter(Mock()).get_callback_url(Mock(), Mock())
                self.assertTrue(callback.startswith("https://public.example/"))
                self.assertTrue(callback.endswith("/"))
                self.assertFalse(callback.endswith("//"))


class SocialCallbackContractTests(AuthTestMixin, APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def callback(self, provider, *, response=None, error=None):
        callback = Mock(return_value=response, side_effect=error)
        with patch(
            "apps.authentication.views.social.OAuth2CallbackView.adapter_view",
            return_value=callback,
        ):
            return self.client.get(BASE + f"social/{provider}/login/callback/")

    def test_provider_network_failure_returns_existing_safe_error(self):
        for provider in ("google", "42"):
            with self.subTest(provider=provider):
                response = self.callback(
                    provider, error=RequestException("private-url")
                )
                self.assertEqual(response.status_code, 502)
                self.assertEqual(
                    response.data["error"], "identity_provider_unreachable"
                )
                self.assertNotIn("private-url", response.data["detail"])

    def test_invalid_profile_returns_existing_error(self):
        for provider in ("google", "42"):
            response = self.callback(provider, error=ProviderProfileError("No profile"))
            self.assertEqual(response.status_code, 400)
            self.assertEqual(
                response.data, {"error": "social_login_failed", "detail": "No profile"}
            )

    def test_html_rejection_is_mapped_to_existing_json_error(self):
        for provider in ("google", "42"):
            response = self.callback(
                provider, response=HttpResponse("rejected", status=400)
            )
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["error"], "social_login_rejected")
            self.assertIn(f"social/{provider}/login/", response.data["detail"])

    def test_redirect_and_session_cookie_are_preserved(self):
        for provider in ("google", "42"):
            redirect = HttpResponseRedirect("https://frontend.example/login/?social=1")
            redirect.set_cookie(
                "sessionid", "test-only-session", secure=True, httponly=True
            )
            response = self.callback(provider, response=redirect)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response["Location"], redirect["Location"])
            self.assertEqual(response.cookies["sessionid"].value, "test-only-session")

    def test_non_html_callback_response_is_preserved(self):
        response = self.callback(
            "google", response=JsonResponse({"error": "provider_error"}, status=409)
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {"error": "provider_error"})
