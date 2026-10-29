import copy
from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import Mock, patch

from django.conf import settings
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import include, path, reverse
from requests import Timeout
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.activity.choices import EventType
from apps.activity.models import Activity
from apps.ai_gateway.models import Interaction
from apps.media import views
from apps.media.clients import BASE_URL, TMDBClient
from apps.media.clients import re as requests_module
from apps.media.exceptions import (
    MediaNotFoundError,
    MediaServiceError,
    MediaValidationError,
    TMDBAPIError,
    TMDBConnectionError,
)
from apps.media.mappers import IMAGE_BASE_URL, map_movie, map_search_item, map_tv
from apps.media.models import Media
from apps.media.serializers import (
    MediaDetailQuerySerializer,
    MediaSearchPathSerializer,
    MediaSearchResponseSerializer,
    MediaSerializer,
    TrendingQuerySerializer,
)
from apps.media.services import MediaService
from apps.users.models import User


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
        media = MediaService.get_or_create_movie(550, FakeClient(self.movie))
        self.assertEqual(Media.objects.count(), 1)
        self.assertEqual(media.tmdb_id, 550)
        self.assertEqual(media.media_type, Media.MediaTypeChoices.MOVIE)
        self.assertEqual(media.title, "Fight Club")

    def test_get_or_create_movie_returns_cached(self):
        client = FakeClient(self.movie)
        MediaService.get_or_create_movie(550, client)
        media = MediaService.get_or_create_movie(550, client)
        self.assertEqual(client.calls, [("movie/550", None)])
        self.assertEqual(Media.objects.count(), 1)
        self.assertEqual(media.id, Media.objects.get(tmdb_id=550).id)

    def test_get_or_create_tv_creates_record(self):
        media = MediaService.get_or_create_tv(1396, FakeClient(self.tv))
        self.assertEqual(media.tmdb_id, 1396)
        self.assertEqual(media.media_type, Media.MediaTypeChoices.TV)
        self.assertEqual(media.title, "Breaking Bad")

    def test_get_or_create_movie_invalid_payload_raises(self):
        with self.assertRaises(Exception):
            MediaService.get_or_create_movie(550, FakeClient({"id": 550}))

    def test_search_movies(self):
        client = FakeClient(search_response([movie_search_item()]))
        result = MediaService.search_movies("interstellar", client)
        self.assertEqual(result["next"], 2)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(
            result["results"][0]["media_type"], Media.MediaTypeChoices.MOVIE
        )
        self.assertEqual(result["results"][0]["title"], "Interstellar")

    def test_search_tv(self):
        client = FakeClient(search_response([tv_search_item()]))
        result = MediaService.search_tv("breaking bad", client)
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
        result = MediaService.search_multi("query", client)
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(
            result["results"][0]["media_type"], Media.MediaTypeChoices.MOVIE
        )
        self.assertEqual(result["results"][1]["media_type"], Media.MediaTypeChoices.TV)

    def test_trending_valid_media_type(self):
        client = FakeClient({"results": [movie_search_item(media_type="movie")]})
        result = MediaService.trending(client, media_type="movie")
        self.assertEqual(len(result["results"]), 1)

    def test_trending_default_media_type(self):
        client = FakeClient({"results": [movie_search_item(media_type="movie")]})
        result = MediaService.trending(client)
        self.assertEqual(client.calls[0][0], "trending/all/week")
        self.assertEqual(len(result["results"]), 1)

    def test_trending_invalid_media_type_is_rejected_by_serializer(self):
        serializer = TrendingQuerySerializer(data={"media_type": "weird"})
        self.assertFalse(serializer.is_valid())
        self.assertIn("media_type", serializer.errors)

    def test_discover_movies(self):
        client = FakeClient(search_response([movie_search_item()]))
        result = MediaService.discover_movies(client)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(client.calls[0][0], "discover/movie")

    def test_discover_tv(self):
        client = FakeClient(search_response([tv_search_item()]))
        result = MediaService.discover_tv(client)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(client.calls[0][0], "discover/tv")

    def test_get_genres(self):
        movie_genres = {"genres": [{"id": 28, "name": "Action"}]}
        tv_genres = {"genres": [{"id": 10765, "name": "Sci-Fi & Fantasy"}]}
        client = FakeClient(None, responses=[movie_genres, tv_genres])
        result = MediaService.get_genres(client)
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
        _mock_class = self._mock_tmdb(movie_payload())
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
        self.assertIn("detail", response.data)
        self.assertNotIn("boom", response.content.decode())

    def test_get_movie_not_found(self):

        mock_class = self._mock_tmdb(movie_payload())
        mock_class.return_value._get.side_effect = MediaNotFoundError("movie", 99999)
        response = self.client.get(reverse("get-movie", args=[99999]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertIn("not found", response.data["error"].lower())

    def test_get_movie_tmdb_connection_error(self):

        mock_class = self._mock_tmdb(movie_payload())
        mock_class.return_value._get.side_effect = TMDBConnectionError()
        response = self.client.get(reverse("get-movie", args=[550]))
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertIn("Unable to connect", response.data["error"])

    def test_search_movie_api_error_returns_500(self):
        _mock_class = self._mock_tmdb(search_response([movie_search_item()]))
        with patch.object(MediaService, "search_multi", side_effect=Exception("boom")):
            response = self.client.get(reverse("search", args=["query"]))
        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertIn("detail", response.data)
        self.assertNotIn("boom", response.content.decode())

    def test_search_movie_tmdb_connection_error(self):

        self._mock_tmdb(search_response([movie_search_item()]))
        with patch.object(
            MediaService, "search_multi", side_effect=TMDBConnectionError("Timeout")
        ):
            response = self.client.get(reverse("search", args=["query"]))
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    def test_trending_invalid_params(self):

        mock_class = self._mock_tmdb(
            {"results": [movie_search_item(media_type="movie")]}
        )
        mock_class.return_value._get.side_effect = MediaValidationError(
            "Invalid media_type"
        )
        response = self.client.get(reverse("trending") + "?media_type=invalid")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("media_type", response.data)
        mock_class.assert_not_called()

    def test_genres_tmdb_connection_error(self):

        mock_class = self._mock_tmdb(None)
        mock_class.return_value._get.side_effect = TMDBConnectionError(
            "Unable to connect"
        )
        response = self.client.get(reverse("genres"))
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertIn("Unable to connect", response.data["error"])

    def test_discover_movies_tmdb_connection_error(self):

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
        first = MediaService.search_movies("interstellar", client)
        second = MediaService.search_movies("interstellar", client)
        self.assertEqual(first, second)
        self.assertEqual(len(client.calls), 1)

    def test_search_movies_different_query_misses_cache(self):
        client = FakeClient(search_response([movie_search_item()]))
        MediaService.search_movies("interstellar", client)
        MediaService.search_movies("dune", client)
        self.assertEqual(len(client.calls), 2)

    def test_search_movies_different_page_misses_cache(self):
        client = FakeClient(search_response([movie_search_item()]))
        MediaService.search_movies("interstellar", client)
        MediaService.search_movies("interstellar", client, {"page": 2})
        self.assertEqual(len(client.calls), 2)

    def test_trending_serves_second_call_from_cache(self):
        client = FakeClient({"results": [movie_search_item(media_type="movie")]})
        first = MediaService.trending(client, media_type="movie")
        second = MediaService.trending(client, media_type="movie")
        self.assertEqual(first, second)
        self.assertEqual(len(client.calls), 1)

    def test_trending_different_window_misses_cache(self):
        client = FakeClient({"results": [movie_search_item(media_type="movie")]})
        MediaService.trending(client, time_window="day")
        MediaService.trending(client, time_window="week")
        self.assertEqual(len(client.calls), 2)

    def test_discover_movies_serves_second_call_from_cache(self):
        client = FakeClient(search_response([movie_search_item()]))
        MediaService.discover_movies(client)
        MediaService.discover_movies(client)
        self.assertEqual(len(client.calls), 1)

    def test_genres_serves_second_call_from_cache(self):
        movie_genres = {"genres": [{"id": 28, "name": "Action"}]}
        tv_genres = {"genres": [{"id": 10765, "name": "Sci-Fi & Fantasy"}]}
        client = FakeClient(None, responses=[movie_genres, tv_genres])
        first = MediaService.get_genres(client)
        second = MediaService.get_genres(client)
        self.assertEqual(first, second)
        self.assertEqual(len(client.calls), 2)

    def test_detail_extras_served_from_cache_on_second_call(self):
        client = FakeClient(self.movie)
        first = MediaService.get_media_detail(550, "movie", client)
        second = MediaService.get_media_detail(550, "movie", client)
        self.assertEqual(first, second)
        self.assertTrue(first["extras_available"])
        self.assertEqual(len(client.calls), 1)

    def test_cache_failure_falls_back_to_tmdb(self):
        client = FakeClient(search_response([movie_search_item()]))
        with patch("core.cache.cache") as mock_cache:
            mock_cache.get.side_effect = Exception("redis down")
            mock_cache.set.side_effect = Exception("redis down")
            result = MediaService.search_movies("interstellar", client)
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(len(client.calls), 1)

    def test_cache_set_failure_still_returns_result(self):
        client = FakeClient(search_response([movie_search_item()]))
        with patch("core.cache.cache") as mock_cache:
            mock_cache.get.return_value = None
            mock_cache.set.side_effect = Exception("redis down")
            result = MediaService.search_movies("interstellar", client)
        self.assertEqual(len(result["results"]), 1)


class MediaInputSerializerTests(SimpleTestCase):
    def test_view_tracking_defaults_to_false(self):
        serializer = MediaDetailQuerySerializer(data={})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data, {"view": False})

    def test_only_the_literal_true_string_enables_view_tracking(self):
        for value in ("true", "false", "True", "TRUE", "1", "yes", "", " true "):
            with self.subTest(value=value):
                serializer = MediaDetailQuerySerializer(data={"view": value})
                self.assertTrue(serializer.is_valid(), serializer.errors)
                self.assertIs(serializer.validated_data["view"], value == "true")

    def test_trending_parameters_have_defaults_and_normalize_case(self):
        for data, expected in (
            ({}, {"media_type": "all", "time_window": "week"}),
            (
                {"media_type": "MOVIE", "time_window": "DAY"},
                {"media_type": "movie", "time_window": "day"},
            ),
        ):
            with self.subTest(data=data):
                serializer = TrendingQuerySerializer(data=data)
                self.assertTrue(serializer.is_valid(), serializer.errors)
                self.assertEqual(serializer.validated_data, expected)

    def test_invalid_trending_parameters_are_rejected(self):
        for data in (
            {"media_type": "person"},
            {"time_window": "month"},
            {"media_type": " movie "},
        ):
            with self.subTest(data=data):
                serializer = TrendingQuerySerializer(data=data)
                self.assertFalse(serializer.is_valid())
                self.assertIn(next(iter(data)), serializer.errors)

    def test_search_text_is_validated_without_changing_it(self):
        for value in ("", " ", "\t\n"):
            with self.subTest(value=value):
                serializer = MediaSearchPathSerializer(data={"query": value})
                self.assertFalse(serializer.is_valid())
                self.assertIn("query", serializer.errors)
        serializer = MediaSearchPathSerializer(data={"query": " Interstellar "})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["query"], " Interstellar ")

    def test_search_response_serializer_matches_the_existing_payload(self):
        payload = {"next": 2, "previous": None, "count": 4, "results": []}
        self.assertEqual(MediaSearchResponseSerializer(payload).data, payload)


