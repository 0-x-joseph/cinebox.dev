"""Exchange the allauth session for the JWT cookies.

Why this view exists
====================

OAuth2 (42 Intra, Google) is owned by ``django-allauth``, which ends a callback
with a **Django session**, not a JWT. Nothing in the stack bridged that to the
cookie-based auth this project uses: ``dj-rest-auth``'s ``LoginSerializer`` only
accepts ``username``/``email`` + ``password``, and ``SESSION_LOGIN`` merely
controls whether login *creates* a session — it never lets one be redeemed. So a
provider login finished successfully and then dead-ended at a session the API
would not act on. This view is that bridge, and it is the only step 4 of the
social flow.

It is deliberately a separate endpoint rather than a branch inside
``POST /auth/token/``. A login route that mints cookies when a password is
supplied and something different when one is absent is easy to reason about
wrongly, and this one is trivially auditable: session in, cookies out.

Security
========

The session cookie is ambient authority, so this endpoint is treated as
state-changing and unforgeable:

* ``SessionAuthentication`` authenticates the request from the session cookie and
  **enforces CSRF**, so a cross-site POST cannot redeem another user's session.
* It requires ``POST`` only, so it cannot be triggered by an ``<img>`` or a
  top-level navigation.
* The session cookie is marked ``Secure`` so it cannot travel over plaintext.
  It is intentionally *not* confined to the auth routes by path: Django admin
  authenticates with the same session, and a narrowed ``SESSION_COOKIE_PATH``
  breaks every admin login. Cross-site redemption is stopped by the CSRF
  enforcement above, not by cookie scoping.

Second factor
=============

A provider login is already strong authentication, and allauth's own MFA was
removed in this refactor, so this view does **not** re-challenge TOTP. A user who
enrolled TOTP to protect their *password* keeps that protection on
``POST /auth/token/``; presenting a valid Google or 42 assertion is treated as
equivalent to a completed second factor. That is a deliberate policy choice, not
an oversight — see the README's social-login section.
"""

from dj_rest_auth.app_settings import api_settings
from dj_rest_auth.utils import jwt_encode
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView


class SessionLoginView(APIView):
    """Turn an authenticated allauth session into the JWT cookie pair.

    Mirrors ``LoginView.get_response`` so the response body is byte-for-byte the
    shape a password login returns: the same response serializer, the same
    cookie attributes, and no token material in the body (``JWT_AUTH_HTTPONLY``).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_scope = "dj_rest_auth"

    def post(self, request, *args, **kwargs):
        user = request.user
        access_token, refresh_token = jwt_encode(user)

        serializer_class = api_settings.JWT_SERIALIZER
        serializer = serializer_class(
            instance={"user": user, "access": access_token, "refresh": ""},
            context={"request": request, "view": self},
        )
        response = Response(serializer.data, status=status.HTTP_200_OK)

        if api_settings.USE_JWT:
            from dj_rest_auth.jwt_auth import set_jwt_cookies

            set_jwt_cookies(response, access_token, refresh_token)
        return response
