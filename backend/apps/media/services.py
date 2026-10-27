import logging

from requests import RequestException
from rest_framework.exceptions import ValidationError as SerializerValidationError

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

MOVIE, TV = Media.MediaTypeChoices.MOVIE, Media.MediaTypeChoices.TV


def _language(client):
    return getattr(client, "language", "en-US")


def _search_key(kind, query, params, language):
    normalized = dict(params or {})
    page = str(normalized.get("page", 1))
    return (
        f"media:search:{CACHE_VERSION}:{kind}:"
        f"{query.strip().lower()}:{page}:{params_hash(normalized)}:{language}"
    )


class MediaService:
    """Catalogue persistence, TMDB retrieval, and response caching.

    HTTP input is validated by the view's request serializers. The model
    serializer below validates mapped TMDB data before it is persisted.
    """

    @classmethod
    def _request(cls, client, endpoint, params=None):
        try:
            return client._get(endpoint, params)
        except (TMDBAPIError, TMDBConnectionError) as exc:
            raise MediaServiceError(exc.message) from exc

    @classmethod
    def _get_or_create(cls, tmdb_id, media_type, client, data=None):
        media = Media.objects.filter(tmdb_id=tmdb_id, media_type=media_type).first()
        if media is not None:
            return media

        if data is None:
            try:
                data = client._get(f"{media_type}/{tmdb_id}")
            except TMDBAPIError as exc:
                if exc.status_code == 404:
                    raise MediaNotFoundError(media_type, tmdb_id) from exc
                raise MediaServiceError(exc.message) from exc
            except TMDBConnectionError as exc:
                raise MediaServiceError(exc.message) from exc

        mapper = map_movie if media_type == MOVIE else map_tv
        try:
            mapped = mapper(data)
        except (KeyError, TypeError) as exc:
            raise MediaValidationError(
                f"Invalid TMDB response for {media_type} {tmdb_id}: {exc}"
            ) from exc

        serializer = MediaSerializer(data=mapped)
        try:
            serializer.is_valid(raise_exception=True)
        except SerializerValidationError as exc:
            raise MediaValidationError(
                f"Validation error for {media_type} {tmdb_id}: {exc}"
            ) from exc
        return serializer.save()

    @classmethod
    def get_or_create_movie(cls, tmdb_id: int, client: TMDBClient, data=None):
        return cls._get_or_create(tmdb_id, MOVIE, client, data)

    @classmethod
    def get_or_create_tv(cls, tmdb_id: int, client: TMDBClient, data=None):
        return cls._get_or_create(tmdb_id, TV, client, data)

    @classmethod
    def _detail_without_extras(cls, tmdb_id, media_type):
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

    @classmethod
    def get_media_detail(cls, tmdb_id: int, media_type: str, client: TMDBClient):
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
            except RequestException, TMDBAPIError:
                return cls._detail_without_extras(tmdb_id, media_type)
            cache_set(key, extras, DETAIL_TTL)

        loader = (
            cls.get_or_create_movie if media_type == MOVIE else cls.get_or_create_tv
        )
        media = loader(tmdb_id, client, data=data)
        return {**MediaSerializer(media).data, **extras}

    @classmethod
    def _page_result(cls, data, media_type=None):
        items = (map_search_item(item, media_type) for item in data["results"])
        return {
            "next": data["page"] + 1,
            "previous": data["page"] - 1 if data["page"] > 1 else None,
            "count": data["total_pages"],
            "results": [item for item in items if item is not None],
        }

    @classmethod
    def _search(cls, kind, endpoint, query, client, params, media_type=None):
        key = _search_key(kind, query, params, _language(client))

        def load():
            upstream_params = {"query": query}
            if params:
                upstream_params.update(params)
            data = cls._request(client, endpoint, upstream_params)
            return cls._page_result(data, media_type)

        return cached(key, SEARCH_TTL, load)

    @classmethod
    def search_movies(cls, query: str, client: TMDBClient, params=None):
        return cls._search("movies", "search/movie", query, client, params, MOVIE)

    @classmethod
    def search_tv(cls, query: str, client: TMDBClient, params=None):
        return cls._search("tv", "search/tv", query, client, params, TV)

    @classmethod
    def search_multi(cls, query: str, client: TMDBClient, params=None):
        return cls._search("multi", "search/multi", query, client, params)

    @classmethod
    def trending(
        cls, client: TMDBClient, *, media_type: str = "all", time_window: str = "week"
    ):
        key = (
            f"media:trending:{CACHE_VERSION}:{media_type}:{time_window}:"
            f"{_language(client)}"
        )

        def load():
            data = cls._request(client, f"trending/{media_type}/{time_window}")
            return {"results": [map_search_item(item) for item in data["results"]]}

        return cached(key, TRENDING_TTL, load)

    @classmethod
    def _discover(cls, kind, endpoint, media_type, client, params):
        normalized = dict(params or {})
        key = (
            f"media:discover:{CACHE_VERSION}:{kind}:"
            f"{params_hash(normalized)}:{_language(client)}"
        )

        def load():
            data = cls._request(client, endpoint, params)
            return cls._page_result(data, media_type)

        return cached(key, DISCOVER_TTL, load)

    @classmethod
    def discover_movies(cls, client: TMDBClient, params=None):
        return cls._discover("movies", "discover/movie", MOVIE, client, params)

    @classmethod
    def discover_tv(cls, client: TMDBClient, params=None):
        return cls._discover("tv", "discover/tv", TV, client, params)

    @classmethod
    def get_genres(cls, client: TMDBClient, params=None):
        key = f"media:genres:{CACHE_VERSION}:{_language(client)}"

        def load():
            movies = cls._request(client, "genre/movie/list", params)
            tv = cls._request(client, "genre/tv/list", params)
            return {"movies": movies["genres"], "tv": tv["genres"]}

        return cached(key, GENRES_TTL, load)
