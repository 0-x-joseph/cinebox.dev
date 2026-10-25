from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.activity.choices import EventType
from apps.activity.services import log_with_req
from apps.media import services
from apps.media.clients import TMDBClient
from apps.media.exceptions import (
    MediaNotFoundError,
    MediaValidationError,
    TMDBConnectionError,
)
from apps.media.serializers import (
    GenresResponseSerializer,
    MediaDetailSerializer,
    MediaSearchResponseSerializer,
    MediaSerializer,
    TrendingResponseSerializer,
)
from apps.media.services import MediaServiceError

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
        200: MediaDetailSerializer,
        404: OpenApiResponse(description="Movie not found on TMDB"),
        503: OpenApiResponse(description="TMDB API is temporarily unavailable"),
        500: OpenApiResponse(description="An unexpected error occurred"),
    },
)
@api_view(["GET"])
def get_movie(request, tmdb_id):
    try:
        client = TMDBClient()
        data = services.get_media_detail(tmdb_id, "movie", client)
        if request.query_params.get("view") == "true":
            log_with_req(request, EventType.MOVIE_VIEW, MediaSerializer(data).data)
        return Response(data, status=status.HTTP_200_OK)
    except MediaNotFoundError as e:
        return Response({"error": e.message}, status=e.status_code)
    except TMDBConnectionError as e:
        return Response({"error": e.message}, status=e.status_code)
    except MediaValidationError as e:
        return Response({"error": e.message}, status=e.status_code)
    except Exception:
        return Response(
            {"error": "An unexpected error occurred while loading movie details"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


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
        200: MediaDetailSerializer,
        404: OpenApiResponse(description="TV show not found on TMDB"),
        503: OpenApiResponse(description="TMDB API is temporarily unavailable"),
        500: OpenApiResponse(description="An unexpected error occurred"),
    },
)
@api_view(["GET"])
def get_tvshow(request, tmdb_id):
    try:
        client = TMDBClient()
        data = services.get_media_detail(tmdb_id, "tv", client)
        if request.query_params.get("view") == "true":
            log_with_req(request, EventType.TV_VIEW, MediaSerializer(data).data)
        return Response(data, status=status.HTTP_200_OK)
    except MediaNotFoundError as e:
        return Response({"error": e.message}, status=e.status_code)
    except TMDBConnectionError as e:
        return Response({"error": e.message}, status=e.status_code)
    except MediaValidationError as e:
        return Response({"error": e.message}, status=e.status_code)
    except Exception:
        return Response(
            {"error": "An unexpected error occurred while loading TV show details"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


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
        400: OpenApiResponse(description="Invalid or empty search query"),
        503: OpenApiResponse(description="TMDB API is temporarily unavailable"),
        500: OpenApiResponse(description="An unexpected error occurred"),
    },
)
@api_view(["GET"])
def search_movie(request, query):
    try:
        client = TMDBClient()
        movies = services.search_movies(query, client, request.GET.dict())
        log_with_req(request, EventType.SEARCH_QUERY, {"type": "movie", "query": query})
        return Response(movies, status=status.HTTP_200_OK)
    except MediaValidationError as e:
        return Response({"error": e.message}, status=e.status_code)
    except TMDBConnectionError as e:
        return Response({"error": e.message}, status=e.status_code)
    except MediaServiceError as e:
        return Response({"error": e.message}, status=e.status_code)
    except Exception:
        return Response(
            {"error": "An unexpected error occurred while searching for movies"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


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
        400: OpenApiResponse(description="Invalid or empty search query"),
        503: OpenApiResponse(description="TMDB API is temporarily unavailable"),
        500: OpenApiResponse(description="An unexpected error occurred"),
    },
)
@api_view(["GET"])
def search_tv(request, query):
    try:
        client = TMDBClient()
        tv = services.search_tv(query, client, request.GET.dict())
        props = {"type": "tv", "query": query}
        props.update(request.GET.dict())
        log_with_req(request, EventType.SEARCH_QUERY, props)
        return Response(tv, status=status.HTTP_200_OK)
    except MediaValidationError as e:
        return Response({"error": e.message}, status=e.status_code)
    except TMDBConnectionError as e:
        return Response({"error": e.message}, status=e.status_code)
    except MediaServiceError as e:
        return Response({"error": e.message}, status=e.status_code)
    except Exception:
        return Response(
            {"error": "An unexpected error occurred while searching for TV shows"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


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
        400: OpenApiResponse(description="Invalid or empty search query"),
        503: OpenApiResponse(description="TMDB API is temporarily unavailable"),
        500: OpenApiResponse(description="An unexpected error occurred"),
    },
)
@api_view(["GET"])
def search(request, query):
    try:
        client = TMDBClient()
        data = services.search_multi(query, client, request.GET.dict())
        props = {"query": query}
        props.update(request.GET.dict())
        log_with_req(request, EventType.SEARCH_QUERY, props)
        return Response(data, status=status.HTTP_200_OK)
    except MediaValidationError as e:
        return Response({"error": e.message}, status=e.status_code)
    except TMDBConnectionError as e:
        return Response({"error": e.message}, status=e.status_code)
    except MediaServiceError as e:
        return Response({"error": e.message}, status=e.status_code)
    except Exception:
        return Response(
            {"error": "An unexpected error occurred while searching"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@extend_schema(
    tags=MEDIA_TAG,
    summary="Discover movies",
    description=(
        "Returns movies discovered from TMDB "
        "(optionally filtered by query parameters passed through to TMDB)."
    ),
    responses={
        200: MediaSearchResponseSerializer,
        503: OpenApiResponse(description="TMDB API is temporarily unavailable"),
        500: OpenApiResponse(description="An unexpected error occurred"),
    },
)
@api_view(["GET"])
def discover_movies(request):
    try:
        client = TMDBClient()
        data = services.discover_movies(client, request.GET.dict())
        return Response(data, status=status.HTTP_200_OK)
    except TMDBConnectionError as e:
        return Response({"error": e.message}, status=e.status_code)
    except MediaServiceError as e:
        return Response({"error": e.message}, status=e.status_code)
    except Exception:
        return Response(
            {"error": "An unexpected error occurred while discovering movies"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@extend_schema(
    tags=MEDIA_TAG,
    summary="Discover TV shows",
    description=(
        "Returns TV shows discovered from TMDB "
        "(optionally filtered by query parameters passed through to TMDB)."
    ),
    responses={
        200: MediaSearchResponseSerializer,
        503: OpenApiResponse(description="TMDB API is temporarily unavailable"),
        500: OpenApiResponse(description="An unexpected error occurred"),
    },
)
@api_view(["GET"])
def discover_tv(request):
    try:
        client = TMDBClient()
        data = services.discover_tv(client, request.GET.dict())
        return Response(data, status=status.HTTP_200_OK)
    except TMDBConnectionError as e:
        return Response({"error": e.message}, status=e.status_code)
    except MediaServiceError as e:
        return Response({"error": e.message}, status=e.status_code)
    except Exception:
        return Response(
            {"error": "An unexpected error occurred while discovering TV shows"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@extend_schema(
    tags=MEDIA_TAG,
    summary="Trending media",
    description="Returns the media items currently trending on TMDB.",
    responses={
        200: TrendingResponseSerializer,
        400: OpenApiResponse(description="Invalid media_type or time_window parameter"),
        503: OpenApiResponse(description="TMDB API is temporarily unavailable"),
        500: OpenApiResponse(description="An unexpected error occurred"),
    },
)
@api_view(["GET"])
def trending(request):
    try:
        client = TMDBClient()
        data = services.trending(client, request.GET.dict())
        return Response(data, status=status.HTTP_200_OK)
    except MediaValidationError as e:
        return Response({"error": e.message}, status=e.status_code)
    except TMDBConnectionError as e:
        return Response({"error": e.message}, status=e.status_code)
    except MediaServiceError as e:
        return Response({"error": e.message}, status=e.status_code)
    except Exception:
        return Response(
            {"error": "An unexpected error occurred while fetching trending media"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@extend_schema(
    tags=MEDIA_TAG,
    summary="List genres",
    description="Returns the available genres for movies and TV shows.",
    responses={
        200: GenresResponseSerializer,
        503: OpenApiResponse(description="TMDB API is temporarily unavailable"),
        500: OpenApiResponse(description="An unexpected error occurred"),
    },
)
@api_view(["GET"])
def genres(request):
    try:
        client = TMDBClient()
        data = services.get_genres(client, request.GET.dict())
        return Response(data, status=status.HTTP_200_OK)
    except TMDBConnectionError as e:
        return Response({"error": e.message}, status=e.status_code)
    except MediaServiceError as e:
        return Response({"error": e.message}, status=e.status_code)
    except Exception:
        return Response(
            {"error": "An unexpected error occurred while loading genres"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
