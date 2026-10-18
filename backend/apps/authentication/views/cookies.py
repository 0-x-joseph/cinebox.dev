"""CSRF protection for credential-entry endpoints that set browser cookies."""

from dj_rest_auth.jwt_auth import JWTCookieAuthentication
from dj_rest_auth.mfa.views import MFALoginView, MFAVerifyView
from dj_rest_auth.passkeys.views import (
    PasskeyLoginBeginView,
    PasskeyLoginCompleteView,
)
from dj_rest_auth.registration.views import RegisterView


class CookieIssuingCSRFMixin:
    """Never mint browser credentials from a forged cross-origin POST.

    Authentication here comes from the submitted password, challenge, or
    WebAuthn assertion, not an existing access cookie. Ignoring ambient JWTs
    also lets users sign in again when a cookie expires or is revoked.
    """

    authentication_classes = ()

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        JWTCookieAuthentication().enforce_csrf(request)


class CookieMFALoginView(CookieIssuingCSRFMixin, MFALoginView):
    pass


class CookieMFAVerifyView(CookieIssuingCSRFMixin, MFAVerifyView):
    pass


class CookieRegisterView(CookieIssuingCSRFMixin, RegisterView):
    pass


class CookiePasskeyLoginBeginView(CookieIssuingCSRFMixin, PasskeyLoginBeginView):
    pass


class CookiePasskeyLoginCompleteView(CookieIssuingCSRFMixin, PasskeyLoginCompleteView):
    pass
