from dj_rest_auth.mfa.audit import log_mfa_event
from dj_rest_auth.mfa.serializers import TOTPActivateConfirmSerializer
from dj_rest_auth.mfa.totp import validate_totp_code
from dj_rest_auth.mfa.utils import verify_totp_activation_token
from django.core.signing import BadSignature, SignatureExpired
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers


class UUIDSafeTOTPActivateConfirmSerializer(TOTPActivateConfirmSerializer):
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


class MFAChallengeSerializer(serializers.Serializer):
    ephemeral_token = serializers.CharField()
    mfa_required = serializers.BooleanField()


class TOTPActivationResponseSerializer(serializers.Serializer):
    recovery_codes = serializers.ListField(child=serializers.CharField())
