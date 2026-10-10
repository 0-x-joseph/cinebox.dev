"""Email links must point at the SPA, including dj-rest-auth's reset emails.

allauth resolves each link through ``HEADLESS_FRONTEND_URLS`` when the app is
present, and reverses its own URLs otherwise. These tests pin the mapping and
the key shape, because getting either wrong sends a user to a backend JSON
response from an email.
"""

import re
from urllib.parse import unquote, urlsplit

from django.core import mail
from django.core.cache import cache
from django.conf import settings
from django.test import RequestFactory, SimpleTestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from allauth.account.models import EmailAddress
from allauth.core.internal.httpkit import get_frontend_url

from apps.authentication.tests.base import BASE, AuthTestMixin
from core.settings import _frontend_url

# allauth's four names plus the reset URL used by dj-rest-auth's custom form.
FRONTEND_URL_NAMES = {
    "account_confirm_email",
    "account_reset_password",
    "account_reset_password_from_key",
    "password_reset_confirm",
    "account_signup",
}


class HeadlessFrontendUrlsTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def request(self):
        return self.factory.get("/api/v1/auth/password/reset/", HTTP_HOST="api.test")

    def test_all_email_url_names_are_configured(self):
        from django.conf import settings

        self.assertEqual(set(settings.HEADLESS_FRONTEND_URLS), FRONTEND_URL_NAMES)

    def test_confirmation_url_carries_the_key(self):
        url = get_frontend_url(self.request(), "account_confirm_email", key="KEY123")
        self.assertTrue(url.startswith("http"))
        self.assertIn("KEY123", url)
        self.assertNotIn("{key}", url)

    def test_reset_landing_page_has_no_token(self):
        url = get_frontend_url(self.request(), "account_reset_password")
        self.assertTrue(url.startswith("http"))
        # A landing page must not expose a token in the address bar.
        self.assertNotIn("{", url)

    def test_reset_from_key_url_carries_the_combined_key(self):
        uid = "a" * 32
        token = "dfotp3-94372c9aa50b36b05404bcc9c23589ca"
        url = get_frontend_url(
            self.request(), "account_reset_password_from_key", key=f"{uid}-{token}"
        )
        self.assertTrue(url.startswith("http"))
        self.assertIn(f"{uid}-{token}", url)
        self.assertNotIn("{", url)

    def test_rest_reset_url_has_separate_uid_and_token_segments(self):
        uid = "a" * 32
        token = "dfotp3-94372c9aa50b36b05404bcc9c23589ca"
        url = get_frontend_url(
            self.request(), "password_reset_confirm", uid=uid, token=token
        )
        self.assertTrue(url.startswith("http"))
        self.assertTrue(url.endswith(f"/{uid}/{token}"))
        self.assertNotIn("{", url)

    def test_reset_key_uses_only_a_key_placeholder(self):
        """allauth passes {key} only, so a {uidb36} placeholder would leak."""
        from django.conf import settings

        template = settings.HEADLESS_FRONTEND_URLS["account_reset_password_from_key"]
        self.assertIn("{key}", template)
        self.assertNotIn("{uidb36}", template)

    def test_reset_key_splits_on_the_first_dash(self):
        """The uid is fixed-width hex; Django's token also contains a dash.

        This is the rule the SPA must use, so it is asserted here where a
        change to the key format will be noticed.
        """
        uid = "a" * 32
        token = "dfotp3-94372c9aa50b36b05404bcc9c23589ca"
        parsed_uid, parsed_token = f"{uid}-{token}".split("-", 1)
        self.assertEqual(parsed_uid, uid)
        self.assertEqual(parsed_token, token)
        self.assertIn("-", parsed_token)

    def test_signup_url_is_configured(self):
        url = get_frontend_url(self.request(), "account_signup")
        self.assertTrue(url.startswith("http"))

    def test_unlisted_name_returns_none_so_allauth_falls_back(self):
        # The fallback keeps the redirect views in apps/authentication working.
        self.assertIsNone(get_frontend_url(self.request(), "not_a_configured_name"))


