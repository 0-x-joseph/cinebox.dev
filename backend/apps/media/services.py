import logging

from requests import ConnectionError as ReqConnectionError
from requests import RequestException, Timeout

from apps.media.clients import TMDBClient
from apps.media.exceptions import (
    MediaNotFoundError,
    MediaServiceError,
    MediaValidationError,
    TMDBAPIError,
    TMDBConnectionError,
)
from apps.media.mappers import map_detail_extras, map_movie, map_search_item, map_tv
from apps.media.models import Media
from apps.media.serializers import MediaSerializer
from core.cache import CACHE_VERSION, cache_get, cache_set, cached, params_hash

logger = logging.getLogger("trans")

SEARCH_TTL = 600
TRENDING_TTL = 3600
DISCOVER_TTL = 21600
GENRES_TTL = 86400
DETAIL_TTL = 21600


def _language(client):
    return getattr(client, "language", "en-US")


def get_or_create_movie(tmdb_id: int, client: TMDBClient, data=None):
    """Return movie from local DB or fetch it from TMDB if missing."""
    media = Media.objects.filter(
        tmdb_id=tmdb_id, media_type=Media.MediaTypeChoices.MOVIE
    ).first()

    if media:
        return media

    if data is None:
        try:
            data = client._get(f"movie/{tmdb_id}")
        except TMDBAPIError as e:
            if e.status_code == 404:
                raise MediaNotFoundError("movie", tmdb_id)
            raise MediaServiceError(str(e.message)) from e
        except TMDBConnectionError as e:
            raise MediaServiceError(str(e.message)) from e

    try:
        movie_data = map_movie(data)
    except (KeyError, TypeError) as e:
        raise MediaValidationError(
            f"Invalid TMDB response for movie {tmdb_id}: {e}"
        ) from e

    try:
        serializer = MediaSerializer(data=movie_data)
        serializer.is_valid(raise_exception=True)
    except Exception as e:
        raise MediaValidationError(f"Validation error for movie {tmdb_id}: {e}") from e

    media = serializer.save()
    return media


def get_or_create_tv(tmdb_id: int, client: TMDBClient, data=None):
    """Return TV show from local DB or fetch it from TMDB api."""
    media = Media.objects.filter(
        tmdb_id=tmdb_id, media_type=Media.MediaTypeChoices.TV
    ).first()

    if media:
        return media

    if data is None:
        try:
            data = client._get(f"tv/{tmdb_id}")
        except TMDBAPIError as e:
            if e.status_code == 404:
                raise MediaNotFoundError("tv", tmdb_id)
            raise MediaServiceError(str(e.message)) from e
        except TMDBConnectionError as e:
            raise MediaServiceError(str(e.message)) from e

    try:
        tv_data = map_tv(data)
    except (KeyError, TypeError) as e:
        raise MediaValidationError(
            f"Invalid TMDB response for tv {tmdb_id}: {e}"
        ) from e

    try:
        serializer = MediaSerializer(data=tv_data)
        serializer.is_valid(raise_exception=True)
    except Exception as e:
        raise MediaValidationError(f"Validation error for tv {tmdb_id}: {e}") from e

    media = serializer.save()
    return media


MOVIE, TV = Media.MediaTypeChoices.MOVIE, Media.MediaTypeChoices.TV


def get_media_detail(tmdb_id: int, media_type: str, client: TMDBClient):
    key = f"media:detail:{CACHE_VERSION}:{media_type}:{tmdb_id}:{_language(client)}"
    extras = cache_get(key)
    data = None
    if extras is None:
        try:
            data = client._get(
                f"{media_type}/{tmdb_id}",
                {
                    "append_to_response": (
                        "credits,videos,recommendations,watch/providers"
                    )
                },
            )
            extras = map_detail_extras(data, media_type)
        except RequestException, Timeout, ReqConnectionError:
            media = Media.objects.filter(tmdb_id=tmdb_id, media_type=media_type).first()
            if media is None:
                raise MediaNotFoundError(media_type, tmdb_id)
            logger.warning(
                "Media enrichment unavailable",
                extra={
                    "movie.media_type": media_type,
                    "movie.tmdb_id": str(tmdb_id),
                },
            )
            return {**MediaSerializer(media).data, "extras_available": False}
        except TMDBAPIError:
            media = Media.objects.filter(tmdb_id=tmdb_id, media_type=media_type).first()
            if media is None:
                raise MediaNotFoundError(media_type, tmdb_id)
            logger.warning(
                "Media enrichment unavailable",
                extra={
                    "movie.media_type": media_type,
                    "movie.tmdb_id": str(tmdb_id),
                },
            )
            return {**MediaSerializer(media).data, "extras_available": False}
        cache_set(key, extras, DETAIL_TTL)
    try:
        loader = get_or_create_movie if media_type == MOVIE else get_or_create_tv
        media = loader(tmdb_id, client, data=data)
    except MediaNotFoundError:
        raise
    except MediaValidationError:
        raise
    except Exception as e:
        raise MediaServiceError(str(e)) from e
    return {**MediaSerializer(media).data, **extras}


def _search_key(kind, query, params, language):
    normalized = dict(params or {})
    page = str(normalized.get("page", 1))
    return (
        f"media:search:{CACHE_VERSION}:{kind}:"
        f"{query.strip().lower()}:{page}:{params_hash(normalized)}:{language}"
    )


