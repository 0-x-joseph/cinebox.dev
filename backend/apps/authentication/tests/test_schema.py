"""The public authentication contract stays usable by generated clients.

The library endpoints are described by their own serializers, so this asserts the
two things a client depends on: the routes are present with the expected methods,
and the response shapes that changed (the cookie-based login) are not ambiguous.
"""

from contextlib import redirect_stderr
from io import StringIO

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import URLPattern, URLResolver, include, path
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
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
        for route in (
            "magic-link/request/",
            "magic-link/verify/",
            "mfa/challenge/",
        ):
            with self.subTest(path=route):
                self.assertEqual(
                    self.client.post(BASE + route, {}, format="json").status_code,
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
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            cls.schema = SchemaGenerator(
                patterns=[path("api/v1/auth/", include("apps.authentication.urls"))]
            ).get_schema(request=None, public=True)
        cls.diagnostics = diagnostics.getvalue()

    def response_schema(self, route, method="post", code="200"):
        return self.schema["paths"][BASE + route][method]["responses"][code]["content"][
            "application/json"
        ]["schema"]

    def test_scoped_schema_is_valid_and_contains_no_errors(self):
        validate_schema(self.schema)
        self.assertNotIn("Error", self.diagnostics)
        warnings = [line for line in self.diagnostics.splitlines() if "Warning" in line]
        for warning in warnings:
            self.assertIn("dj_rest_auth/passkeys/serializers.py", warning)
            self.assertIn("get_credential_id", warning)
        self.assertTrue(self.schema["paths"])
        self.assertTrue(all(route.startswith(BASE) for route in self.schema["paths"]))

    def test_custom_routes_have_explicit_response_contracts(self):
        for route, method, code in (
            ("token/", "post", "200"),
            ("token/refresh/", "post", "200"),
            ("session/", "post", "200"),
            ("mfa/verify/", "post", "200"),
            ("mfa/totp/activate/", "get", "200"),
            ("mfa/totp/activate/", "post", "200"),
            ("account-confirm-email/", "get", "200"),
            ("account/password/reset/", "get", "200"),
            ("account/password/reset/key/{uidb36}-{key}/", "get", "200"),
            ("social/account/email-verification-sent/", "get", "200"),
            ("social/google/login/", "get", "302"),
            ("social/42/login/", "get", "302"),
        ):
            with self.subTest(route=route, method=method):
                operation = self.schema["paths"][BASE + route][method]
                self.assertIn(code, operation["responses"])

    def test_cookie_login_documents_user_or_mfa_challenge(self):
        components = self.schema["components"]["schemas"]
        response = components["CookieLoginResponse"]
        self.assertEqual(
            {entry["$ref"].rsplit("/", 1)[-1] for entry in response["oneOf"]},
            {"CookiesOnlyJWT", "MFAChallenge"},
        )
        self.assertEqual(set(components["CookiesOnlyJWT"]["properties"]), {"user"})
        self.assertEqual(
            set(components["MFAChallenge"]["properties"]),
            {"ephemeral_token", "mfa_required"},
        )
        for route in ("session/", "mfa/verify/"):
            self.assertEqual(
                self.response_schema(route)["$ref"],
                "#/components/schemas/CookiesOnlyJWT",
            )

    def test_refresh_documents_an_empty_object_without_token_material(self):
        self.assertEqual(
            self.response_schema("token/refresh/"),
            {"type": "object", "properties": {}, "additionalProperties": False},
        )

    def test_totp_confirmation_documents_recovery_codes_not_request_fields(self):
        components = self.schema["components"]["schemas"]
        name = self.response_schema("mfa/totp/activate/")["$ref"].rsplit("/", 1)[-1]
        self.assertEqual(set(components[name]["properties"]), {"recovery_codes"})

    def test_social_callbacks_document_gateway_failures(self):
        for provider in ("google", "42"):
            operation = self.schema["paths"][
                BASE + f"social/{provider}/login/callback/"
            ]["get"]
            self.assertTrue({"302", "400", "502"} <= set(operation["responses"]))

    def test_schema_module_does_not_import_views(self):
        import ast
        import inspect

        from apps.authentication import docs

        tree = ast.parse(inspect.getsource(docs))
        modules = [
            node.module or ""
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
        ]
        self.assertFalse(
            any(module.startswith("apps.authentication.views") for module in modules)
        )
