from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import status
from rest_framework.mixins import Response
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated

from apps.users import services
from apps.users.avatar import delete_avatar, store_avatar
from apps.users.docs import (
    avatar_delete_schema,
    avatar_upload_schema,
    get_user_schema,
    me_get_schema,
    me_patch_schema,
)
from apps.users.serializers import UserMeSerializer


@me_get_schema
@me_patch_schema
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


@avatar_upload_schema
@avatar_delete_schema
@api_view(["POST", "DELETE"])
@parser_classes([MultiPartParser, FormParser])
@permission_classes([IsAuthenticated])
def avatar(request):
    """Store or clear the caller's avatar."""
    if request.method == "DELETE":
        delete_avatar(request.user)
    else:
        upload = request.FILES.get("file")
        if upload is None:
            return Response(
                {"file": ["No file was uploaded."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        store_avatar(upload, request.user)

    services.invalidate_user_profile(request.user.username)
    return Response(UserMeSerializer(request.user).data, status=status.HTTP_200_OK)


@get_user_schema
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
    except:  # noqa: E722 -- Preserve the existing catch-all response during lint rollout.
        return Response(
            {"message": "not user account found with this username"},
            status=status.HTTP_404_NOT_FOUND,
        )
