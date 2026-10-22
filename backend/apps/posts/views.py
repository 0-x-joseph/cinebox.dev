from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.media.models import Media
from apps.posts.docs import (
    create_post_schema,
    delete_post_schema,
    feed_schema,
    my_posts_schema,
    post_detail_schema,
    reply_schema,
    thread_schema,
    update_post_schema,
    user_movie_posts_schema,
)
from apps.posts.exceptions import (
    DepthLimitExceeded,
    InvalidPostDataError,
    NotPostAuthorError,
)
from apps.posts.models import Post
from apps.posts.serializers import (
    CreatePostSerializer,
    PostSerializer,
    ReplySerializer,
    UpdatePostSerializer,
    UserMoviePostSerializer,
    UserMoviePostsQuerySerializer,
)
from apps.posts.services import FEED_MAX_LIMIT, PostService
from apps.users.models import User


def _serialize(payload):
    return PostSerializer(payload).data


def _serialize_many(payloads):
    return PostSerializer(payloads, many=True).data


def _parse_feed_params(request):
    sort = request.query_params.get("sort", "hot")
    try:
        limit = int(request.query_params.get("limit", 20))
        offset = int(request.query_params.get("offset", 0))
    except TypeError, ValueError:
        return (
            None,
            None,
            Response(
                {"error": "limit and offset must be integers."},
                status=status.HTTP_400_BAD_REQUEST,
            ),
        )
    if sort not in ("hot", "top", "new"):
        return (
            None,
            None,
            Response(
                {"error": "sort must be one of: hot, top, new."},
                status=status.HTTP_400_BAD_REQUEST,
            ),
        )
    if not 1 <= limit <= FEED_MAX_LIMIT:
        return (
            None,
            None,
            Response(
                {"error": f"limit must be between 1 and {FEED_MAX_LIMIT}."},
                status=status.HTTP_400_BAD_REQUEST,
            ),
        )
    if offset < 0:
        return (
            None,
            None,
            Response(
                {"error": "offset must be >= 0."},
                status=status.HTTP_400_BAD_REQUEST,
            ),
        )
    return sort, (limit, offset), None


@create_post_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_post_view(request):
    serializer = CreatePostSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    media = get_object_or_404(Media, pk=serializer.validated_data["media"])
    try:
        post = PostService.create_post(
            user=request.user,
            media=media,
            title=serializer.validated_data.get("title", ""),
            body=serializer.validated_data.get("body", ""),
        )
    except InvalidPostDataError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(
        _serialize(PostService.detail(post, request.user)),
        status=status.HTTP_201_CREATED,
    )


@reply_schema
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def reply_view(request, post_id):
    parent = get_object_or_404(Post, pk=post_id)
    serializer = ReplySerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        post = PostService.reply(
            user=request.user,
            parent=parent,
            title=serializer.validated_data.get("title", ""),
            body=serializer.validated_data.get("body", ""),
        )
    except (InvalidPostDataError, DepthLimitExceeded) as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(
        _serialize(PostService.detail(post, request.user)),
        status=status.HTTP_201_CREATED,
    )


@post_detail_schema
@api_view(["GET"])
@permission_classes([])
def post_detail_view(request, post_id):
    post = get_object_or_404(Post.objects.select_related("author", "media"), pk=post_id)
    return Response(_serialize(PostService.detail(post, request.user)))


@update_post_schema
@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def update_post_view(request, post_id):
    post = get_object_or_404(Post, pk=post_id)
    serializer = UpdatePostSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        updated = PostService.update_post(
            user=request.user,
            post=post,
            title=serializer.validated_data.get("title"),
            body=serializer.validated_data.get("body"),
        )
    except NotPostAuthorError as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    except InvalidPostDataError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(_serialize(PostService.detail(updated, request.user)))


@delete_post_schema
@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def delete_post_view(request, post_id):
    post = get_object_or_404(Post, pk=post_id)
    try:
        deleted = PostService.delete_post(request.user, post)
    except NotPostAuthorError as e:
        return Response({"error": str(e)}, status=status.HTTP_403_FORBIDDEN)
    return Response(_serialize(PostService.detail(deleted, request.user)))


@thread_schema
@api_view(["GET"])
@permission_classes([])
def thread_view(request, post_id):
    post = get_object_or_404(Post.objects.select_related("author", "media"), pk=post_id)
    if post.parent_id is None:
        root = post
    else:
        root = post.root or post
    items = PostService.thread(root, request.user)
    return Response(_serialize_many(items))


@feed_schema
@api_view(["GET"])
@permission_classes([])
def feed_view(request, media_id):
    media = get_object_or_404(Media, pk=media_id)
    sort, pagination, error = _parse_feed_params(request)
    if error is not None:
        return error
    limit, offset = pagination
    items, total = PostService.feed(
        media, sort=sort, limit=limit, offset=offset, user=request.user
    )
    return Response(
        {"count": total, "results": _serialize_many(items)},
    )


@my_posts_schema
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_posts_view(request):
    try:
        limit = int(request.query_params.get("limit", 20))
        offset = int(request.query_params.get("offset", 0))
    except TypeError, ValueError:
        return Response(
            {"error": "limit and offset must be integers."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    items, total = PostService.list_by_author(
        request.user, limit=limit, offset=offset, user=request.user
    )
    return Response({"count": total, "results": _serialize_many(items)})


@user_movie_posts_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def user_movie_posts_view(request, username):
    owner = get_object_or_404(User, username=username)
    query = UserMoviePostsQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    items, total = PostService.list_movies_by_author(
        owner, viewer=request.user, **query.validated_data
    )
    return Response(
        {"count": total, "results": UserMoviePostSerializer(items, many=True).data}
    )
