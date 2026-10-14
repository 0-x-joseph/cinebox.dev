from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

import httpx

from app.core.config import Settings
from app.core.tmdb import (
    TMDBClient,
    TMDBClientError,
    TMDBNotFoundError,
    TMDBRateLimitError,
)


class TMDBClientSyncTests(unittest.TestCase):
    def test_get_json_sync_requires_api_key(self) -> None:
        client = TMDBClient(Settings(tmdb_api_key=None))
        with self.assertRaises(TMDBClientError):
            client.get_json_sync("/movie/popular")

    @patch.object(httpx.Client, "get")
    def test_get_json_sync_success(self, mock_get: MagicMock) -> None:
        req = httpx.Request("GET", "https://api.themoviedb.org/3/movie/123")
        mock_get.return_value = httpx.Response(200, json={"id": 123, "title": "Test Movie"}, request=req)

        client = TMDBClient(Settings(tmdb_api_key="secret"))
        result = client.get_json_sync("/movie/123")
        self.assertEqual(result["title"], "Test Movie")
        client.close_sync()

    @patch.object(httpx.Client, "get")
    def test_get_json_sync_raises_not_found_on_404(self, mock_get: MagicMock) -> None:
        req = httpx.Request("GET", "https://api.themoviedb.org/3/movie/999999")
        mock_get.return_value = httpx.Response(404, request=req)

        client = TMDBClient(Settings(tmdb_api_key="secret"))
        with self.assertRaises(TMDBNotFoundError):
            client.get_json_sync("/movie/999999")
        client.close_sync()

    @patch.object(httpx.Client, "get")
    def test_get_json_sync_fast_fails_on_429_with_max_retries_1(self, mock_get: MagicMock) -> None:
        req = httpx.Request("GET", "https://api.themoviedb.org/3/movie/123")
        mock_get.return_value = httpx.Response(429, headers={"Retry-After": "10"}, request=req)

        client = TMDBClient(Settings(tmdb_api_key="secret"), max_retries=1)
        with self.assertRaises(TMDBRateLimitError) as ctx:
            client.get_json_sync("/movie/123")
        self.assertEqual(ctx.exception.retry_after, 10.0)
        self.assertEqual(mock_get.call_count, 1)
        client.close_sync()

    @patch.object(httpx.Client, "get")
    def test_get_json_sync_raises_client_error_on_network_failure(self, mock_get: MagicMock) -> None:
        mock_get.side_effect = httpx.ConnectTimeout("Connection timed out")

        client = TMDBClient(Settings(tmdb_api_key="secret"), max_retries=1, retry_backoff_seconds=0.01)
        with self.assertRaises(TMDBClientError):
            client.get_json_sync("/movie/123")
        client.close_sync()

    @patch.object(httpx.Client, "get")
    def test_get_json_sync_raises_client_error_if_not_dict(self, mock_get: MagicMock) -> None:
        req = httpx.Request("GET", "https://api.themoviedb.org/3/movie/123")
        mock_get.return_value = httpx.Response(200, json=["invalid", "list"], request=req)

        client = TMDBClient(Settings(tmdb_api_key="secret"))
        with self.assertRaises(TMDBClientError):
            client.get_json_sync("/movie/123")
        client.close_sync()
