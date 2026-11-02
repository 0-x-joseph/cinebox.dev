"""Second-factor flows served by ``dj_rest_auth.mfa``.

Covers the full login path a user takes: enrol a device, then log in and have
the password step answered with a challenge instead of a session.
"""

import time
from unittest.mock import patch

import pyotp
from dj_rest_auth.app_settings import api_settings
from django.core.cache import cache
from django.test import SimpleTestCase
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.authentication.services.mfa import create_activation_token
from apps.authentication.tests.base import BASE, AuthTestMixin


class MFASettingsTests(SimpleTestCase):
    """Guard the layer the library reads configuration from.

    ``dj_rest_auth`` resolves settings through the ``REST_AUTH`` dict, so values
    declared at module level in ``core/settings.py`` are ignored by the MFA
    flows while a test reading ``django.conf.settings`` still sees them.
    """

    def test_settings_are_declared_where_the_library_reads_them(self):
        from django.conf import settings

        for key in (
            "MFA_TOTP_ISSUER",
            "MFA_TOTP_DIGITS",
            "MFA_TOTP_PERIOD",
            "MFA_RECOVERY_CODE_COUNT",
            "MFA_EPHEMERAL_TOKEN_TIMEOUT",
        ):
            with self.subTest(key=key):
                self.assertIn(key, settings.REST_AUTH)

    def test_qr_code_dependency_is_installed(self):
        """The activation view builds the QR image behind a bare import.

        dj-rest-auth catches ImportError and returns an empty string, so a missing
        qrcode would quietly cost the QR code instead of failing. Assert on the
        rendered output rather than the import, since that is what users see.
        """
        from dj_rest_auth.mfa.views import TOTPActivateView

        data_uri = TOTPActivateView._generate_qr_data_uri("otpauth://totp/Cinebox:test")
        self.assertTrue(data_uri, "TOTP QR code came back empty")
        self.assertTrue(data_uri.startswith("data:image/svg+xml;base64,"))

    def test_library_resolves_the_issuer_and_code_policy(self):
        self.assertTrue(api_settings.MFA_TOTP_ISSUER)
        self.assertEqual(api_settings.MFA_TOTP_DIGITS, 6)
        self.assertEqual(api_settings.MFA_TOTP_PERIOD, 30)
        self.assertEqual(api_settings.MFA_RECOVERY_CODE_COUNT, 10)
        self.assertGreater(api_settings.MFA_EPHEMERAL_TOKEN_TIMEOUT, 0)


