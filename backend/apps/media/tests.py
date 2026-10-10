import copy

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from unittest.mock import Mock, patch
from django.core.cache import cache

from apps.media.exceptions import (
    MediaNotFoundError,
    MediaServiceError,
    MediaValidationError,
    TMDBConnectionError,
)
from apps.media.views import (
    get_movie,
    get_tvshow,
    search_movie,
    search_tv,
    search,
    discover_movies,
    discover_tv,
    trending,
    genres,
)
from apps.media import views
from apps.media.clients import TMDBClient, BASE_URL, re as requests_module
from apps.media.mappers import IMAGE_BASE_URL, map_movie, map_search_item, map_tv
from apps.media.models import Media
from apps.media.serializers import MediaSerializer
from apps.media import services


def movie_payload(**overrides):
    data = {
        "id": 550,
        "title": "Fight Club",
        "overview": "An insomniac office worker and a devil-may-care soapmaker.",
        "poster_path": "/pB8BM7pdSp6B6Ih7QZ4DrQ3PmJK.jpg",
        "backdrop_path": "/hZkgoQYus5vegHoetLkC1zbza7kk.jpg",
        "release_date": "1999-10-15",
        "vote_average": 8.4,
        "genres": [{"id": 18, "name": "Drama"}],
    }
    data.update(overrides)
    return data


def tv_payload(**overrides):
    data = {
        "id": 1396,
        "name": "Breaking Bad",
        "overview": "A high school chemistry teacher diagnosed with cancer.",
        "poster_path": "/ggFHVNu6YYI5L9pCfOacjizRGt.jpg",
        "backdrop_path": "/5b3JvtNEW7NnIcR2eIINNUGKqMo.jpg",
        "first_air_date": "2008-01-20",
        "vote_average": 8.9,
        "genres": [{"id": 18, "name": "Drama"}],
    }
    data.update(overrides)
    return data


def movie_search_item(**overrides):
    data = {
        "id": 157336,
        "media_type": "movie",
        "title": "Interstellar",
        "name": None,
        "poster_path": "/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg",
    }
    data.update(overrides)
    return data


def tv_search_item(**overrides):
    data = {
        "id": 1396,
        "media_type": "tv",
        "title": None,
        "name": "Breaking Bad",
        "poster_path": "/ggFHVNu6YYI5L9pCfOacjizRGt.jpg",
    }
    data.update(overrides)
    return data


def search_response(items):
    return {"page": 1, "total_pages": 1, "results": items}


class FakeClient:
    def __init__(self, payload, responses=None):
        self.payload = copy.deepcopy(payload)
        self.responses = [copy.deepcopy(r) for r in (responses or [])]
        self.calls = []

    def _get(self, endpoint, params=None):
        self.calls.append((endpoint, params))
        if self.responses:
            return self.responses.pop(0)
        return copy.deepcopy(self.payload)


class MediaMapperTests(TestCase):
    def test_map_movie(self):
        result = map_movie(movie_payload())
        self.assertEqual(result["tmdb_id"], 550)
        self.assertEqual(result["media_type"], Media.MediaTypeChoices.MOVIE)
        self.assertEqual(result["title"], "Fight Club")
        self.assertEqual(
            result["poster_path"], IMAGE_BASE_URL + "/pB8BM7pdSp6B6Ih7QZ4DrQ3PmJK.jpg"
        )
        self.assertEqual(
            result["backdrop_path"],
            IMAGE_BASE_URL + "/hZkgoQYus5vegHoetLkC1zbza7kk.jpg",
        )
        self.assertEqual(result["release_date"], "1999-10-15")
        self.assertEqual(result["vote_average"], 8.4)
        self.assertEqual(result["genres"], ["Drama"])

    def test_map_movie_missing_optional_fields(self):
        result = map_movie(movie_payload(poster_path=None, backdrop_path=None))
        self.assertIsNone(result["poster_path"])
        self.assertIsNone(result["backdrop_path"])

    def test_map_movie_missing_genres(self):
        result = map_movie(movie_payload(genres=None))
        self.assertEqual(result["genres"], [])

    def test_map_tv(self):
        result = map_tv(tv_payload())
        self.assertEqual(result["tmdb_id"], 1396)
        self.assertEqual(result["media_type"], Media.MediaTypeChoices.TV)
        self.assertEqual(result["title"], "Breaking Bad")
        self.assertEqual(result["release_date"], "2008-01-20")

    def test_map_search_item_movie(self):
        result = map_search_item(movie_search_item(), Media.MediaTypeChoices.MOVIE)
        self.assertEqual(result["tmdb_id"], 157336)
        self.assertEqual(result["title"], "Interstellar")
        self.assertEqual(result["media_type"], Media.MediaTypeChoices.MOVIE)

    def test_map_search_item_tv(self):
        result = map_search_item(tv_search_item(), Media.MediaTypeChoices.TV)
        self.assertEqual(result["tmdb_id"], 1396)
        self.assertEqual(result["title"], "Breaking Bad")
        self.assertEqual(result["media_type"], Media.MediaTypeChoices.TV)

    def test_map_search_item_infers_type_from_payload(self):
        result = map_search_item(movie_search_item())
        self.assertEqual(result["media_type"], Media.MediaTypeChoices.MOVIE)
        result = map_search_item(tv_search_item())
        self.assertEqual(result["media_type"], Media.MediaTypeChoices.TV)

    def test_map_search_item_unknown_type_returns_none(self):
        item = {
            "id": 1,
            "media_type": "person",
            "name": "Someone",
            "profile_path": "/p.jpg",
        }
        self.assertIsNone(map_search_item(item))

    def test_map_search_item_missing_poster(self):
        result = map_search_item(movie_search_item(poster_path=None))
        self.assertIsNone(result["poster_path"])


