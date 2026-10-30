from django.views.decorators.cache import never_cache
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.users.avatar import AvatarService
from apps.users.docs import (
    avatar_delete_schema,
    avatar_upload_schema,
    get_user_schema,
    me_get_schema,
    me_patch_schema,
)
from apps.users.serializers import (
    AvatarUploadSerializer,
    UserMeSerializer,
    UserUpdateResponseSerializer,
    UserUpdateSerializer,
)
from apps.users.services import UserService


@me_get_schema
@me_patch_schema
@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def me(request):
    if request.method == "GET":
        serializer = UserMeSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    serializer = UserUpdateSerializer(request.user, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    UserService.update_profile(request.user, validated_data=serializer.validated_data)
    response = UserUpdateResponseSerializer({"message": "User updated successfully"})
    return Response(response.data, status=status.HTTP_200_OK)


@avatar_upload_schema
@avatar_delete_schema
@api_view(["POST", "DELETE"])
@parser_classes([MultiPartParser, FormParser])
@permission_classes([IsAuthenticated])
def avatar(request):
    if request.method == "DELETE":
        user = AvatarService.remove(request.user)
    else:
        serializer = AvatarUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = AvatarService.upload(request.user, serializer.validated_data["file"])

    return Response(UserMeSerializer(user).data, status=status.HTTP_200_OK)


@never_cache
@get_user_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def get_user(request, username):
    profile = UserService.get_profile(username, viewer=request.user)
    return Response(profile, status=status.HTTP_200_OK)