def search_movies(query: str, client: TMDBClient, params=None):
    if not query or not query.strip():
        raise MediaValidationError("Search query cannot be empty")
    key = _search_key("movies", query, params, _language(client))

    def load():
        default_params = {"query": query}
        if params:
            default_params.update(params)
        try:
            data = client._get("search/movie", default_params)
        except TMDBAPIError as e:
            raise MediaServiceError(str(e.message)) from e
        except TMDBConnectionError as e:
            raise MediaServiceError(str(e.message)) from e
        return {
            "next": data["page"] + 1,
            "previous": data["page"] - 1 if data["page"] > 1 else None,
            "count": data["total_pages"],
            "results": [map_search_item(r, MOVIE) for r in data["results"]],
        }

    return cached(key, SEARCH_TTL, load)


def search_tv(query: str, client: TMDBClient, params=None):
    if not query or not query.strip():
        raise MediaValidationError("Search query cannot be empty")
    key = _search_key("tv", query, params, _language(client))

    def load():
        default_params = {"query": query}
        if params:
            default_params.update(params)
        try:
            data = client._get("search/tv", default_params)
        except TMDBAPIError as e:
            raise MediaServiceError(str(e.message)) from e
        except TMDBConnectionError as e:
            raise MediaServiceError(str(e.message)) from e
        return {
            "next": data["page"] + 1,
            "previous": data["page"] - 1 if data["page"] > 1 else None,
            "count": data["total_pages"],
            "results": [map_search_item(r, TV) for r in data["results"]],
        }

    return cached(key, SEARCH_TTL, load)


def search_multi(query: str, client: TMDBClient, params=None):
    if not query or not query.strip():
        raise MediaValidationError("Search query cannot be empty")
    key = _search_key("multi", query, params, _language(client))

    def load():
        default_params = {"query": query}
        if params:
            default_params.update(params)
        try:
            data = client._get("search/multi", default_params)
        except TMDBAPIError as e:
            raise MediaServiceError(str(e.message)) from e
        except TMDBConnectionError as e:
            raise MediaServiceError(str(e.message)) from e
        return {
            "next": data["page"] + 1,
            "previous": data["page"] - 1 if data["page"] > 1 else None,
            "count": data["total_pages"],
            "results": [r for r in (map_search_item(i) for i in data["results"]) if r],
        }

    return cached(key, SEARCH_TTL, load)


_VALID_MEDIA_TYPES = ("all", "movie", "tv")
_VALID_TIME_WINDOWS = ("day", "week")


def trending(client: TMDBClient, params=None):
    params = params or {}
    media_type = str(params.get("media_type", "all")).lower()
    time_window = str(params.get("time_window", "week")).lower()

    if media_type not in _VALID_MEDIA_TYPES:
        raise MediaValidationError(
            f"Invalid media_type '{media_type}'. "
            f"Must be one of: {', '.join(_VALID_MEDIA_TYPES)}"
        )
    if time_window not in _VALID_TIME_WINDOWS:
        raise MediaValidationError(
            f"Invalid time_window '{time_window}'. "
            f"Must be one of: {', '.join(_VALID_TIME_WINDOWS)}"
        )
    key = (
        f"media:trending:{CACHE_VERSION}:{media_type}:{time_window}:{_language(client)}"
    )

    def load():
        try:
            data = client._get(f"trending/{media_type}/{time_window}")
        except TMDBAPIError as e:
            raise MediaServiceError(str(e.message)) from e
        except TMDBConnectionError as e:
            raise MediaServiceError(str(e.message)) from e
        return {"results": [map_search_item(r) for r in data["results"]]}

    return cached(key, TRENDING_TTL, load)


def discover_movies(client: TMDBClient, params=None):
    normalized = dict(params or {})
    key = (
        f"media:discover:{CACHE_VERSION}:movies:"
        f"{params_hash(normalized)}:{_language(client)}"
    )

    def load():
        try:
            data = client._get("discover/movie", params)
        except TMDBAPIError as e:
            raise MediaServiceError(str(e.message)) from e
        except TMDBConnectionError as e:
            raise MediaServiceError(str(e.message)) from e
        return {
            "next": data["page"] + 1,
            "previous": data["page"] - 1 if data["page"] > 1 else None,
            "count": data["total_pages"],
            "results": [map_search_item(item, MOVIE) for item in data["results"]],
        }

    return cached(key, DISCOVER_TTL, load)


def discover_tv(client: TMDBClient, params=None):
    normalized = dict(params or {})
    key = (
        f"media:discover:{CACHE_VERSION}:tv:"
        f"{params_hash(normalized)}:{_language(client)}"
    )

    def load():
        try:
            data = client._get("discover/tv", params)
        except TMDBAPIError as e:
            raise MediaServiceError(str(e.message)) from e
        except TMDBConnectionError as e:
            raise MediaServiceError(str(e.message)) from e
        return {
            "next": data["page"] + 1,
            "previous": data["page"] - 1 if data["page"] > 1 else None,
            "count": data["total_pages"],
            "results": [map_search_item(item, TV) for item in data["results"]],
        }

    return cached(key, DISCOVER_TTL, load)


def get_genres(client: TMDBClient, params=None):
    key = f"media:genres:{CACHE_VERSION}:{_language(client)}"

    def load():
        try:
            movies = client._get("genre/movie/list", params)
            tv = client._get("genre/tv/list", params)
        except TMDBAPIError as e:
            raise MediaServiceError(str(e.message)) from e
        except TMDBConnectionError as e:
            raise MediaServiceError(str(e.message)) from e
        return {
            "movies": movies["genres"],
            "tv": tv["genres"],
        }

    return cached(key, GENRES_TTL, load)