class TMDBClientTests(TestCase):
    def setUp(self):
        self.client = TMDBClient()
        cache.clear()

    def _mock_response(self, payload=None):
        mock_res = Mock()
        mock_res.json.return_value = payload if payload is not None else {"ok": True}
        mock_res.raise_for_status.return_value = None
        return mock_res

    def test_get_builds_url_and_default_params(self):
        with patch.object(
            requests_module, "get", return_value=self._mock_response()
        ) as mock_get:
            result = self.client._get("movie/550")

        self.assertEqual(result, {"ok": True})
        args, kwargs = mock_get.call_args
        self.assertEqual(args[0], f"{BASE_URL}/movie/550")
        self.assertEqual(kwargs["params"]["api_key"], settings.TMDB_API_KEY)
        self.assertEqual(kwargs["params"]["language"], "en-US")
        self.assertNotIn("page", kwargs["params"])

    def test_get_includes_page_when_set(self):
        with patch.object(
            requests_module, "get", return_value=self._mock_response()
        ) as mock_get:
            TMDBClient(page=2)._get("movie/550")

        _, kwargs = mock_get.call_args
        self.assertEqual(kwargs["params"]["page"], 2)

    def test_get_merges_extra_params(self):
        with patch.object(
            requests_module, "get", return_value=self._mock_response()
        ) as mock_get:
            self.client._get("search/movie", params={"query": "fight club"})

        _, kwargs = mock_get.call_args
        self.assertEqual(kwargs["params"]["query"], "fight club")


