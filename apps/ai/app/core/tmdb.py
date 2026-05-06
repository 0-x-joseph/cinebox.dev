from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx

from app.core.config import Settings


class TMDBClientError(Exception):
    """Raised when the TMDB client cannot complete a request."""


class TMDBClient:
    def __init__(self, settings: Settings, timeout_seconds: float = 10.0) -> None:
        self._settings = settings
        self._timeout = timeout_seconds

    async def get_json(
        self,
        path: str,
        *,
        params: Mapping[str, str | int | float | None] | None = None,
    ) -> dict[str, Any]:
        if not self._settings.tmdb_api_key:
            raise TMDBClientError("TMDB_API_KEY is not configured")

        request_params = self._build_params(params)

        async with httpx.AsyncClient(
            base_url=self._settings.tmdb_base_url,
            timeout=self._timeout,
        ) as client:
            try:
                response = await client.get(path, params=request_params)
                response.raise_for_status()
            except httpx.HTTPError as exc:
                raise TMDBClientError(f"TMDB request failed: {exc}") from exc

        payload = response.json()
        if not isinstance(payload, dict):
            raise TMDBClientError("TMDB response payload is not a JSON object")

        return payload

    def _build_params(
        self,
        params: Mapping[str, str | int | float | None] | None,
    ) -> dict[str, str | int | float]:
        request_params: dict[str, str | int | float] = {
            "api_key": self._settings.tmdb_api_key,
        }

        if not params:
            return request_params

        for key, value in params.items():
            if value is not None:
                request_params[key] = value

        return request_params