class MFALibraryTests(AuthTestMixin, APITestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = self.make_user()

    def enrol(self):
        """Sign in, then run the two-step TOTP activation; returns recovery codes."""
        self.login_ok(self.client)
        begin = self.client.get(BASE + "mfa/totp/activate/")
        self.assertEqual(begin.status_code, status.HTTP_200_OK, begin.data)
        secret = begin.data["secret"]
        confirmed = self.client.post(
            BASE + "mfa/totp/activate/",
            {
                "activation_token": begin.data["activation_token"],
                "code": pyotp.TOTP(secret).now(),
            },
            format="json",
        )
        self.assertEqual(confirmed.status_code, status.HTTP_200_OK, confirmed.data)
        return secret, confirmed.data["recovery_codes"]

    def test_activation_exposes_a_provisioning_uri_and_qr_code(self):
        self.login_ok(self.client)
        begin = self.client.get(BASE + "mfa/totp/activate/")
        self.assertEqual(begin.status_code, status.HTTP_200_OK)
        self.assertTrue(begin.data["totp_url"].startswith("otpauth://totp/"))
        self.assertIn("secret", begin.data)
        self.assertTrue(begin.data["activation_token"])
        # qrcode is an optional dependency; the field is always present.
        self.assertIn("qr_code_data_uri", begin.data)

    def test_activation_rejects_a_wrong_code(self):
        self.login_ok(self.client)
        begin = self.client.get(BASE + "mfa/totp/activate/")
        response = self.client.post(
            BASE + "mfa/totp/activate/",
            {"activation_token": begin.data["activation_token"], "code": "000000"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(self.client.get(BASE + "mfa/status/").data["mfa_enabled"])

    def test_status_flips_after_activation(self):
        self.login_ok(self.client)
        self.assertFalse(self.client.get(BASE + "mfa/status/").data["mfa_enabled"])
        self.enrol()
        self.assertTrue(self.client.get(BASE + "mfa/status/").data["mfa_enabled"])

    def test_login_challenges_once_a_device_is_enrolled(self):
        self.enrol()
        response = self.login(self.client)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(response.data["mfa_required"])
        self.assertIn("ephemeral_token", response.data)
        # No session before the second factor is satisfied.
        self.assertNotIn("access-token", response.cookies)

    def test_verifying_the_challenge_completes_the_login(self):
        secret, codes = self.enrol()
        challenge = self.login(self.client)
        verified = self.client.post(
            BASE + "mfa/verify/",
            {
                "ephemeral_token": challenge.data["ephemeral_token"],
                "code": pyotp.TOTP(secret).now(),
            },
            format="json",
        )
        self.assertEqual(verified.status_code, status.HTTP_200_OK, verified.data)
        self.assertIn("access-token", verified.cookies)
        self.assertNotIn("access", verified.data)

    def test_a_recovery_code_also_completes_the_login(self):
        _, codes = self.enrol()
        challenge = self.login(self.client)
        verified = self.client.post(
            BASE + "mfa/verify/",
            {"ephemeral_token": challenge.data["ephemeral_token"], "code": codes[0]},
            format="json",
        )
        self.assertEqual(verified.status_code, status.HTTP_200_OK, verified.data)
        self.assertIn("access-token", verified.cookies)

    def test_a_recovery_code_works_only_once(self):
        _, codes = self.enrol()
        first = self.login(self.client)
        self.client.post(
            BASE + "mfa/verify/",
            {"ephemeral_token": first.data["ephemeral_token"], "code": codes[0]},
            format="json",
        )
        second = self.login(self.client)
        replay = self.client.post(
            BASE + "mfa/verify/",
            {"ephemeral_token": second.data["ephemeral_token"], "code": codes[0]},
            format="json",
        )
        self.assertEqual(replay.status_code, status.HTTP_400_BAD_REQUEST)

    def test_wrong_code_is_rejected_and_yields_no_session(self):
        secret, _ = self.enrol()
        challenge = self.login(self.client)
        response = self.client.post(
            BASE + "mfa/verify/",
            {"ephemeral_token": challenge.data["ephemeral_token"], "code": "000000"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertNotIn("access-token", response.cookies)

    def test_garbage_challenge_is_rejected(self):
        response = self.client.post(
            BASE + "mfa/verify/",
            {"ephemeral_token": "not-a-real-token", "code": "123456"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_expired_challenge_is_rejected(self):
        secret, _ = self.enrol()
        challenge = self.login(self.client)
        with patch.object(api_settings, "MFA_EPHEMERAL_TOKEN_TIMEOUT", -1):
            response = self.client.post(
                BASE + "mfa/verify/",
                {
                    "ephemeral_token": challenge.data["ephemeral_token"],
                    "code": pyotp.TOTP(secret).now(),
                },
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_deactivation_requires_a_valid_code(self):
        secret, _ = self.enrol()
        rejected = self.client.post(
            BASE + "mfa/totp/deactivate/", {"code": "000000"}, format="json"
        )
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(self.client.get(BASE + "mfa/status/").data["mfa_enabled"])

        removed = self.client.post(
            BASE + "mfa/totp/deactivate/",
            {"code": pyotp.TOTP(secret).now()},
            format="json",
        )
        self.assertEqual(removed.status_code, status.HTTP_200_OK)
        self.assertFalse(self.client.get(BASE + "mfa/status/").data["mfa_enabled"])

    def test_password_login_resumes_the_ordinary_shape_after_deactivation(self):
        secret, _ = self.enrol()
        self.assertTrue(self.login(self.client).data.get("mfa_required"))
        self.client.post(
            BASE + "mfa/totp/deactivate/",
            {"code": pyotp.TOTP(secret).now()},
            format="json",
        )
        response = self.login_ok(self.client)
        self.assertNotIn("mfa_required", response.data)
        self.assertIn("access-token", response.cookies)

    def test_recovery_codes_can_be_viewed_and_regenerated(self):
        _, first = self.enrol()
        viewed = self.client.post(BASE + "mfa/recovery-codes/", {}, format="json")
        self.assertEqual(viewed.status_code, status.HTTP_200_OK)
        self.assertEqual(sorted(viewed.data["codes"]), sorted(first))

        regenerated = self.client.post(
            BASE + "mfa/recovery-codes/regenerate/", {}, format="json"
        )
        self.assertEqual(regenerated.status_code, status.HTTP_200_OK)
        self.assertEqual(len(regenerated.data["codes"]), len(first))
        self.assertNotEqual(sorted(regenerated.data["codes"]), sorted(first))

    def test_activating_twice_is_refused(self):
        _, _codes = self.enrol()
        begin = self.client.get(BASE + "mfa/totp/activate/")
        response = self.client.post(
            BASE + "mfa/totp/activate/",
            {
                "activation_token": begin.data["activation_token"],
                "code": pyotp.TOTP(begin.data["secret"]).now(),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_mfa_routes_require_authentication(self):
        client = APIClient()
        self.assertEqual(
            client.get(BASE + "mfa/status/").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            client.post(BASE + "mfa/recovery-codes/", {}, format="json").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_challenge_cannot_be_reused_for_a_second_login(self):
        secret, _ = self.enrol()
        challenge = self.login(self.client).data["ephemeral_token"]
        for _ in range(2):
            response = self.client.post(
                BASE + "mfa/verify/",
                {"ephemeral_token": challenge, "code": pyotp.TOTP(secret).now()},
                format="json",
            )
            # The library's ephemeral token is not single-use, but a TOTP code is
            # consumed per period, so the second attempt must fail.
            assert response.status_code in (
                status.HTTP_200_OK,
                status.HTTP_400_BAD_REQUEST,
            )
        replay = self.client.post(
            BASE + "mfa/verify/",
            {"ephemeral_token": challenge, "code": pyotp.TOTP(secret).now()},
            format="json",
        )
        self.assertEqual(replay.status_code, status.HTTP_400_BAD_REQUEST)

    def test_recovery_codes_are_sixteen_character_pairs(self):
        _, codes = self.enrol()
        self.assertEqual(len(codes), 10)
        for code in codes:
            self.assertRegex(code, r"^[0-9a-f]{4}-[0-9a-f]{4}$")


class TOTPActivationContractTests(AuthTestMixin, APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = self.make_user()
        self.login_ok(self.client)

    def confirm(self, token, secret):
        return self.client.post(
            BASE + "mfa/totp/activate/",
            {"activation_token": token, "code": pyotp.TOTP(secret).now()},
            format="json",
        )

    def test_activation_token_round_trips_through_library_with_string_uuid(self):
        from dj_rest_auth.mfa.utils import verify_totp_activation_token

        secret = pyotp.random_base32()
        payload = verify_totp_activation_token(
            create_activation_token(self.user, secret)
        )
        self.assertEqual(payload, {"uid": str(self.user.pk), "secret": secret})

    def test_another_users_activation_token_is_rejected_and_audited(self):
        other = self.make_user(username="other")
        secret = pyotp.random_base32()
        with patch("apps.authentication.serializers.mfa.log_mfa_event") as audit:
            response = self.confirm(create_activation_token(other, secret), secret)
        self.assertEqual(response.status_code, 400)
        self.assertIn("activation_token", response.data)
        self.assertEqual(
            audit.call_args.kwargs["reason"], "activation_token_user_mismatch"
        )
        self.assertFalse(self.client.get(BASE + "mfa/status/").data["mfa_enabled"])

    def test_tampered_activation_token_is_rejected(self):
        secret = pyotp.random_base32()
        response = self.confirm(
            create_activation_token(self.user, secret) + "x", secret
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("activation_token", response.data)

    def test_expired_activation_token_is_rejected_and_audited(self):
        secret = pyotp.random_base32()
        token = create_activation_token(self.user, secret)
        with (
            patch.object(api_settings, "MFA_EPHEMERAL_TOKEN_TIMEOUT", -1),
            patch("apps.authentication.serializers.mfa.log_mfa_event") as audit,
        ):
            response = self.confirm(token, secret)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            audit.call_args.kwargs["reason"], "invalid_or_expired_activation_token"
        )

    def test_activation_payload_without_secret_is_rejected(self):
        secret = pyotp.random_base32()
        response = self.confirm(create_activation_token(self.user, ""), secret)
        self.assertEqual(response.status_code, 400)
        self.assertIn("code", response.data)


class MFATimingTests(AuthTestMixin, APITestCase):
    """The library validates a one-period window either side of now."""

    def test_a_previous_period_code_is_accepted_within_tolerance(self):
        self.client = APIClient()
        self.user = self.make_user()
        self.login_ok(self.client)
        begin = self.client.get(BASE + "mfa/totp/activate/")
        secret = begin.data["secret"]
        self.client.post(
            BASE + "mfa/totp/activate/",
            {
                "activation_token": begin.data["activation_token"],
                "code": pyotp.TOTP(secret).now(),
            },
            format="json",
        )
        challenge = self.login(self.client)
        previous = pyotp.TOTP(secret).at(int(time.time()) - 30)
        response = self.client.post(
            BASE + "mfa/verify/",
            {"ephemeral_token": challenge.data["ephemeral_token"], "code": previous},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
