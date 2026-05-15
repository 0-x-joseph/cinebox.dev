from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import status
from rest_framework.mixins import Response
from rest_framework.permissions import IsAuthenticated
from ..models import User
from ..serializers import UserMeSerializer, UserPublicSerializer


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def me(request):
    if request.method == "GET":
        serializer = UserMeSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)
    else:
        serializer = UserMeSerializer(request.user, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(
                {"message": "User updated successfully"}, status=status.HTTP_200_OK
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_user(request, username):
    try:
        user = User.objects.get(username=username)
        if user.is_private:
            return Response(
                {"message": "user is private"}, status=status.HTTP_204_NO_CONTENT
            )
        serializer = UserPublicSerializer(user)
        return Response(serializer.data, status=status.HTTP_200_OK)
    except:
        return Response(
            {"message": "not user account found with this username"},
            status=status.HTTP_404_NOT_FOUND,
        )
