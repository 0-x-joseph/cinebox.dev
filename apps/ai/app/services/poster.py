"""Poster download and image caching helpers."""

from __future__ import annotations

import logging
import os
import time
from io import BytesIO
from typing import Any

import httpx
from PIL import Image

logger = logging.getLogger("cinebox.poster")


def poster_cache_path(posters_dir: str, content_type: str, tmdb_id: int) -> str:
    """Return a collision-safe cache path across TMDB movie and TV namespaces."""
    return os.path.join(posters_dir, f"{content_type}_{tmdb_id}.jpg")


def download_or_load_poster(
    item: dict[str, Any],
    posters_dir: str,
    image_size: str = "w342",
    timeout_s: float = 15.0,
    retries: int = 3,
    client: httpx.Client | None = None,
) -> tuple[dict[str, Any], Image.Image | None, str | None]:
    """
    Attempts to load a poster from local cache or downloads from TMDB CDN.
    Returns (item, Image, error_str). Never raises unhandled exceptions.
    """
    tmdb_id = item.get("tmdb_id")
    content_type = item.get("content_type", "movie")
    poster_path = item.get("poster_path")

    if not poster_path:
        return (item, None, "No poster path")

    save_path = poster_cache_path(posters_dir, content_type, tmdb_id)

    # 1. Try local cache
    if os.path.exists(save_path):
        try:
            image = Image.open(save_path).convert("RGB")
            return (item, image, None)
        except Exception as e:
            logger.warning(f"Cached image corrupted at {save_path}, re-downloading: {e}")

    # 2. Download from TMDB (with retries for transient network errors)
    url = f"https://image.tmdb.org/t/p/{image_size}{poster_path}"
    last_err = None
    http_client = client or httpx.Client()
    should_close = client is None

    try:
        for attempt in range(retries):
            try:
                response = http_client.get(url, timeout=timeout_s)
                if response.status_code == 404:
                    return (item, None, "TMDB 404 poster not found")
                response.raise_for_status()

                os.makedirs(os.path.dirname(save_path), exist_ok=True)
                with open(save_path, "wb") as f:
                    f.write(response.content)

                image = Image.open(BytesIO(response.content)).convert("RGB")
                return (item, image, None)
            except Exception as e:
                last_err = e
                if attempt < retries - 1:
                    time.sleep(0.5 if attempt == 0 else 1.0)
        return (item, None, f"Download failed: {last_err}")
    finally:
        if should_close:
            http_client.close()


def fetch_poster_image_sync(
    poster_path: str,
    image_size: str = "w342",
    timeout_s: float = 0.8,
    client: httpx.Client | None = None,
) -> Image.Image | None:
    """
    Synchronously downloads a poster from TMDB CDN without caching to disk.

    The transfer is bounded by a total deadline of ``timeout_s``: an HTTP client timeout
    applies per read, so a slow but steady transfer can otherwise exceed the budget.
    Returns None on failure or overrun without raising.
    """
    if not poster_path:
        return None

    url = f"https://image.tmdb.org/t/p/{image_size}{poster_path}"
    http_client = client or httpx.Client()
    should_close = client is None
    deadline = time.monotonic() + timeout_s

    try:
        with http_client.stream("GET", url, timeout=timeout_s) as response:
            if response.status_code != 200:
                return None
            chunks: list[bytes] = []
            for chunk in response.iter_bytes():
                chunks.append(chunk)
                if time.monotonic() > deadline:
                    logger.warning(
                        f"Poster download exceeded its {timeout_s}s budget: {url}"
                    )
                    return None
            return Image.open(BytesIO(b"".join(chunks))).convert("RGB")
    except Exception as e:
        logger.warning(f"Failed to fetch poster {url} within {timeout_s}s: {e}")
        return None
    finally:
        if should_close:
            http_client.close()
