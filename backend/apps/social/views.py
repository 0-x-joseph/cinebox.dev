from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import api_view, permission_classes
from django.contrib.auth import get_user_model
from apps.social.serializers import FollowSerializer
from apps.social.services import (
    follow_user,
    get_followers,
    get_followers_count,
    get_following,
    get_following_count,
    is_following,
    unfollow_user,
)
from apps.activity.services import log_with_req
from apps.activity.choices import EventType
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from django.http import Http404

User = get_user_model()


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def toggle_follow(request, user_id):
    try:
        target_user = get_object_or_404(User, id=user_id)

        follow_status = ""
        if is_following(request.user, target_user):
            unfollow_user(request.user, target_user)
            follow_status = "unfollowed"
        else:
            follow_user(request.user, target_user)
            follow_status = "followed"

        event_type = (
            EventType.FOLLOWED_USER
            if follow_status == "followed"
            else EventType.UNFOLLOWED_USER
        )
        log_with_req(request, event_type, {"target_user_id": user_id})

        return Response({"status": follow_status}, status.HTTP_200_OK)
    except Http404:
        return Response(
            {"error": "UserId does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        return Response(
            {"error": "Internal Server Error - Sorry"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def following_list(request, username):
    try:
        target_user = get_object_or_404(User, username=username)
        follows = get_following(target_user)

        paginator = PageNumberPagination()
        paginator.page_size = 20
        result_page = paginator.paginate_queryset(follows, request)

        if result_page is not None:
            serializer = FollowSerializer(result_page, many=True)
            return paginator.get_paginated_response(serializer.data)
        serializer = FollowSerializer(follows, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
    except Http404:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        return Response(
            {"error": "Could not retrieve following list"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def follower_list(request, username):
    try:
        target_user = get_object_or_404(User, username=username)
        follows = get_followers(target_user)

        paginator = PageNumberPagination()
        paginator.page_size = 20
        result_page = paginator.paginate_queryset(follows, request)

        if result_page is not None:
            serializer = FollowSerializer(result_page, many=True)
            return paginator.get_paginated_response(serializer.data)
        serializer = FollowSerializer(follows, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
    except Http404:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        return Response(
            {"error": "Could not retrieve followers list"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def followers_count(request, username):
    try:
        target_user = get_object_or_404(User, username=username)
        count = get_followers_count(target_user)

        return Response({"followers": count}, status=status.HTTP_200_OK)
    except Http404:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        return Response(
            {"error": f"Could not retrieve followers list"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def following_count(request, username):
    try:
        target_user = get_object_or_404(User, username=username)
        count = get_following_count(target_user)

        return Response({"following": count}, status=status.HTTP_200_OK)
    except Http404:
        return Response(
            {"error": "Username does not exist"}, status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        return Response(
            {"error": f"Could not retrieve followers list"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
