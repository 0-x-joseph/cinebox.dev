"""Passkey (WebAuthn) routes from ``dj_rest_auth.passkeys``.

The cryptographic ceremony needs a real browser and authenticator, so these
tests cover the parts that are ours to get right: the relying-party
configuration, authentication requirements on each route, and the model behind
the stored credentials.
"""

from unittest.mock import patch

from dj_rest_auth.passkeys.models import WebAuthnCredential
from django.conf import settings
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.authentication.tests.base import BASE, AuthTestMixin


class PasskeySettingsTests(AuthTestMixin, APITestCase):
    """These read the library's settings, not django.conf.settings.

    ``dj_rest_auth`` resolves its configuration from the ``REST_AUTH`` dict, so a
    value defined at module level in ``core/settings.py`` is silently ignored by
    the ceremony while still looking correct to a test that reads Django settings
    directly. Every assertion here goes through the object the library actually
    consults, which is what caught that split.
    """

    def setUp(self):
        from dj_rest_auth import app_settings

        self.api_settings = app_settings.api_settings

    def test_relying_party_is_configured(self):
        self.assertTrue(self.api_settings.PASSKEY_RP_ID)
        self.assertTrue(self.api_settings.PASSKEY_RP_NAME)
        self.assertTrue(self.api_settings.PASSKEY_RP_ORIGINS)

    def test_settings_are_declared_where_the_library_reads_them(self):
        from django.conf import settings

        self.assertIn("PASSKEY_RP_ID", settings.REST_AUTH)
        self.assertIn("PASSKEY_RP_NAME", settings.REST_AUTH)
        self.assertIn("PASSKEY_RP_ORIGINS", settings.REST_AUTH)

    def test_rp_id_is_not_a_subdomain_of_the_configured_origins(self):
        """A parent domain is invalid for a sub-origin, and vice versa.

        The RP ID must be equal to, or a registrable suffix of, the origin that
        runs the ceremony, so these two have to be checked against each other.
        """
        from urllib.parse import urlsplit

        rp_id = self.api_settings.PASSKEY_RP_ID
        for origin in self.api_settings.PASSKEY_RP_ORIGINS:
            host = urlsplit(origin).hostname
            with self.subTest(origin=origin):
                self.assertTrue(
                    host == rp_id or host.endswith("." + rp_id),
                    f"{host} cannot claim RP ID {rp_id}",
                )

    def test_relying_party_resolves_without_error(self):
        """The library's own resolution must succeed against this deployment."""
        from dj_rest_auth.passkeys.serializers import _get_rp_settings

        rp_id, rp_name, rp_origins = _get_rp_settings()
        self.assertEqual(rp_id, self.api_settings.PASSKEY_RP_ID)
        self.assertEqual(rp_name, self.api_settings.PASSKEY_RP_NAME)
        self.assertEqual(list(rp_origins), list(self.api_settings.PASSKEY_RP_ORIGINS))

    def test_missing_relying_party_settings_raise_rather_than_default(self):
        from dj_rest_auth.passkeys.serializers import _get_rp_settings
        from rest_framework.exceptions import ValidationError

        # A wrong RP ID would silently produce credentials that never work in a
        # browser, so the library refuses to guess.
        with (
            patch("dj_rest_auth.passkeys.serializers.api_settings.PASSKEY_RP_ID", ""),
            self.assertRaises(ValidationError),
        ):
            _get_rp_settings()


class PasskeyRouteTests(AuthTestMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = self.make_user()

    def test_registration_routes_require_authentication(self):
        for path in ("mfa/status/",):
            with self.subTest(path=path):
                self.assertEqual(
                    self.client.get(BASE + path).status_code,
                    status.HTTP_401_UNAUTHORIZED,
                )
        for path, payload in (
            ("passkeys/register/begin/", {"name": "Laptop"}),
            ("passkeys/login/begin/", {"email": self.user.email}),
        ):
            with self.subTest(path=path):
                response = self.client.post(BASE + path, payload, format="json")
                # login/begin is public; register/begin is not.
                if path.startswith("passkeys/register"):
                    self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
                else:
                    self.assertNotEqual(
                        response.status_code, status.HTTP_401_UNAUTHORIZED
                    )

    def test_listing_passkeys_requires_authentication_and_is_empty_initially(self):
        self.assertEqual(
            self.client.get(BASE + "passkeys/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.login_ok(self.client)
        response = self.client.get(BASE + "passkeys/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["results"], [])
        self.assertEqual(response.data["count"], 0)

    def test_login_begin_accepts_an_email_address(self):
        """Usernameless login is what discoverable credentials are for."""
        response = self.client.post(
            BASE + "passkeys/login/begin/", {"email": self.user.email}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(len(response.data["session_id"]), 32)
        # The assertion options must be scoped to the configured relying party.
        self.assertEqual(response.data["rpId"], settings.REST_AUTH["PASSKEY_RP_ID"])

    def test_login_begin_answers_an_unknown_address_identically(self):
        """An unknown address must not be distinguishable from a known one.

        Both fall through to the discoverable-credential flow, so the response
        carries no hint about whether the account exists.
        """
        unknown = self.client.post(
            BASE + "passkeys/login/begin/",
            {"email": "nobody@test.dev"},
            format="json",
        )
        known = self.client.post(
            BASE + "passkeys/login/begin/",
            {"email": self.user.email},
            format="json",
        )
        self.assertEqual(unknown.status_code, known.status_code)
        self.assertEqual(sorted(unknown.data), sorted(known.data))
        self.assertEqual(unknown.data["rpId"], known.data["rpId"])

    def test_credential_model_records_the_user_and_supports_renaming(self):
        credential = WebAuthnCredential.objects.create(
            user=self.user,
            name="MacBook Pro",
            credential_id=b"\x01\x02\x03",
            public_key=b"key-material",
            sign_count=0,
        )
        self.assertEqual(list(self.user.webauthn_credentials.all()), [credential])
        credential.name = "MacBook"
        credential.save()
        credential.refresh_from_db()
        self.assertEqual(credential.name, "MacBook")
        self.assertEqual(str(credential), "MacBook (user)")

    def test_deleting_a_credential_removes_it(self):
        WebAuthnCredential.objects.create(
            user=self.user,
            name="YubiKey",
            credential_id=b"\x04\x05\x06",
            public_key=b"key-material",
        )
        credential = WebAuthnCredential.objects.get(user=self.user)
        credential.delete()
        self.assertFalse(WebAuthnCredential.objects.filter(user=self.user).exists())

    def test_credentials_are_scoped_to_their_owner(self):
        other = self.make_user(username="other")
        WebAuthnCredential.objects.create(
            user=other,
            name="Theirs",
            credential_id=b"\x07\x08\x09",
            public_key=b"key-material",
        )
        self.login_ok(self.client)
        self.assertEqual(self.client.get(BASE + "passkeys/").data["results"], [])
        detail = self.client.get(
            f"{BASE}passkeys/{WebAuthnCredential.objects.get().pk}/"
        )
        self.assertEqual(detail.status_code, status.HTTP_404_NOT_FOUND)
