from django.conf import settings
from django.http import HttpResponseRedirect
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.authentication.docs import (
    email_verification_sent_schema,
    password_reset_from_key_schema,
    password_reset_requested_schema,
)


def email_confirm_redirect(request, key):
    base = settings.EMAIL_CONFIRM_REDIRECT_BASE_URL.rstrip("/")
    return HttpResponseRedirect(f"{base}/{key}")


def password_reset_confirm_redirect(request, uidb64, token):
    base = settings.PASSWORD_RESET_CONFIRM_REDIRECT_BASE_URL.rstrip("/")
    return HttpResponseRedirect(f"{base}/{uidb64}/{token}")


@email_verification_sent_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def email_verification_sent(request):
    return Response(
        {
            "status": "verification_sent",
            "detail": (
                "Check your inbox and POST the key from the link to "
                "/api/v1/auth/register/verify-email/."
            ),
        }
    )


@password_reset_requested_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def password_reset_requested(request):
    return Response(
        {
            "status": "password_reset_requested",
            "detail": (
                "POST email to /api/v1/auth/password/reset/ to receive a reset link."
            ),
        }
    )


@password_reset_from_key_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def password_reset_from_key(request, uidb36, key):
    return Response(
        {
            "status": "password_reset",
            "detail": (
                "POST uid, token, new_password1 and new_password2 to "
                "/api/v1/auth/password/reset/confirm/ to set the new password."
            ),
        }
    )
