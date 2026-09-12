from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import status
from rest_framework.mixins import Response
from rest_framework.permissions import IsAuthenticated
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)
from ..models import User
from ..serializers import UserMeSerializer, UserPublicSerializer
from apps.users import services

USERS_TAG = ["Users"]


@extend_schema(
    methods=["GET"],
    tags=USERS_TAG,
    summary="Get current user profile",
    description="Returns the authenticated user's full profile.",
    responses={200: UserMeSerializer},
)
@extend_schema(
    methods=["PATCH"],
    tags=USERS_TAG,
    summary="Update current user profile",
    description=(
        "Partially updates the authenticated user's editable profile fields. "
        "Read-only fields such as id, email, is_verified and the counters are ignored."
    ),
    request=UserMeSerializer,
    responses={
        200: OpenApiResponse(description="User updated successfully"),
        400: OpenApiResponse(description="Validation error"),
    },
)
@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def me(request):
    if request.method == "GET":
        serializer = UserMeSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)
    else:
        old_username = request.user.username
        serializer = UserMeSerializer(request.user, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            services.invalidate_user_profile(old_username)
            services.invalidate_user_profile(request.user.username)
            return Response(
                {"message": "User updated successfully"}, status=status.HTTP_200_OK
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(
    tags=USERS_TAG,
    summary="Get a public user profile",
    description=(
        "Returns a user's public profile. Private accounts respond with 204 and no body."
    ),
    parameters=[
        OpenApiParameter(
            "username",
            type=str,
            location=OpenApiParameter.PATH,
            description="Username of the account to look up",
            examples=[OpenApiExample("alice", value="alice")],
        ),
    ],
    responses={
        200: UserPublicSerializer,
        204: OpenApiResponse(description="The account is private"),
        404: OpenApiResponse(description="No account found with this username"),
    },
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_user(request, username):
    try:
        profile = services.get_public_profile(username)
        if profile is None:
            return Response(
                {"message": "not user account found with this username"},
                status=status.HTTP_404_NOT_FOUND,
            )
        if profile["private"]:
            return Response(
                {"message": "user is private"}, status=status.HTTP_204_NO_CONTENT
            )
        return Response(profile["data"], status=status.HTTP_200_OK)
    except:
        return Response(
            {"message": "not user account found with this username"},
            status=status.HTTP_404_NOT_FOUND,
        )
