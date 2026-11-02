from dj_rest_auth.mfa.totp import build_totp_uri, generate_totp_secret
from dj_rest_auth.mfa.views import TOTPActivateView
from rest_framework.response import Response

from apps.authentication.docs import totp_activation_schema
from apps.authentication.serializers.mfa import UUIDSafeTOTPActivateConfirmSerializer
from apps.authentication.services.mfa import create_activation_token


@totp_activation_schema
class UUIDSafeTOTPActivateView(TOTPActivateView):
    def get_serializer_class(self):
        if self.request.method == "POST":
            return UUIDSafeTOTPActivateConfirmSerializer
        return super().get_serializer_class()

    def get(self, request, *args, **kwargs):
        secret = generate_totp_secret()
        totp_url = build_totp_uri(request.user, secret)
        serializer = self.get_serializer(
            instance={
                "secret": secret,
                "totp_url": totp_url,
                "qr_code_data_uri": self._generate_qr_data_uri(totp_url),
                "activation_token": create_activation_token(request.user, secret),
            }
        )
        return Response(serializer.data)
