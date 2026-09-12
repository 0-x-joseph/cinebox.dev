from apps.media.models import Media

IMAGE_BASE_URL = "https://image.tmdb.org/t/p/original"


def _image_url(path):
    return IMAGE_BASE_URL + path if path else None


def map_movie(data):
    return {
        "tmdb_id": data["id"],
        "media_type": Media.MediaTypeChoices.MOVIE,
        "title": data["title"],
        "overview": data.get("overview"),
        "poster_path": _image_url(data.get("poster_path")),
        "backdrop_path": _image_url(data.get("backdrop_path")),
        "release_date": data.get("release_date"),
        "vote_average": data.get("vote_average"),
        "genres": [g["name"] for g in data.get("genres") or []],
    }


def map_tv(data):
    return {
        "tmdb_id": data["id"],
        "media_type": Media.MediaTypeChoices.TV,
        "title": data["name"],
        "overview": data.get("overview"),
        "poster_path": _image_url(data.get("poster_path")),
        "backdrop_path": _image_url(data.get("backdrop_path")),
        "release_date": data.get("first_air_date"),
        "vote_average": data.get("vote_average"),
        "genres": [g["name"] for g in data.get("genres") or []],
    }


def map_search_item(item, media_type=None):

    if media_type == None:
        media_type = item.get("media_type")

    if media_type == Media.MediaTypeChoices.MOVIE:
        return {
            "tmdb_id": item["id"],
            "media_type": Media.MediaTypeChoices.MOVIE,
            "title": item.get("title"),
            "poster_path": _image_url(item.get("poster_path")),
        }
    elif media_type == Media.MediaTypeChoices.TV:
        return {
            "tmdb_id": item["id"],
            "media_type": Media.MediaTypeChoices.TV,
            "title": item.get("name"),
            "poster_path": _image_url(item.get("poster_path")),
        }
    return None
