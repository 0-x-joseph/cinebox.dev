from datetime import timedelta

from django.contrib.auth import get_user_model
from rest_framework.decorators import api_view, permission_classes
from rest_framework.mixins import Response
from rest_framework.views import status
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken, AccessToken
from drf_spectacular.utils import OpenApiResponse, extend_schema
from ..serializers import (
    ForgotPasswordSerializer,
    LogoutSerializer,
    ResetPasswordSerializer,
    UserRegisterSerializer,
)

from apps.activity.choices import EventType
from apps.activity.services import log_with_req

User = get_user_model()

AUTH_TAG = ["Authentication"]


@extend_schema(
    tags=AUTH_TAG,
    summary="Register a new account",
    description="Creates a new user account with a username, email and password.",
    request=UserRegisterSerializer,
    responses={
        201: OpenApiResponse(description="Account created successfully"),
        400: OpenApiResponse(
            description="Validation error (missing fields or username already taken)"
        ),
    },
)
@api_view(["POST"])
def register(request):
    serializer = UserRegisterSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save()
        return Response(
            {"messsage": "User created successfully"}, status=status.HTTP_201_CREATED
        )
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(
    tags=AUTH_TAG,
    summary="Log out",
    description="Blacklists the provided refresh token so it can no longer be used to obtain new access tokens.",
    request=LogoutSerializer,
    responses={
        200: OpenApiResponse(description="Logged out successfully"),
        400: OpenApiResponse(description="Missing or invalid refresh token"),
    },
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout(request):
    try:
        refresh = request.data.get("refresh")

        if not refresh:
            return Response(
                {"message": "refresh token is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        token = RefreshToken(refresh)
        token.blacklist()

        log_with_req(request, EventType.LOGOUT)
        return Response(
            {"message": "logged out successfully"}, status=status.HTTP_200_OK
        )

    except:
        return Response(
            {"message": "invalid token"}, status=status.HTTP_400_BAD_REQUEST
        )


@extend_schema(
    tags=AUTH_TAG,
    summary="Request a password reset token",
    description=(
        "If an account exists for the given email, issues a short-lived reset token. "
        "A generic response is returned for unknown emails to prevent account enumeration."
    ),
    request=ForgotPasswordSerializer,
    responses={
        200: OpenApiResponse(
            description=(
                "Reset token issued. In development the token is included in the response body."
            )
        ),
        400: OpenApiResponse(description="Email missing or no account exists"),
    },
)
@api_view(["POST"])
def forgot_password(request):
    email = request.data.get("email")
    generic_response = {
        "message": "if the account exists, a reset token is sent to your email"
    }
    if not email:
        return Response(
            {"message": "email is required"}, status=status.HTTP_400_BAD_REQUEST
        )

    try:
        user = User.objects.get(email=email)
        reset_token = create_reset_token(user)
        # WARNING: This must be emailed not sent directly to the user, update in the future
        log_with_req(request, EventType.FORGOT_PASSWD)
        return Response(
            {**generic_response, "reset_token": reset_token}, status=status.HTTP_200_OK
        )
    except:
        return Response(generic_response, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(
    tags=AUTH_TAG,
    summary="Reset password",
    description="Sets a new password using the reset token issued by the forgot-password endpoint.",
    request=ResetPasswordSerializer,
    responses={
        200: OpenApiResponse(description="Password reset successfully"),
        400: OpenApiResponse(
            description="Invalid or expired token, or passwords do not match"
        ),
    },
)
@api_view(["POST"])
def reset_password(request):
    reset_token = request.data.get("reset_token")
    password = request.data.get("password")
    confirm_password = request.data.get("confirm_password")
    if not reset_token:
        return Response(
            {"message": "token is required"}, status=status.HTTP_400_BAD_REQUEST
        )
    if password != confirm_password:
        return Response(
            {"message": "password do not match"}, status=status.HTTP_400_BAD_REQUEST
        )

    try:
        decoded_token = AccessToken(reset_token)

        if decoded_token["type"] != "password_reset":
            return Response(
                {"message": "invalid token"}, status=status.HTTP_400_BAD_REQUEST
            )
        user_id = decoded_token["user_id"]
        user = User.objects.get(id=user_id)
        user.set_password(password)
        user.save()
        log_with_req(request, EventType.RESET_PASSWD)
        return Response(
            {"message": "password reset successfully"}, status=status.HTTP_200_OK
        )
    except:
        return Response(
            {"message": "invalid or expired token"}, status=status.HTTP_400_BAD_REQUEST
        )


def create_reset_token(user):
    token = AccessToken.for_user(user)
    token.set_exp(lifetime=timedelta(minutes=10))
    token["type"] = "password_reset"
    return str(token)
