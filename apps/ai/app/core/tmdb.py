"""TMDB HTTP client with retry and rate-limit handling."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from functools import lru_cache
from typing import Any

import httpx

from app.core.config import Settings

# -----------------------------------------------------------------------
# Exceptions
# -----------------------------------------------------------------------

class TMDBClientError(Exception):
    """Raised when the TMDB client cannot complete a request."""


class TMDBNotFoundError(TMDBClientError):
    """Raised when TMDB returns HTTP 404 Not Found."""


class TMDBRateLimitError(TMDBClientError):
    """Raised when TMDB returns HTTP 429 Too Many Requests."""

    def __init__(self, message: str, retry_after: float = 1.0) -> None:
        super().__init__(message)
        self.retry_after = retry_after


# -----------------------------------------------------------------------
# Client
# -----------------------------------------------------------------------

class TMDBClient:
    def __init__(
        self,
        settings: Settings,
        timeout_seconds: float = 10.0,
        max_retries: int = 5,
        retry_backoff_seconds: float = 0.5,
    ) -> None:
        self._settings = settings
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._sync_client: httpx.Client | None = None

    def close_sync(self) -> None:
        """Closes the underlying persistent synchronous httpx client if opened."""
        if self._sync_client is not None and not self._sync_client.is_closed:
            self._sync_client.close()
            self._sync_client = None

    def _get_sync_client(self) -> httpx.Client:
        """Return the persistent synchronous HTTP client, creating it on first use."""
        if self._sync_client is None or self._sync_client.is_closed:
            self._sync_client = httpx.Client(
                base_url=self._settings.tmdb_base_url,
                timeout=self._timeout,
            )
        return self._sync_client

    def get_json_sync(
        self,
        path: str,
        *,
        params: Mapping[str, str | int | float | None] | None = None,
    ) -> dict[str, Any]:
        """
        Synchronous JSON getter using a persistent httpx.Client.
        Optimized for threadpool worker execution without event-loop overhead.
        Fails fast on 429 when max_retries <= 1 to avoid stalling recommendation routes.
        """
        if not self._settings.tmdb_api_key:
            raise TMDBClientError("TMDB_API_KEY is not configured")

        request_params = self._build_params(params)
        client = self._get_sync_client()

        for attempt in range(self._max_retries + 1):
            try:
                response = client.get(path, params=request_params)
                if response.status_code == 404:
                    raise TMDBNotFoundError(f"TMDB resource not found: {path}")
                if response.status_code == 429:
                    retry_after_hdr = response.headers.get("Retry-After")
                    try:
                        retry_after = float(retry_after_hdr) if retry_after_hdr else 1.0
                    except ValueError:
                        retry_after = 1.0
                    if attempt < self._max_retries and self._max_retries > 1:
                        time.sleep(retry_after)
                        continue
                    raise TMDBRateLimitError("TMDB rate limit exceeded", retry_after=retry_after)

                response.raise_for_status()
                break
            except (TMDBNotFoundError, TMDBRateLimitError):
                raise
            except httpx.HTTPError as exc:
                if attempt >= self._max_retries:
                    raise TMDBClientError(f"TMDB request failed: {exc}") from exc
                time.sleep(self._retry_backoff_seconds * (2 ** attempt))

        payload = response.json()
        if not isinstance(payload, dict):
            raise TMDBClientError("TMDB response payload is not a JSON object")

        return payload

    async def get_json(
        self,
        path: str,
        *,
        params: Mapping[str, str | int | float | None] | None = None,
    ) -> dict[str, Any]:
        """Fetch a TMDB JSON object asynchronously with retries."""
        if not self._settings.tmdb_api_key:
            raise TMDBClientError("TMDB_API_KEY is not configured")

        request_params = self._build_params(params)

        async with httpx.AsyncClient(
            base_url=self._settings.tmdb_base_url,
            timeout=self._timeout,
        ) as client:
            for attempt in range(self._max_retries + 1):
                try:
                    response = await client.get(path, params=request_params)
                    if response.status_code == 404:
                        raise TMDBNotFoundError(f"TMDB resource not found: {path}")
                    if response.status_code == 429:
                        retry_after_hdr = response.headers.get("Retry-After")
                        try:
                            retry_after = float(retry_after_hdr) if retry_after_hdr else 1.0
                        except ValueError:
                            retry_after = 1.0
                        if attempt < self._max_retries:
                            await asyncio.sleep(retry_after)
                            continue
                        raise TMDBRateLimitError("TMDB rate limit exceeded", retry_after=retry_after)

                    response.raise_for_status()
                    break
                except (TMDBNotFoundError, TMDBRateLimitError):
                    raise
                except httpx.HTTPError as exc:
                    if attempt >= self._max_retries:
                        raise TMDBClientError(f"TMDB request failed: {exc}") from exc
                    await asyncio.sleep(self._retry_backoff_seconds * (2 ** attempt))

        payload = response.json()
        if not isinstance(payload, dict):
            raise TMDBClientError("TMDB response payload is not a JSON object")

        return payload

    def _build_params(
        self,
        params: Mapping[str, str | int | float | None] | None,
    ) -> dict[str, str | int | float]:
        """Merge the API key and non-null query parameters."""
        request_params: dict[str, str | int | float] = {
            "api_key": self._settings.tmdb_api_key,
        }

        if not params:
            return request_params

        for key, value in params.items():
            if value is not None:
                request_params[key] = value

        return request_params


# -----------------------------------------------------------------------
# Singleton
# -----------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_tmdb_client() -> TMDBClient:
    """Return a cached singleton instance of TMDBClient."""
    from app.core.config import get_settings

    return TMDBClient(get_settings())