class MediaRefactorAPITests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_movie_and_tv_tracking_remains_opt_in_on_cache_hits(self):
        for route, tmdb_id, payload, event_type in (
            ("get-movie", 550, movie_payload(), EventType.MOVIE_VIEW),
            ("get-tvshow", 1396, tv_payload(), EventType.TV_VIEW),
        ):
            with self.subTest(route=route):
                upstream = FakeClient(payload)
                expected_events = 0
                first_payload = None
                with patch.object(views, "TMDBClient", return_value=upstream):
                    for value in (
                        None,
                        "false",
                        "True",
                        "TRUE",
                        "1",
                        "yes",
                        "",
                        "true",
                        "invalid",
                        "true",
                    ):
                        response = self.client.get(
                            reverse(route, args=[tmdb_id]),
                            {} if value is None else {"view": value},
                        )
                        self.assertEqual(response.status_code, 200)
                        if first_payload is None:
                            first_payload = response.data
                        self.assertEqual(response.data, first_payload)
                        expected_events += value == "true"
                        self.assertEqual(
                            Activity.objects.filter(event_type=event_type).count(),
                            expected_events,
                        )
                self.assertEqual(len(upstream.calls), 1)
                self.assertNotIn("view", upstream.calls[0][1])
                event = Activity.objects.filter(event_type=event_type).first()
                self.assertIsNone(event.user)
                self.assertEqual(event.properties["tmdb_id"], tmdb_id)
                self.assertNotIn("extras_available", event.properties)
        self.assertFalse(Interaction.objects.exists())

    def test_authenticated_view_activity_creates_only_the_opted_in_ai_interactions(
        self,
    ):
        user = User.objects.create_user(username="media-reader")
        self.client.force_authenticate(user)
        for route, tmdb_id, payload in (
            ("get-movie", 550, movie_payload()),
            ("get-tvshow", 1396, tv_payload()),
        ):
            with self.subTest(route=route):
                with patch.object(
                    views, "TMDBClient", return_value=FakeClient(payload)
                ):
                    for query in ({}, {"view": "false"}, {"view": "true"}):
                        response = self.client.get(
                            reverse(route, args=[tmdb_id]), query
                        )
                        self.assertEqual(response.status_code, 200)
        self.assertEqual(Activity.objects.filter(user=user).count(), 2)
        self.assertCountEqual(
            Interaction.objects.filter(user_id=str(user.pk)).values_list(
                "tmdb_id", "content_type", "action", "delivered"
            ),
            [(550, "movie", "view", False), (1396, "tv", "view", False)],
        )

    def test_failed_detail_requests_do_not_record_views(self):
        for error in (
            MediaNotFoundError("movie", 550),
            MediaValidationError("Invalid media data"),
            TMDBConnectionError(),
            MediaServiceError("TMDB unavailable"),
        ):
            with self.subTest(error=type(error).__name__):
                with patch.object(MediaService, "get_media_detail", side_effect=error):
                    response = self.client.get(
                        reverse("get-movie", args=[550]), {"view": "true"}
                    )
                self.assertEqual(response.status_code, error.status_code)
                self.assertEqual(response.data, {"error": error.message})
        self.assertFalse(Activity.objects.exists())
        self.assertFalse(Interaction.objects.exists())

    def test_unexpected_persistence_failures_use_the_central_safe_handler(self):
        with (
            patch.object(views, "TMDBClient", return_value=FakeClient(movie_payload())),
            patch.object(
                Media.objects,
                "get_or_create",
                side_effect=RuntimeError("internal-persistence-detail"),
            ) as persist,
            patch("core.exceptions.logger") as logger,
        ):
            response = self.client.get(
                reverse("get-movie", args=[550]), {"view": "true"}
            )
        persist.assert_called_once()
        self.assertEqual(response.status_code, 500)
        self.assertIn("detail", response.data)
        self.assertNotIn("internal-persistence-detail", response.content.decode())
        logger.exception.assert_called_once()
        self.assertFalse(Activity.objects.exists())

    def test_whitespace_search_is_rejected_before_upstream_or_activity_calls(self):
        with patch.object(views, "TMDBClient") as client:
            for route in ("search-movie", "search-tv", "search"):
                with self.subTest(route=route):
                    response = self.client.get(reverse(route, args=["   "]))
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("query", response.data)
        client.assert_not_called()
        self.assertFalse(Activity.objects.exists())

    def test_search_preserves_forwarded_parameters_pagination_and_activity(self):
        params = {
            "page": "2",
            "language": "fr-FR",
            "include_adult": "false",
            "custom_filter": "42",
            "view": "true",
        }
        for route, endpoint, result, media_type in (
            ("search-movie", "search/movie", movie_search_item(), "movie"),
            ("search-tv", "search/tv", tv_search_item(), "tv"),
            ("search", "search/multi", movie_search_item(), None),
        ):
            with self.subTest(route=route):
                payload = {"page": 2, "total_pages": 4, "results": [result]}
                upstream = FakeClient(payload)
                with patch.object(views, "TMDBClient", return_value=upstream):
                    response = self.client.get(
                        reverse(route, args=[" Interstellar "]), params
                    )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["next"], 3)
                self.assertEqual(response.data["previous"], 1)
                self.assertEqual(response.data["count"], 4)
                self.assertEqual(
                    upstream.calls, [(endpoint, {"query": " Interstellar ", **params})]
                )
                event = Activity.objects.filter(
                    event_type=EventType.SEARCH_QUERY
                ).latest("timestamp")
                expected_properties = {"query": " Interstellar "}
                if media_type is not None:
                    expected_properties["type"] = media_type
                if route != "search-movie":
                    expected_properties.update(params)
                self.assertEqual(event.properties, expected_properties)
                rendered = response.json()
                self.assertEqual(rendered["data"], response.data["results"])
                self.assertEqual(rendered["meta"]["pagination"]["count"], 4)
        self.assertEqual(Activity.objects.count(), 3)

    def test_discovery_forwards_custom_filters_and_separates_cache_entries(self):
        for route, endpoint, result in (
            ("discover-movie", "discover/movie", movie_search_item()),
            ("discover-tv", "discover/tv", tv_search_item()),
        ):
            with self.subTest(route=route):
                upstream = FakeClient(search_response([result]))
                params = {
                    "with_genres": "18",
                    "sort_by": "popularity.desc",
                    "page": "2",
                }
                with patch.object(views, "TMDBClient", return_value=upstream):
                    for query in (params, params, {**params, "with_genres": "28"}):
                        response = self.client.get(reverse(route), query)
                        self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    upstream.calls,
                    [(endpoint, params), (endpoint, {**params, "with_genres": "28"})],
                )
        self.assertFalse(Activity.objects.exists())

    def test_trending_case_normalization_preserves_cache_hits(self):
        upstream = FakeClient({"results": [movie_search_item()]})
        with patch.object(views, "TMDBClient", return_value=upstream):
            first = self.client.get(
                reverse("trending"), {"media_type": "MOVIE", "time_window": "DAY"}
            )
            second = self.client.get(
                reverse("trending"), {"media_type": "movie", "time_window": "day"}
            )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data, second.data)
        self.assertEqual(upstream.calls, [("trending/movie/day", None)])

    def test_trending_rejects_invalid_time_window_without_upstream_calls(self):
        with patch.object(views, "TMDBClient") as client:
            response = self.client.get(reverse("trending"), {"time_window": "month"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("time_window", response.data)
        client.assert_not_called()


class MediaServiceRegressionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_local_detail_fallback_preserves_the_payload(self):
        for media_type, tmdb_id, payload, loader in (
            ("movie", 550, movie_payload(), MediaService.get_or_create_movie),
            ("tv", 1396, tv_payload(), MediaService.get_or_create_tv),
        ):
            media = loader(tmdb_id, FakeClient(payload))
            for error in (Timeout("offline"), TMDBAPIError("gone", status_code=404)):
                with self.subTest(media_type=media_type, error=type(error).__name__):
                    upstream = Mock()
                    upstream.language = "en-US"
                    upstream._get.side_effect = error
                    self.assertEqual(
                        MediaService.get_media_detail(tmdb_id, media_type, upstream),
                        {**MediaSerializer(media).data, "extras_available": False},
                    )

    def test_fallback_without_local_media_is_not_found(self):
        upstream = Mock()
        upstream.language = "en-US"
        upstream._get.side_effect = Timeout("offline")
        with self.assertRaises(MediaNotFoundError):
            MediaService.get_media_detail(550, "movie", upstream)

    def test_movie_and_tv_with_same_tmdb_id_have_separate_detail_caches(self):
        movie_client = FakeClient(movie_payload(id=550))
        tv_client = FakeClient(tv_payload(id=550))
        for _ in range(2):
            movie = MediaService.get_media_detail(550, "movie", movie_client)
            show = MediaService.get_media_detail(550, "tv", tv_client)
            self.assertEqual(movie["title"], "Fight Club")
            self.assertEqual(show["title"], "Breaking Bad")
        self.assertEqual(len(movie_client.calls), 1)
        self.assertEqual(len(tv_client.calls), 1)
        self.assertEqual(Media.objects.count(), 2)

    def test_search_cache_is_separated_by_client_language(self):
        english = FakeClient(search_response([movie_search_item()]))
        french = FakeClient(search_response([movie_search_item()]))
        english.language, french.language = "en-US", "fr-FR"
        MediaService.search_movies("Interstellar", english)
        MediaService.search_movies("Interstellar", french)
        self.assertEqual(len(english.calls), 1)
        self.assertEqual(len(french.calls), 1)


class MediaSchemaTests(SimpleTestCase):
    def test_all_media_routes_have_named_schemas_and_the_actual_page_fields(self):
        from drf_spectacular.generators import SchemaGenerator

        diagnostics = StringIO()
        with redirect_stderr(diagnostics):
            schema = SchemaGenerator(
                patterns=[path("api/v1/media/", include("apps.media.urls"))]
            ).get_schema(request=None, public=True)
        self.assertEqual(diagnostics.getvalue(), "")
        self.assertEqual(len(schema["paths"]), 9)
        for route, methods in schema["paths"].items():
            with self.subTest(route=route):
                self.assertEqual(methods["get"]["tags"], ["Media"])
                self.assertTrue(methods["get"]["summary"])
        for route in ("/api/v1/media/movies/{tmdb_id}/", "/api/v1/media/tv/{tmdb_id}/"):
            params = schema["paths"][route]["get"]["parameters"]
            tracking = next(item for item in params if item["name"] == "view")
            self.assertEqual(tracking["in"], "query")
            self.assertFalse(tracking.get("required", False))
            self.assertFalse(tracking["schema"]["default"])
        fields = schema["components"]["schemas"]["MediaSearchResponse"]["properties"]
        self.assertEqual(set(fields), {"next", "previous", "count", "results"})
