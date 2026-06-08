from media.clients import TMDBClient
from media.models import Media
from media.serializers import MediaSerializer
from media.mappers import map_movie, map_tv, map_search_item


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


def search_movies(query: str, client: TMDBClient):
    data = client._get("search/movie", params={"query": query})

    return {
        "page": data["page"],
        "total_pages": data["total_pages"],
        "results": [map_search_item(r, MOVIE) for r in data["results"]],
    }


def search_tv(query: str, client: TMDBClient):
    data = client._get("search/tv", params={"query": query})

    return {
        "page": data["page"],
        "total_pages": data["total_pages"],
        "results": [map_search_item(r, TV) for r in data["results"]],
    }


def search_multi(query: str, client: TMDBClient):
    data = client._get("search/multi", params={"query": query})

    return {
        "page": data["page"],
        "total_pages": data["total_pages"],
        "results": [r for r in (map_search_item(i) for i in data["results"]) if r],
    }


def trending(client: TMDBClient, media_type="all", time_window="week"):
    if media_type != "all" or media_type != "tv" or media_type != "movie":
        raise Exception("Unsupported media_type")
    data = client._get(f"trending/{media_type}/{time_window}")

    return {
        "results": [map_search_item(r) for r in data["results"]],
    }


def discover_movies(client: TMDBClient, params=None):
    data = client._get("discover/movie", params)

    return {
        "page": data["page"],
        "total_pages": data["total_pages"],
        "results": [map_search_item(item, MOVIE) for item in data["results"]],
    }


def discover_tv(client: TMDBClient, params=None):
    data = client._get("discover/tv", params)

    return {
        "page": data["page"],
        "total_pages": data["total_pages"],
        "results": [map_search_item(item, TV) for item in data["results"]],
    }


def get_genres(client: TMDBClient):
    movies = client._get("genre/movie/list")
    tv = client._get("genre/tv/list")

    return {
        "movies": movies["genres"],
        "tv": tv["genres"],
    }
