from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.activity.choices import EventType
from apps.activity.services import log_with_req
from apps.media.clients import TMDBClient
from apps.media.docs import (
    discover_movies_schema,
    discover_tv_schema,
    genres_schema,
    movie_detail_schema,
    search_movie_schema,
    search_schema,
    search_tv_schema,
    trending_schema,
    tv_detail_schema,
)
from apps.media.exceptions import MediaException
from apps.media.serializers import (
    MediaDetailQuerySerializer,
    MediaSearchPathSerializer,
    MediaSerializer,
    TrendingQuerySerializer,
)
from apps.media.services import MediaService


@movie_detail_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def get_movie(request, tmdb_id):
    query = MediaDetailQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    try:
        data = MediaService.get_media_detail(tmdb_id, "movie", TMDBClient())
    except MediaException as exc:
        return Response({"error": exc.message}, status=exc.status_code)
    if query.validated_data["view"]:
        log_with_req(request, EventType.MOVIE_VIEW, MediaSerializer(data).data)
    return Response(data)


@tv_detail_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def get_tvshow(request, tmdb_id):
    query = MediaDetailQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    try:
        data = MediaService.get_media_detail(tmdb_id, "tv", TMDBClient())
    except MediaException as exc:
        return Response({"error": exc.message}, status=exc.status_code)
    if query.validated_data["view"]:
        log_with_req(request, EventType.TV_VIEW, MediaSerializer(data).data)
    return Response(data)


@search_movie_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def search_movie(request, query):
    serializer = MediaSearchPathSerializer(data={"query": query})
    serializer.is_valid(raise_exception=True)
    try:
        movies = MediaService.search_movies(
            serializer.validated_data["query"],
            TMDBClient(),
            request.query_params.dict(),
        )
    except MediaException as exc:
        return Response({"error": exc.message}, status=exc.status_code)
    log_with_req(request, EventType.SEARCH_QUERY, {"type": "movie", "query": query})
    return Response(movies)


@search_tv_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def search_tv(request, query):
    serializer = MediaSearchPathSerializer(data={"query": query})
    serializer.is_valid(raise_exception=True)
    try:
        shows = MediaService.search_tv(
            serializer.validated_data["query"],
            TMDBClient(),
            request.query_params.dict(),
        )
    except MediaException as exc:
        return Response({"error": exc.message}, status=exc.status_code)
    properties = {"type": "tv", "query": query}
    properties.update(request.query_params.dict())
    log_with_req(request, EventType.SEARCH_QUERY, properties)
    return Response(shows)


@search_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def search(request, query):
    serializer = MediaSearchPathSerializer(data={"query": query})
    serializer.is_valid(raise_exception=True)
    try:
        data = MediaService.search_multi(
            serializer.validated_data["query"],
            TMDBClient(),
            request.query_params.dict(),
        )
    except MediaException as exc:
        return Response({"error": exc.message}, status=exc.status_code)
    properties = {"query": query}
    properties.update(request.query_params.dict())
    log_with_req(request, EventType.SEARCH_QUERY, properties)
    return Response(data)


@discover_movies_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def discover_movies(request):
    try:
        data = MediaService.discover_movies(TMDBClient(), request.query_params.dict())
    except MediaException as exc:
        return Response({"error": exc.message}, status=exc.status_code)
    return Response(data)


@discover_tv_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def discover_tv(request):
    try:
        data = MediaService.discover_tv(TMDBClient(), request.query_params.dict())
    except MediaException as exc:
        return Response({"error": exc.message}, status=exc.status_code)
    return Response(data)


@trending_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def trending(request):
    query = TrendingQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    try:
        data = MediaService.trending(TMDBClient(), **query.validated_data)
    except MediaException as exc:
        return Response({"error": exc.message}, status=exc.status_code)
    return Response(data)


@genres_schema
@api_view(["GET"])
@permission_classes([AllowAny])
def genres(request):
    try:
        data = MediaService.get_genres(TMDBClient(), request.query_params.dict())
    except MediaException as exc:
        return Response({"error": exc.message}, status=exc.status_code)
    return Response(data)