class FrontendUrlBuilderTests(SimpleTestCase):
    def test_trailing_slash_is_optional(self):
        for base in ("https://app.test/confirm", "https://app.test/confirm/"):
            with self.subTest(base=base):
                self.assertEqual(
                    _frontend_url(base, "{key}"), "https://app.test/confirm/{key}"
                )

    def test_placeholder_free_url_has_no_trailing_slash(self):
        self.assertEqual(
            _frontend_url("https://app.test/reset/"), "https://app.test/reset"
        )

    def test_blank_base_yields_none_rather_than_a_backend_url(self):
        # An empty string would make render_url call build_absolute_uri(""),
        # silently producing a backend link — the exact thing this avoids.
        for blank in ("", "   "):
            with self.subTest(blank=blank):
                self.assertIsNone(_frontend_url(blank, "{key}"))

    @override_settings(
        HEADLESS_FRONTEND_URLS={"account_confirm_email": None},
    )
    def test_setting_none_disables_the_mapping(self):
        self.assertIsNone(
            get_frontend_url(
                RequestFactory().get("/", HTTP_HOST="api.test"),
                "account_confirm_email",
                key="K",
            )
        )


@override_settings(
    ALLOWED_HOSTS=["api.test", "testserver"],
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    ACCOUNT_EMAIL_VERIFICATION="optional",
    HEADLESS_FRONTEND_URLS={
        "account_confirm_email": "https://frontend.example.test/email/confirm/{key}",
        "account_reset_password": "https://frontend.example.test/password-reset",
        "account_reset_password_from_key": "https://frontend.example.test/password-reset/confirm/{key}",
        "password_reset_confirm": "https://frontend.example.test/password-reset/confirm/{uid}/{token}",
        "account_signup": "https://frontend.example.test/login",
    },
)
class EmailContentTests(AuthTestMixin, APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def email_url(self, path_prefix, scheme="https", origin="frontend.example.test"):
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r"https?://[^\s<>]+", mail.outbox[0].body)
        self.assertIsNotNone(match)
        url = urlsplit(match.group())
        self.assertEqual(url.scheme, scheme)
        self.assertEqual(url.netloc, origin)
        self.assertTrue(url.path.startswith(path_prefix))
        self.assertNotIn("api.test", mail.outbox[0].body)
        return url

    def test_registration_mail_has_a_frontend_link_with_a_usable_key(self):
        response = self.client.post(
            BASE + "register/",
            {
                "username": "reader",
                "email": "reader@example.test",
                "password1": "Cinema!Password42",
                "password2": "Cinema!Password42",
            },
            format="json",
            HTTP_HOST="api.test",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        url = self.email_url("/email/confirm/")
        key = unquote(url.path.removeprefix("/email/confirm/"))
        verified = self.client.post(
            BASE + "register/verify-email/",
            {"key": key},
            format="json",
            HTTP_HOST="api.test",
        )
        self.assertEqual(verified.status_code, status.HTTP_200_OK)
        self.assertTrue(EmailAddress.objects.get(email="reader@example.test").verified)

    def test_resent_confirmation_mail_uses_the_frontend(self):
        user = self.make_user(verified=False)
        response = self.client.post(
            BASE + "register/resend-email/",
            {"email": user.email},
            format="json",
            HTTP_HOST="api.test",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.email_url("/email/confirm/")

    def test_reset_mail_uses_frontend_uid_token_route_and_the_token_works(self):
        user = self.make_user()
        response = self.client.post(
            BASE + "password/reset/",
            {"email": user.email},
            format="json",
            HTTP_HOST="api.test",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        url = self.email_url("/password-reset/confirm/")
        uid, token = (
            url.path.removeprefix("/password-reset/confirm/").strip("/").split("/")
        )
        uid, token = unquote(uid), unquote(token)
        self.assertEqual(uid, user.pk.hex)
        changed = self.client.post(
            BASE + "password/reset/confirm/",
            {
                "uid": uid,
                "token": token,
                "new_password1": "DifferentCinema!42",
                "new_password2": "DifferentCinema!42",
            },
            format="json",
            HTTP_HOST="api.test",
        )
        self.assertEqual(changed.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.check_password("DifferentCinema!42"))

    @override_settings(
        HEADLESS_FRONTEND_URLS={
            "password_reset_confirm": "http://frontend.example.test:3000/password-reset/confirm/{uid}/{token}",
        },
    )
    def test_reset_mail_keeps_the_frontend_scheme_and_port_behind_https_proxy(self):
        user = self.make_user()
        response = self.client.post(
            BASE + "password/reset/",
            {"email": user.email},
            format="json",
            HTTP_HOST="api.test",
            HTTP_X_FORWARDED_PROTO="https",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.email_url(
            "/password-reset/confirm/",
            scheme="http",
            origin="frontend.example.test:3000",
        )


class ResetUrlGeneratorWorkaroundTests(AuthTestMixin, APITestCase):
    """Guard the workaround that points dj-rest-auth's reset mail at the SPA.

    dj-rest-auth owns the reset flow but assumes the confirmation page shares the
    API host, and offers ``get_email_options()`` as its only seam — there is no
    setting for the URL generator. If that override is ever dropped, the emailed
    link silently reverts to an API URL and the SPA reset page becomes
    unreachable, which no route-level test would notice. These assert the email
    itself points at the frontend.

    Retiring this means either dj-rest-auth routing through allauth's headless
    ``account_reset_password_from_key`` flow, or dropping its reset serializer
    altogether. See ``apps.authentication/serializers/email.py``.
    """

    def setUp(self):
        self.client = APIClient()
        cache.clear()
        self.addCleanup(cache.clear)

    def _reset_request(self):
        """A request the url generators can build an absolute URL from.

        Allauth rebuilds the frontend URL from the *API* request's Host, so this
        has to be an allowed host for both generators to resolve.
        """
        request = RequestFactory().post(
            BASE + "password/reset/", HTTP_HOST=settings.ALLOWED_HOSTS[0], secure=True
        )
        request.session = {}
        return request

    def test_configured_serializer_actually_installs_the_url_generator(self):
        """The wiring, not just the function — the part that can silently vanish.

        Asserting ``frontend_password_reset_url`` works proves nothing on its own:
        it can keep passing while the serializer stops passing it to dj-rest-auth,
        which is exactly what happened when this override was first written. So
        check what the *configured* serializer hands the form.
        """
        from dj_rest_auth.app_settings import api_settings

        from apps.authentication.services.email_links import (
            frontend_password_reset_url,
        )

        serializer_class = api_settings.PASSWORD_RESET_SERIALIZER
        serializer = serializer_class(data={"email": "nobody@test.dev"})
        options = serializer.get_email_options()

        self.assertIs(options.get("url_generator"), frontend_password_reset_url)

    def test_reset_url_generator_points_at_the_frontend_not_the_api(self):
        from dj_rest_auth.forms import default_url_generator

        from apps.authentication.services.email_links import (
            frontend_password_reset_url,
        )

        user = self.make_user()
        request = self._reset_request()

        ours = frontend_password_reset_url(request, user, "abc123-set-password")
        theirs = default_url_generator(request, user, "abc123-set-password")

        self.assertNotIn("/api/v1/auth/", ours)
        self.assertTrue(ours.startswith("http"))
        # The library default is what we are overriding; assert they differ, so
        # this test fails if the two ever converge upstream and it can be deleted.
        self.assertNotEqual(ours, theirs)

    def test_generator_includes_both_uid_and_token(self):
        from apps.authentication.services.email_links import (
            frontend_password_reset_url,
        )

        user = self.make_user()
        request = self._reset_request()

        url = frontend_password_reset_url(request, user, "abc123-set-password")
        self.assertIn(user.pk.hex, url)
        self.assertIn("abc123-set-password", url)

    def test_generator_falls_back_to_the_library_when_no_frontend_is_set(self):
        """An unset frontend base must not produce a broken mail link."""
        from django.test import override_settings

        from apps.authentication.services.email_links import (
            frontend_password_reset_url,
        )

        user = self.make_user()
        request = self._reset_request()

        with override_settings(HEADLESS_FRONTEND_URLS={}):
            url = frontend_password_reset_url(request, user, "abc123-set-password")
        self.assertIn("/api/v1/auth/password/reset/confirm/", url)
