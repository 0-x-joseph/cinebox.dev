from __future__ import annotations

import unittest

from app.core.config import Settings
from app.core.tmdb import TMDBClient, TMDBClientError


class TMDBClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_json_requires_api_key(self) -> None:
        client = TMDBClient(
            Settings(
                tmdb_api_key=None,
                database_url=None,
            )
        )

        with self.assertRaises(TMDBClientError):
            await client.get_json("/movie/popular")

    def test_build_params_includes_api_key_and_drops_none(self) -> None:
        client = TMDBClient(
            Settings(
                tmdb_api_key="secret",
                database_url=None,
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


if __name__ == "__main__":
    unittest.main()
