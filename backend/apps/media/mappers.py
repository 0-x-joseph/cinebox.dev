from apps.media.models import Media

IMAGE_BASE_URL = "https://image.tmdb.org/t/p/original"


def _image_url(path):
    return IMAGE_BASE_URL + path if path else None


def map_movie(data):
    return {
        "tmdb_id": data["id"],
        "media_type": Media.MediaTypeChoices.MOVIE,
        "title": data["title"] or "Unknown",
        "overview": data.get("overview") or "",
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
        "title": data["name"] or "Unknown",
        "overview": data.get("overview") or "",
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


def map_detail_extras(data, media_type):
    import re

    credits = data.get("credits") or {}
    trailers = [
        {
            "name": video.get("name") or "Trailer",
            "key": video["key"],
            "official": bool(video.get("official")),
        }
        for video in (data.get("videos") or {}).get("results", [])
        if video.get("site") == "YouTube"
        and video.get("type") == "Trailer"
        and re.fullmatch(r"[A-Za-z0-9_-]{6,64}", video.get("key") or "")
    ]
    providers = {}
    for country, options in (
        (data.get("watch/providers") or {}).get("results", {}).items()
    ):
        if not re.fullmatch(r"[A-Z]{2}", country):
            continue
        providers[country] = {
            kind: [
                {
                    "id": item["provider_id"],
                    "name": item["provider_name"],
                    "logo_path": _image_url(item.get("logo_path")),
                }
                for item in options.get(kind, [])
            ]
            for kind in ("flatrate", "rent", "buy", "free", "ads")
        }
    return {
        "extras_available": True,
        "tagline": data.get("tagline") or "",
        "runtime": (
            data.get("runtime")
            if media_type == "movie"
            else next(iter(data.get("episode_run_time") or []), None)
        ),
        "directors": list(
            dict.fromkeys(
                person["name"]
                for person in credits.get("crew", [])
                if person.get("job") == "Director"
            )
        ),
        "creators": [person["name"] for person in data.get("created_by", [])],
        "cast": [
            {
                "id": person["id"],
                "name": person["name"],
                "character": person.get("character") or "",
                "profile_path": _image_url(person.get("profile_path")),
            }
            for person in credits.get("cast", [])[:12]
        ],
        "trailers": sorted(trailers, key=lambda video: not video["official"])[:3],
        "watch_providers": providers,
        "recommendations": [
            map_search_item(item, media_type)
            for item in (data.get("recommendations") or {}).get("results", [])[:8]
        ],
        "languages": [
            item.get("english_name") or item["name"]
            for item in data.get("spoken_languages", [])
        ],
        "studios": [item["name"] for item in data.get("production_companies", [])],
    }
