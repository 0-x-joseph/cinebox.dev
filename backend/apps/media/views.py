from rest_framework.response import Response
from rest_framework.decorators import api_view
from rest_framework import status
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)

from apps.media.clients import TMDBClient
from apps.media.serializers import (
    GenresResponseSerializer,
    MediaSearchResponseSerializer,
    MediaSerializer,
    TrendingResponseSerializer,
    MediaDetailSerializer,
)
from apps.media import services

from apps.activity.services import log_with_req
from apps.activity.choices import EventType

MEDIA_TAG = ["Media"]


@extend_schema(
    tags=MEDIA_TAG,
    summary="Get movie details",
    description=(
        "Returns movie details from the local database, or fetches and caches "
        "them from TMDB on the first request."
    ),
    parameters=[
        OpenApiParameter(
            "tmdb_id",
            type=int,
            location=OpenApiParameter.PATH,
            description="TMDB ID of the movie",
            examples=[OpenApiExample("Fight Club", value=550)],
        ),
    ],
    responses={
        200: MediaSerializer,
        200: MediaDetailSerializer,
        500: OpenApiResponse(description="Failed to fetch or store the movie"),
    },
)
@api_view(["GET"])
def get_movie(request, tmdb_id):
    try:
        client = TMDBClient()

        data = services.get_media_detail(tmdb_id, "movie", client)

        log_with_req(request, EventType.MOVIE_VIEW, MediaSerializer(data).data)

        return Response(data, status=status.HTTP_200_OK)
    except Exception:
        return Response({"error": "Unable to load media details."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@extend_schema(
    tags=MEDIA_TAG,
    summary="Get TV show details",
    description=(
        "Returns TV show details from the local database, or fetches and caches "
        "them from TMDB on the first request."
    ),
    parameters=[
        OpenApiParameter(
            "tmdb_id",
            type=int,
            location=OpenApiParameter.PATH,
            description="TMDB ID of the TV show",
            examples=[OpenApiExample("Breaking Bad", value=1396)],
        ),
    ],
    responses={
        200: MediaSerializer,
        200: MediaDetailSerializer,
        500: OpenApiResponse(description="Failed to fetch or store the TV show"),
    },
)
@api_view(["GET"])
def get_tvshow(request, tmdb_id):
    try:
        client = TMDBClient()

        data = services.get_media_detail(tmdb_id, "tv", client)
        log_with_req(request, EventType.TV_VIEW, MediaSerializer(data).data)
        return Response(data, status=status.HTTP_200_OK)
    except Exception:
        return Response({"error": "Unable to load media details."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@extend_schema(
    tags=MEDIA_TAG,
    summary="Search movies",
    description="Searches TMDB for movies matching the query string.",
    parameters=[
        OpenApiParameter(
            "query",
            type=str,
            location=OpenApiParameter.PATH,
            description="Search query string",
        ),
    ],
    responses={
        200: MediaSearchResponseSerializer,
        500: OpenApiResponse(description="Upstream TMDB request failed"),
    },
)
@api_view(["GET"])
def search_movie(request, query):
    try:
        client = TMDBClient()

        movies = services.search_movies(query, client, request.GET.dict())

        log_with_req(request, EventType.SEARCH_QUERY, {"type": "movie", "query": query})
        return Response(movies, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@extend_schema(
    tags=MEDIA_TAG,
    summary="Search TV shows",
    description="Searches TMDB for TV shows matching the query string.",
    parameters=[
        OpenApiParameter(
            "query",
            type=str,
            location=OpenApiParameter.PATH,
            description="Search query string",
        ),
    ],
    responses={
        200: MediaSearchResponseSerializer,
        500: OpenApiResponse(description="Upstream TMDB request failed"),
    },
)
@api_view(["GET"])
def search_tv(request, query):
    try:
        client = TMDBClient()

        tv = services.search_tv(query, client, request.GET.dict())

        log_with_req(
            request,
            EventType.SEARCH_QUERY,
            {"type": "tv", "query": query}.update(request.GET.dict()),
        )
        return Response(tv, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@extend_schema(
    tags=MEDIA_TAG,
    summary="Search movies and TV shows",
    description="Searches TMDB across both movies and TV shows for the query string.",
    parameters=[
        OpenApiParameter(
            "query",
            type=str,
            location=OpenApiParameter.PATH,
            description="Search query string",
        ),
    ],
    responses={
        200: MediaSearchResponseSerializer,
        500: OpenApiResponse(description="Upstream TMDB request failed"),
    },
)
@api_view(["GET"])
def search(request, query):
    try:
        client = TMDBClient()

        data = services.search_multi(query, client, request.GET.dict())

        log_with_req(
            request, EventType.SEARCH_QUERY, {"query": query}.update(request.GET.dict())
        )
        return Response(data, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@extend_schema(
    tags=MEDIA_TAG,
    summary="Discover movies",
    description="Returns movies discovered from TMDB (optionally filtered by query parameters passed through to TMDB).",
    responses={
        200: MediaSearchResponseSerializer,
        500: OpenApiResponse(description="Upstream TMDB request failed"),
    },
)
@api_view(["GET"])
def discover_movies(request):
    try:
        client = TMDBClient()

        data = services.discover_movies(client, request.GET.dict())

        return Response(data, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@extend_schema(
    tags=MEDIA_TAG,
    summary="Discover TV shows",
    description="Returns TV shows discovered from TMDB (optionally filtered by query parameters passed through to TMDB).",
    responses={
        200: MediaSearchResponseSerializer,
        500: OpenApiResponse(description="Upstream TMDB request failed"),
    },
)
@api_view(["GET"])
def discover_tv(request):
    try:
        client = TMDBClient()

        data = services.discover_tv(client, request.GET.dict())

        return Response(data, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@extend_schema(
    tags=MEDIA_TAG,
    summary="Trending media",
    description="Returns the media items currently trending on TMDB.",
    responses={
        200: TrendingResponseSerializer,
        500: OpenApiResponse(description="Upstream TMDB request failed"),
    },
)
@api_view(["GET"])
def trending(request):
    try:
        client = TMDBClient()

        data = services.trending(client, request.GET.dict())

        return Response(data, status=status.HTTP_200_OK)
    except ValueError as e:
        return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@extend_schema(
    tags=MEDIA_TAG,
    summary="List genres",
    description="Returns the available genres for movies and TV shows.",
    responses={
        200: GenresResponseSerializer,
        500: OpenApiResponse(description="Upstream TMDB request failed"),
    },
)
@api_view(["GET"])
def genres(request):
    try:
        client = TMDBClient()

        data = services.get_genres(client, request.GET.dict())

        return Response(data, status=status.HTTP_200_OK)
    except:
        return Response({}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
