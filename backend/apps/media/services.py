import logging

from requests import RequestException

from apps.media.clients import TMDBClient
from apps.media.models import Media
from apps.media.serializers import MediaSerializer
from apps.media.mappers import map_movie, map_tv, map_search_item, map_detail_extras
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
    """
    Return movie from local DB
    or fetch it from TMDB if missing
    """
    media = Media.objects.filter(
        tmdb_id=tmdb_id, media_type=Media.MediaTypeChoices.MOVIE
    ).first()

    if media:
        return media

    if data is None:
        data = client._get(f"movie/{tmdb_id}")

    movie_data = map_movie(data)

    serializer = MediaSerializer(data=movie_data)

    serializer.is_valid(raise_exception=True)

    media = serializer.save()

    return media


def get_or_create_tv(tmdb_id: int, client: TMDBClient, data=None):
    """
    Return TV show from local DB
    or fetch it from TMDB api
    """
    media = Media.objects.filter(
        tmdb_id=tmdb_id, media_type=Media.MediaTypeChoices.TV
    ).first()

    if media:
        return media

    if data is None:
        data = client._get(f"tv/{tmdb_id}")

    tv_data = map_tv(data)

    serializer = MediaSerializer(data=tv_data)

    serializer.is_valid(raise_exception=True)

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
                    "append_to_response": "credits,videos,recommendations,watch/providers",
                },
            )
            extras = map_detail_extras(data, media_type)
        except (RequestException, ValueError, KeyError, TypeError):
            media = Media.objects.filter(tmdb_id=tmdb_id, media_type=media_type).first()
            if media is None:
                raise
            logger.warning("Media enrichment unavailable: %s/%s", media_type, tmdb_id)
            return {**MediaSerializer(media).data, "extras_available": False}
        cache_set(key, extras, DETAIL_TTL)
    loader = get_or_create_movie if media_type == MOVIE else get_or_create_tv
    media = loader(tmdb_id, client, data=data)
    return {**MediaSerializer(media).data, **extras}


def _search_key(kind, query, params, language):
    normalized = dict(params or {})
    page = str(normalized.get("page", 1))
    return (
        f"media:search:{CACHE_VERSION}:{kind}:"
        f"{query.strip().lower()}:{page}:{params_hash(normalized)}:{language}"
    )


def search_movies(query: str, client: TMDBClient, params=None):
    key = _search_key("movies", query, params, _language(client))

    def load():
        default_params = {"query": query}
        if params:
            default_params.update(params)
        data = client._get("search/movie", default_params)

        return {
            "next": data["page"] + 1,
            "previous": data["page"] - 1 if data["page"] > 1 else None,
            "count": data["total_pages"],
            "results": [map_search_item(r, MOVIE) for r in data["results"]],
        }

    return cached(key, SEARCH_TTL, load)


def search_tv(query: str, client: TMDBClient, params=None):
    key = _search_key("tv", query, params, _language(client))

    def load():
        default_params = {"query": query}
        if params:
            default_params.update(params)
        data = client._get("search/tv", default_params)

        return {
            "next": data["page"] + 1,
            "previous": data["page"] - 1 if data["page"] > 1 else None,
            "count": data["total_pages"],
            "results": [map_search_item(r, TV) for r in data["results"]],
        }

    return cached(key, SEARCH_TTL, load)


def search_multi(query: str, client: TMDBClient, params=None):
    key = _search_key("multi", query, params, _language(client))

    def load():
        default_params = {"query": query}
        if params:
            default_params.update(params)
        data = client._get("search/multi", default_params)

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
        raise ValueError("media_type must be one of: all, movie, tv")
    if time_window not in _VALID_TIME_WINDOWS:
        raise ValueError("time_window must be one of: day, week")

    key = f"media:trending:{CACHE_VERSION}:{media_type}:{time_window}:{_language(client)}"

    def load():
        data = client._get(f"trending/{media_type}/{time_window}")
        return {"results": [map_search_item(r) for r in data["results"]]}

    return cached(key, TRENDING_TTL, load)


def discover_movies(client: TMDBClient, params=None):
    normalized = dict(params or {})
    key = f"media:discover:{CACHE_VERSION}:movies:{params_hash(normalized)}:{_language(client)}"

    def load():
        data = client._get("discover/movie", params)

        return {
            "next": data["page"] + 1,
            "previous": data["page"] - 1 if data["page"] > 1 else None,
            "count": data["total_pages"],
            "results": [map_search_item(item, MOVIE) for item in data["results"]],
        }

    return cached(key, DISCOVER_TTL, load)


def discover_tv(client: TMDBClient, params=None):
    normalized = dict(params or {})
    key = f"media:discover:{CACHE_VERSION}:tv:{params_hash(normalized)}:{_language(client)}"

    def load():
        data = client._get("discover/tv", params)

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
        movies = client._get("genre/movie/list", params)
        tv = client._get("genre/tv/list", params)

        return {
            "movies": movies["genres"],
            "tv": tv["genres"],
        }

    return cached(key, GENRES_TTL, load)
