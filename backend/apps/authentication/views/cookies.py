from dj_rest_auth.jwt_auth import JWTCookieAuthentication
from dj_rest_auth.mfa.views import MFALoginView, MFAVerifyView
from dj_rest_auth.passkeys.views import (
    PasskeyLoginBeginView,
    PasskeyLoginCompleteView,
)
from dj_rest_auth.registration.views import RegisterView

from apps.authentication.docs import cookie_login_schema, mfa_verify_schema


class CookieIssuingCSRFMixin:
    authentication_classes = ()

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        JWTCookieAuthentication().enforce_csrf(request)


@cookie_login_schema
class CookieMFALoginView(CookieIssuingCSRFMixin, MFALoginView):
    pass


@mfa_verify_schema
class CookieMFAVerifyView(CookieIssuingCSRFMixin, MFAVerifyView):
    pass


class CookieRegisterView(CookieIssuingCSRFMixin, RegisterView):
    pass


class CookiePasskeyLoginBeginView(CookieIssuingCSRFMixin, PasskeyLoginBeginView):
    pass


class CookiePasskeyLoginCompleteView(CookieIssuingCSRFMixin, PasskeyLoginCompleteView):
    pass