class MediaServiceTests(TestCase):
    def setUp(self):
        self.movie = movie_payload()
        self.tv = tv_payload()
        cache.clear()

    def test_get_or_create_movie_creates_record(self):
        media = services.get_or_create_movie(550, FakeClient(self.movie))
        self.assertEqual(Media.objects.count(), 1)
        self.assertEqual(media.tmdb_id, 550)
        self.assertEqual(media.media_type, Media.MediaTypeChoices.MOVIE)
        self.assertEqual(media.title, "Fight Club")

    def test_get_or_create_movie_returns_cached(self):
        client = FakeClient(self.movie)
        services.get_or_create_movie(550, client)
        media = services.get_or_create_movie(550, client)
        self.assertEqual(client.calls, [("movie/550", None)])
        self.assertEqual(Media.objects.count(), 1)
        self.assertEqual(media.id, Media.objects.get(tmdb_id=550).id)

    def test_get_or_create_tv_creates_record(self):
        media = services.get_or_create_tv(1396, FakeClient(self.tv))
        self.assertEqual(media.tmdb_id, 1396)
        self.assertEqual(media.media_type, Media.MediaTypeChoices.TV)
        self.assertEqual(media.title, "Breaking Bad")

    def test_get_or_create_movie_invalid_payload_raises(self):
        with self.assertRaises(Exception):
            services.get_or_create_movie(550, FakeClient({"id": 550}))

    def test_search_movies(self):
        client = FakeClient(search_response([movie_search_item()]))
        result = services.search_movies("interstellar", client)
        self.assertEqual(result["next"], 2)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(
            result["results"][0]["media_type"], Media.MediaTypeChoices.MOVIE
        )
        self.assertEqual(result["results"][0]["title"], "Interstellar")

    def test_search_tv(self):
        client = FakeClient(search_response([tv_search_item()]))
        result = services.search_tv("breaking bad", client)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(result["results"][0]["title"], "Breaking Bad")

    def test_search_multi_filters_non_media_types(self):
        results = [
            movie_search_item(),
            tv_search_item(),
            {
                "id": 3,
                "media_type": "person",
                "name": "Some Person",
                "profile_path": "/p.jpg",
            },
        ]
        client = FakeClient(search_response(results))
        result = services.search_multi("query", client)
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(
            result["results"][0]["media_type"], Media.MediaTypeChoices.MOVIE
        )
        self.assertEqual(result["results"][1]["media_type"], Media.MediaTypeChoices.TV)

    def test_trending_valid_media_type(self):
        client = FakeClient({"results": [movie_search_item(media_type="movie")]})
        result = services.trending(client, {"media_type": "movie"})
        self.assertEqual(len(result["results"]), 1)

    def test_trending_default_media_type(self):
        client = FakeClient({"results": [movie_search_item(media_type="movie")]})
        result = services.trending(client)
        self.assertEqual(client.calls[0][0], "trending/all/week")
        self.assertEqual(len(result["results"]), 1)

    def test_trending_invalid_media_type_raises(self):
        with self.assertRaises(Exception):
            services.trending(FakeClient({}), {"media_type": "weird"})

    def test_discover_movies(self):
        client = FakeClient(search_response([movie_search_item()]))
        result = services.discover_movies(client)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(client.calls[0][0], "discover/movie")

    def test_discover_tv(self):
        client = FakeClient(search_response([tv_search_item()]))
        result = services.discover_tv(client)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(client.calls[0][0], "discover/tv")

    def test_get_genres(self):
        movie_genres = {"genres": [{"id": 28, "name": "Action"}]}
        tv_genres = {"genres": [{"id": 10765, "name": "Sci-Fi & Fantasy"}]}
        client = FakeClient(None, responses=[movie_genres, tv_genres])
        result = services.get_genres(client)
        self.assertEqual(result["movies"], movie_genres["genres"])
        self.assertEqual(result["tv"], tv_genres["genres"])


class MediaModelSerializerTests(TestCase):
    def test_serializer_includes_all_fields(self):
        media = Media.objects.create(
            tmdb_id=11,
            media_type=Media.MediaTypeChoices.MOVIE,
            title="Serialized",
            overview="overview",
            poster_path="https://example.com/p.jpg",
            backdrop_path="https://example.com/b.jpg",
            release_date="2024-01-01",
            vote_average=7.0,
        )
        data = MediaSerializer(media).data
        self.assertEqual(data["title"], "Serialized")
        self.assertEqual(data["media_type"], Media.MediaTypeChoices.MOVIE)
        self.assertEqual(data["tmdb_id"], 11)


