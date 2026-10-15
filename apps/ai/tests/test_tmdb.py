from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.core.config import Settings
from app.core.tmdb import (
    TMDBClient,
    TMDBClientError,
    TMDBNotFoundError,
    TMDBRateLimitError,
)


class TMDBClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_json_requires_api_key(self) -> None:
        client = TMDBClient(
            Settings(
                tmdb_api_key=None,
            )
        )

        with self.assertRaises(TMDBClientError):
            await client.get_json("/movie/popular")

    def test_build_params_includes_api_key_and_drops_none(self) -> None:
        client = TMDBClient(
            Settings(
                tmdb_api_key="secret",
            )
        )

        params = client._build_params(
            {
                "page": 2,
                "language": "en-US",
                "region": None,
            }
        )

        self.assertEqual(
            params,
            {
                "api_key": "secret",
                "page": 2,
                "language": "en-US",
            },
        )

    @patch("httpx.AsyncClient.get")
    async def test_get_json_raises_not_found_on_404(self, mock_get: AsyncMock) -> None:
        req = httpx.Request("GET", "https://api.themoviedb.org/3/movie/999999")
        mock_get.return_value = httpx.Response(404, request=req)

        client = TMDBClient(Settings(tmdb_api_key="secret"))
        with self.assertRaises(TMDBNotFoundError):
            await client.get_json("/movie/999999")

    @patch("httpx.AsyncClient.get")
    async def test_get_json_handles_429_rate_limit(self, mock_get: AsyncMock) -> None:
        req = httpx.Request("GET", "https://api.themoviedb.org/3/movie/100")
        mock_get.return_value = httpx.Response(
            429,
            headers={"Retry-After": "0.01"},
            request=req,
        )

        client = TMDBClient(
            Settings(tmdb_api_key="secret"),
            max_retries=1,
            retry_backoff_seconds=0.01,
        )
        with self.assertRaises(TMDBRateLimitError) as ctx:
            await client.get_json("/movie/100")
        self.assertEqual(ctx.exception.retry_after, 0.01)
        self.assertEqual(mock_get.call_count, 2)

    @patch("httpx.AsyncClient.get")
    async def test_get_json_retries_and_fails_on_5xx(self, mock_get: AsyncMock) -> None:
        req = httpx.Request("GET", "https://api.themoviedb.org/3/movie/100")
        mock_get.return_value = httpx.Response(500, request=req)

        client = TMDBClient(
            Settings(tmdb_api_key="secret"),
            max_retries=2,
            retry_backoff_seconds=0.01,
        )
        with self.assertRaises(TMDBClientError):
            await client.get_json("/movie/100")
        # Initial attempt + 2 retries = 3 attempts
        self.assertEqual(mock_get.call_count, 3)


if __name__ == "__main__":
    unittest.main()
