from __future__ import annotations

import tempfile
import unittest
from io import BytesIO
from unittest.mock import MagicMock, patch

import httpx
from PIL import Image

from app.services.poster import (
    download_or_load_poster,
    fetch_poster_image_sync,
    poster_cache_path,
)


def _make_dummy_image_bytes() -> bytes:
    img = Image.new("RGB", (10, 10), color="blue")
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


class PosterServiceTests(unittest.TestCase):
    def test_poster_cache_path(self) -> None:
        path = poster_cache_path("/tmp/posters", "movie", 42)
        self.assertEqual(path, "/tmp/posters/movie_42.jpg")

    def test_download_or_load_poster_no_poster_path(self) -> None:
        item = {"tmdb_id": 1, "content_type": "movie", "poster_path": None}
        res_item, img, err = download_or_load_poster(item, "/tmp")
        self.assertIsNone(img)
        self.assertEqual(err, "No poster path")

    def test_download_or_load_poster_cache_hit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            item = {"tmdb_id": 100, "content_type": "movie", "poster_path": "/test.jpg"}
            cache_file = poster_cache_path(tmpdir, "movie", 100)
            with open(cache_file, "wb") as f:
                f.write(_make_dummy_image_bytes())

            res_item, img, err = download_or_load_poster(item, tmpdir)
            self.assertIsNotNone(img)
            self.assertIsNone(err)

    def test_download_or_load_poster_download_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            item = {"tmdb_id": 200, "content_type": "tv", "poster_path": "/tv_poster.jpg"}
            mock_client = MagicMock(spec=httpx.Client)
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.content = _make_dummy_image_bytes()
            mock_client.get.return_value = mock_resp

            res_item, img, err = download_or_load_poster(
                item, tmpdir, client=mock_client
            )
            self.assertIsNotNone(img)
            self.assertIsNone(err)
            mock_client.get.assert_called_once()

    def test_download_or_load_poster_404(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            item = {"tmdb_id": 300, "content_type": "movie", "poster_path": "/missing.jpg"}
            mock_client = MagicMock(spec=httpx.Client)
            mock_resp = MagicMock()
            mock_resp.status_code = 404
            mock_client.get.return_value = mock_resp

            res_item, img, err = download_or_load_poster(
                item, tmpdir, client=mock_client
            )
            self.assertIsNone(img)
            self.assertIn("404", err or "")

    def test_fetch_poster_image_sync_success_and_timeout(self) -> None:
        mock_client = MagicMock(spec=httpx.Client)
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = _make_dummy_image_bytes()
        mock_client.get.return_value = mock_resp

        img = fetch_poster_image_sync("/test.jpg", client=mock_client, timeout_s=0.5)
        self.assertIsNotNone(img)

        # Timeout / network error failure
        mock_client.get.side_effect = httpx.ConnectTimeout("Timed out")
        img_fail = fetch_poster_image_sync("/timeout.jpg", client=mock_client, timeout_s=0.1)
        self.assertIsNone(img_fail)

        # None poster_path
        self.assertIsNone(fetch_poster_image_sync(None))  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
