"""UUID-safe TOTP activation for dj_rest_auth.mfa.

The library signs the activation payload with ``django.core.signing.dumps``,
which JSON-encodes it. A UUID primary key is not JSON-serializable, so
``GET mfa/totp/activate/`` raises ``TypeError`` and returns ``500`` for this
user model. The confirming serializer then compares the decoded ``uid`` against a
``UUID``, so a string uid would also fail that comparison.

Both halves are overridden here, reusing the library's secret generation,
otpauth URI, QR rendering, audit logging, and code validation.
"""

from dj_rest_auth.mfa.audit import log_mfa_event
from dj_rest_auth.mfa.serializers import TOTPActivateConfirmSerializer
from dj_rest_auth.mfa.totp import (
    build_totp_uri,
    generate_totp_secret,
    validate_totp_code,
)
from dj_rest_auth.mfa.utils import verify_totp_activation_token
from dj_rest_auth.mfa.views import TOTPActivateView
from django.core import signing
from django.core.signing import BadSignature, SignatureExpired
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.response import Response

ACTIVATION_SALT = "dj-rest-auth-mfa-activation"


def create_activation_token(user, secret: str) -> str:
    """``create_totp_activation_token`` with the pk rendered as a string."""
    return signing.dumps({"uid": str(user.pk), "secret": secret}, salt=ACTIVATION_SALT)


class UUIDSafeTOTPActivateConfirmSerializer(TOTPActivateConfirmSerializer):
    """Accepts the string uid written by :func:`create_activation_token`."""

    def validate(self, attrs):
        request = self.context["request"]
        try:
            payload = verify_totp_activation_token(attrs["activation_token"])
        except BadSignature, SignatureExpired:
            log_mfa_event(
                "activation_failed",
                user=request.user,
                request=request,
                reason="invalid_or_expired_activation_token",
            )
            raise serializers.ValidationError(
                {"activation_token": _("Invalid or expired activation token.")}
            )

        if str(payload.get("uid")) != str(request.user.pk):
            log_mfa_event(
                "activation_failed",
                user=request.user,
                request=request,
                reason="activation_token_user_mismatch",
            )
            raise serializers.ValidationError(
                {"activation_token": _("Invalid activation token for this user.")}
            )

        secret = payload.get("secret")
        if not secret or not validate_totp_code(secret, attrs["code"]):
            log_mfa_event(
                "activation_failed",
                user=request.user,
                request=request,
                reason="invalid_totp_code",
            )
            raise serializers.ValidationError(
                {
                    "code": _(
                        "Invalid code. Please check your authenticator app "
                        "and try again."
                    )
                }
            )
        attrs["secret"] = secret
        return attrs


class UUIDSafeTOTPActivateView(TOTPActivateView):
    """``TOTPActivateView`` that can round-trip a UUID primary key."""

    def get_serializer_class(self):
        if self.request.method == "POST":
            return UUIDSafeTOTPActivateConfirmSerializer
        return super().get_serializer_class()

    def get(self, request, *args, **kwargs):
        secret = generate_totp_secret()
        totp_url = build_totp_uri(request.user, secret)
        serializer = super().get_serializer_class()(
            instance={
                "secret": secret,
                "totp_url": totp_url,
                "qr_code_data_uri": self._generate_qr_data_uri(totp_url),
                "activation_token": create_activation_token(request.user, secret),
            }
        )
        return Response(serializer.data)