class MediaAPITests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        cache.clear()

    def _mock_tmdb(self, payload, responses=None):
        patcher = patch.object(views, "TMDBClient")
        mock_class = patcher.start()
        self.addCleanup(patcher.stop)
        mock_class.return_value._get.return_value = copy.deepcopy(payload)
        if responses:
            mock_class.return_value._get.side_effect = [
                copy.deepcopy(r) for r in responses
            ]
        mock_class.return_value.language = "en-US"
        return mock_class

    def test_get_movie(self):
        self._mock_tmdb(movie_payload())
        response = self.client.get(reverse("get-movie", args=[550]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["title"], "Fight Club")
        self.assertTrue(Media.objects.filter(tmdb_id=550).exists())

    def test_get_movie_caches_after_first_fetch(self):
        mock_class = self._mock_tmdb(movie_payload())
        reverse_url = reverse("get-movie", args=[969681])
        self.client.get(reverse_url)
        self.client.get(reverse_url)
        self.assertEqual(Media.objects.count(), 1)

    def test_get_tvshow(self):
        self._mock_tmdb(tv_payload())
        response = self.client.get(reverse("get-tvshow", args=[1396]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["title"], "Breaking Bad")
        self.assertTrue(Media.objects.filter(tmdb_id=1396).exists())

    def test_get_movie_api_error_returns_500(self):
        mock_class = self._mock_tmdb(movie_payload())
        mock_class.return_value._get.side_effect = Exception("boom")
        response = self.client.get(reverse("get-movie", args=[550]))
        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertIn("error", response.data)
        self.assertNotEqual(response.data["error"], "")

    def test_get_movie_not_found(self):
        from apps.media.exceptions import MediaNotFoundError

        mock_class = self._mock_tmdb(movie_payload())
        mock_class.return_value._get.side_effect = MediaNotFoundError("movie", 99999)
        response = self.client.get(reverse("get-movie", args=[99999]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertIn("not found", response.data["error"].lower())

    def test_get_movie_tmdb_connection_error(self):
        from apps.media.exceptions import TMDBConnectionError

        mock_class = self._mock_tmdb(movie_payload())
        mock_class.return_value._get.side_effect = TMDBConnectionError()
        response = self.client.get(reverse("get-movie", args=[550]))
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertIn("Unable to connect", response.data["error"])

    def test_search_movie_api_error_returns_500(self):
        mock_class = self._mock_tmdb(search_response([movie_search_item()]))
        with patch.object(services, "search_multi", side_effect=Exception("boom")):
            response = self.client.get(reverse("search", args=["query"]))
        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertIn("error", response.data)
        self.assertNotEqual(response.data["error"], "")

    def test_search_movie_tmdb_connection_error(self):
        from apps.media.exceptions import TMDBConnectionError

        self._mock_tmdb(search_response([movie_search_item()]))
        with patch.object(
            services, "search_multi", side_effect=TMDBConnectionError("Timeout")
        ):
            response = self.client.get(reverse("search", args=["query"]))
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    def test_trending_invalid_params(self):
        from apps.media.exceptions import MediaValidationError

        mock_class = self._mock_tmdb(
            {"results": [movie_search_item(media_type="movie")]}
        )
        mock_class.return_value._get.side_effect = MediaValidationError(
            "Invalid media_type"
        )
        response = self.client.get(reverse("trending") + "?media_type=invalid")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", response.data)

    def test_genres_tmdb_connection_error(self):
        from apps.media.exceptions import TMDBConnectionError

        mock_class = self._mock_tmdb(None)
        mock_class.return_value._get.side_effect = TMDBConnectionError(
            "Unable to connect"
        )
        response = self.client.get(reverse("genres"))
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertIn("Unable to connect", response.data["error"])

    def test_discover_movies_tmdb_connection_error(self):
        from apps.media.exceptions import TMDBConnectionError

        mock_class = self._mock_tmdb(search_response([movie_search_item()]))
        mock_class.return_value._get.side_effect = TMDBConnectionError("Timeout")
        response = self.client.get(reverse("discover-movie"))
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    def test_get_movie_missing_fields(self):
        self._mock_tmdb(
            movie_payload(
                overview=None,
                poster_path=None,
                backdrop_path=None,
                release_date=None,
                vote_average=None,
            )
        )
        response = self.client.get(reverse("get-movie", args=[550]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(Media.objects.filter(tmdb_id=550).exists())
        self.assertIsNone(Media.objects.get(tmdb_id=550).overview)
        self.assertIsNone(Media.objects.get(tmdb_id=550).poster_path)

    def test_get_tvshow_missing_fields(self):
        self._mock_tmdb(
            tv_payload(
                overview=None,
                poster_path=None,
                backdrop_path=None,
                first_air_date=None,
                vote_average=None,
            )
        )
        response = self.client.get(reverse("get-tvshow", args=[1396]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(Media.objects.get(tmdb_id=1396).overview)

    def test_search_movie(self):
        self._mock_tmdb(search_response([movie_search_item()]))
        response = self.client.get(reverse("search-movie", args=["interstellar"]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["title"], "Interstellar")

    def test_search_tv(self):
        self._mock_tmdb(search_response([tv_search_item()]))
        response = self.client.get(reverse("search-tv", args=["breaking bad"]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["title"], "Breaking Bad")

    def test_generic_search_returns_movies_and_tv(self):
        results = [
            movie_search_item(),
            tv_search_item(),
            {
                "id": 3,
                "media_type": "person",
                "name": "Some Person",
                "profile_path": "/p.jpg",
            },
        ]
        self._mock_tmdb(search_response(results))
        response = self.client.get(reverse("search", args=["query"]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        media_types = {r["media_type"] for r in response.data["results"]}
        self.assertEqual(
            media_types, {Media.MediaTypeChoices.MOVIE, Media.MediaTypeChoices.TV}
        )
        self.assertEqual(len(response.data["results"]), 2)

    def test_discover_movies(self):
        self._mock_tmdb(search_response([movie_search_item()]))
        response = self.client.get(reverse("discover-movie"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)

    def test_discover_tv(self):
        self._mock_tmdb(search_response([tv_search_item()]))
        response = self.client.get(reverse("discover-tv"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)

    def test_trending(self):
        self._mock_tmdb({"results": [movie_search_item(media_type="movie")]})
        response = self.client.get(reverse("trending"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)

    def test_genres(self):
        movie_genres = {"genres": [{"id": 28, "name": "Action"}]}
        tv_genres = {"genres": [{"id": 10765, "name": "Sci-Fi & Fantasy"}]}
        mock_class = self._mock_tmdb(None)
        mock_class.return_value._get.side_effect = [movie_genres, tv_genres]
        response = self.client.get(reverse("genres"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["movies"], movie_genres["genres"])
        self.assertEqual(response.data["tv"], tv_genres["genres"])

    def test_get_movie_with_null_fields(self):
        self._mock_tmdb(
            movie_payload(
                overview=None,
                poster_path=None,
                backdrop_path=None,
                release_date=None,
                vote_average=None,
            )
        )
        response = self.client.get(reverse("get-movie", args=[550]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["overview"])
        self.assertIsNone(response.data["poster_path"])

    def test_get_tvshow_with_null_fields(self):
        self._mock_tmdb(
            tv_payload(
                overview=None,
                poster_path=None,
                backdrop_path=None,
                first_air_date=None,
                vote_average=None,
            )
        )
        response = self.client.get(reverse("get-tvshow", args=[1396]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["overview"])
        self.assertIsNone(response.data["poster_path"])

    def test_search_movie_with_no_results(self):
        self._mock_tmdb({"page": 1, "total_pages": 0, "results": []})
        response = self.client.get(reverse("search-movie", args=["nonexistent"]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 0)
        self.assertEqual(response.data["count"], 0)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
)
class MediaCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        self.movie = movie_payload()
        self.tv = tv_payload()

    def test_search_movies_serves_second_call_from_cache(self):
        client = FakeClient(search_response([movie_search_item()]))
        first = services.search_movies("interstellar", client)
        second = services.search_movies("interstellar", client)
        self.assertEqual(first, second)
        self.assertEqual(len(client.calls), 1)

    def test_search_movies_different_query_misses_cache(self):
        client = FakeClient(search_response([movie_search_item()]))
        services.search_movies("interstellar", client)
        services.search_movies("dune", client)
        self.assertEqual(len(client.calls), 2)

    def test_search_movies_different_page_misses_cache(self):
        client = FakeClient(search_response([movie_search_item()]))
        services.search_movies("interstellar", client)
        services.search_movies("interstellar", client, {"page": 2})
        self.assertEqual(len(client.calls), 2)

    def test_trending_serves_second_call_from_cache(self):
        client = FakeClient({"results": [movie_search_item(media_type="movie")]})
        first = services.trending(client, {"media_type": "movie"})
        second = services.trending(client, {"media_type": "movie"})
        self.assertEqual(first, second)
        self.assertEqual(len(client.calls), 1)

    def test_trending_different_window_misses_cache(self):
        client = FakeClient({"results": [movie_search_item(media_type="movie")]})
        services.trending(client, {"time_window": "day"})
        services.trending(client, {"time_window": "week"})
        self.assertEqual(len(client.calls), 2)

    def test_discover_movies_serves_second_call_from_cache(self):
        client = FakeClient(search_response([movie_search_item()]))
        services.discover_movies(client)
        services.discover_movies(client)
        self.assertEqual(len(client.calls), 1)

    def test_genres_serves_second_call_from_cache(self):
        movie_genres = {"genres": [{"id": 28, "name": "Action"}]}
        tv_genres = {"genres": [{"id": 10765, "name": "Sci-Fi & Fantasy"}]}
        client = FakeClient(None, responses=[movie_genres, tv_genres])
        first = services.get_genres(client)
        second = services.get_genres(client)
        self.assertEqual(first, second)
        self.assertEqual(len(client.calls), 2)

    def test_detail_extras_served_from_cache_on_second_call(self):
        client = FakeClient(self.movie)
        first = services.get_media_detail(550, "movie", client)
        second = services.get_media_detail(550, "movie", client)
        self.assertEqual(first, second)
        self.assertTrue(first["extras_available"])
        self.assertEqual(len(client.calls), 1)

    def test_cache_failure_falls_back_to_tmdb(self):
        client = FakeClient(search_response([movie_search_item()]))
        with patch("core.cache.cache") as mock_cache:
            mock_cache.get.side_effect = Exception("redis down")
            mock_cache.set.side_effect = Exception("redis down")
            result = services.search_movies("interstellar", client)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(len(client.calls), 1)

    def test_cache_set_failure_still_returns_result(self):
        client = FakeClient(search_response([movie_search_item()]))
        with patch("core.cache.cache") as mock_cache:
            mock_cache.get.return_value = None
            mock_cache.set.side_effect = Exception("redis down")
            result = services.search_movies("interstellar", client)
        self.assertEqual(len(result["results"]), 1)
