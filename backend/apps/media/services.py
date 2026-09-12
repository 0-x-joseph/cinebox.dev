from apps.media.clients import TMDBClient
from apps.media.models import Media
from apps.media.serializers import MediaSerializer
from apps.media.mappers import map_movie, map_tv, map_search_item


def get_or_create_movie(tmdb_id: int, client: TMDBClient):
    """
    Return movie from local DB
    or fetch it from TMDB if missing
    """
    media = Media.objects.filter(
        tmdb_id=tmdb_id, media_type=Media.MediaTypeChoices.MOVIE
    ).first()

    if media:
        return media

    data = client._get(f"movie/{tmdb_id}")

    movie_data = map_movie(data)

    serializer = MediaSerializer(data=movie_data)

    serializer.is_valid(raise_exception=True)

    media = serializer.save()

    return media


def get_or_create_tv(tmdb_id: int, client: TMDBClient):
    """
    Return TV show from local DB
    or fetch it from TMDB api
    """
    media = Media.objects.filter(
        tmdb_id=tmdb_id, media_type=Media.MediaTypeChoices.TV
    ).first()

    if media:
        return media

    data = client._get(f"tv/{tmdb_id}")

    tv_data = map_tv(data)

    serializer = MediaSerializer(data=tv_data)

    serializer.is_valid(raise_exception=True)

    media = serializer.save()

    return media


MOVIE, TV = Media.MediaTypeChoices.MOVIE, Media.MediaTypeChoices.TV


def search_movies(query: str, client: TMDBClient, params=None):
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


def search_tv(query: str, client: TMDBClient, params=None):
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


def search_multi(query: str, client: TMDBClient, params=None):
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

    data = client._get(f"trending/{media_type}/{time_window}")
    return {"results": [map_search_item(r) for r in data["results"]]}


def discover_movies(client: TMDBClient, params=None):
    data = client._get("discover/movie", params)

    return {
        "next": data["page"] + 1,
        "previous": data["page"] - 1 if data["page"] > 1 else None,
        "count": data["total_pages"],
        "results": [map_search_item(item, MOVIE) for item in data["results"]],
    }


def discover_tv(client: TMDBClient, params=None):
    data = client._get("discover/tv", params)

    return {
        "next": data["page"] + 1,
        "previous": data["page"] - 1 if data["page"] > 1 else None,
        "count": data["total_pages"],
        "results": [map_search_item(item, TV) for item in data["results"]],
    }


def get_genres(client: TMDBClient, params=None):
    movies = client._get("genre/movie/list", params)
    tv = client._get("genre/tv/list", params)

    return {
        "movies": movies["genres"],
        "tv": tv["genres"],
    }
