"""The public authentication contract stays usable by generated clients.

The library endpoints are described by their own serializers, so this asserts the
two things a client depends on: the routes are present with the expected methods,
and the response shapes that changed (the cookie-based login) are not ambiguous.
"""

from contextlib import redirect_stderr
from io import StringIO

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import URLPattern, URLResolver
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.authentication.tests.base import BASE, AuthTestMixin


def _routes(resolver, prefix=""):
    for entry in resolver.url_patterns:
        route = prefix + str(entry.pattern)
        if isinstance(entry, URLResolver):
            yield from _routes(entry, route)
        elif isinstance(entry, URLPattern):
            yield route


class AuthenticationRouteTests(AuthTestMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()

    def assertReachable(self, path, method, status_code, **credentials):
        response = getattr(self.client, method.lower())(
            BASE + path, format="json", **credentials
        )
        self.assertEqual(
            response.status_code,
            status_code,
            f"{method} {path} returned {response.status_code}",
        )
        return response

    def test_library_routes_are_mounted_under_the_auth_prefix(self):
        self.assertReachable("mfa/status/", "get", status.HTTP_401_UNAUTHORIZED)
        self.assertReachable(
            "mfa/verify/", "post", status.HTTP_400_BAD_REQUEST, data={}
        )
        self.assertReachable(
            "mfa/recovery-codes/regenerate/",
            "post",
            status.HTTP_401_UNAUTHORIZED,
            data={},
        )
        self.assertReachable("passkeys/", "get", status.HTTP_401_UNAUTHORIZED)
        # An empty body is a valid request: it starts the discoverable-credential
        # flow, where the authenticator picks which account to use. It only ever
        # failed when the relying-party settings were missing.
        begin = self.assertReachable(
            "passkeys/login/begin/", "post", status.HTTP_200_OK, data={}
        )
        self.assertIn("session_id", begin.data)
        self.assertEqual(begin.data["rpId"], settings.REST_AUTH["PASSKEY_RP_ID"])

    def test_mfa_and_passkey_prefixes_are_not_doubled(self):
        """The MFA sub-app ships its own "mfa/" prefix, so it mounts unprefixed."""
        from django.urls import Resolver404, resolve

        for good in (
            "api/v1/auth/mfa/status/",
            "api/v1/auth/mfa/verify/",
            "api/v1/auth/mfa/totp/activate/",
            "api/v1/auth/passkeys/register/begin/",
            "api/v1/auth/passkeys/login/begin/",
            "api/v1/auth/passkeys/",
        ):
            with self.subTest(path=good):
                resolve("/" + good)
                self.assertIsNotNone(resolve("/" + good))

        for doubled in (
            "api/v1/auth/mfa/mfa/status/",
            "api/v1/auth/passkeys/passkeys/register/begin/",
        ):
            with self.subTest(path=doubled):
                with self.assertRaises(Resolver404):
                    resolve("/" + doubled)

    def test_removed_magic_link_and_challenge_routes_are_gone(self):
        for path in (
            "magic-link/request/",
            "magic-link/verify/",
            "mfa/challenge/",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    self.client.post(BASE + path, {}, format="json").status_code,
                    status.HTTP_404_NOT_FOUND,
                )

    def test_login_contract_is_cookies_only(self):
        self.make_user()
        response = self.login(self.client)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access-token", response.cookies)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)


class AuthenticationSchemaTests(SimpleTestCase):
    """Generation must not emit diagnostics for the authentication routes."""

    def test_auth_endpoints_appear_without_errors(self):
        from drf_spectacular.generators import SchemaGenerator

        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            schema = SchemaGenerator().get_schema(request=None, public=True)
        auth_errors = [
            line for line in diagnostics.getvalue().splitlines() if "/auth/" in line
        ]
        self.assertEqual(auth_errors, [])
        self.assertTrue(
            any(path.startswith("/api/v1/auth/") for path in schema["paths"]),
            "no authentication paths in the schema",
        )
