"""Request payload and response shapes.

Every authentication endpoint is now served by dj-rest-auth, dj-rest_auth.mfa,
dj_rest_auth.passkeys, or django-allauth, so this package exists only for the
one integration point this app still owns: the email links allauth puts in its
mails, which must point at the SPA instead of backend views.
"""

from apps.authentication.serializers.email import FrontendPasswordResetSerializer

__all__ = ["FrontendPasswordResetSerializer"]
