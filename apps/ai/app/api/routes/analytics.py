"""Analytics API routes."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.core.auth import get_current_user_id
from app.core.config import Settings, get_settings
from app.core.db import DatabaseConfigError, get_postgres_connection
from app.repositories.catalog import CatalogRepository
from app.repositories.interaction import InteractionRepository
from app.services.analytics import AnalyticsService

router = APIRouter(prefix="/ai/analytics", tags=["analytics"])


def get_analytics_service(
    settings: Settings = Depends(get_settings),
) -> Generator[AnalyticsService, None, None]:
    """Yield an analytics service bound to a request-scoped database connection."""
    connection: psycopg.Connection | None = None
    try:
        connection = get_postgres_connection(settings)
        catalog_repo = CatalogRepository(connection)
        interaction_repo = InteractionRepository(connection)
        yield AnalyticsService(catalog_repo, interaction_repo, settings)
    except DatabaseConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection failed",
        ) from e
    finally:
        if connection is not None:
            connection.close()


@router.get("/catalog")
def get_catalog_analytics(
    content_type: Literal["movie", "tv"] | None = Query(default=None, description="Filter by content type"),
    start_year: int | None = Query(default=None, ge=1900, le=2100, description="Start release year"),
    end_year: int | None = Query(default=None, ge=1900, le=2100, description="End release year"),
    min_votes: int = Query(default=0, ge=0, description="Minimum vote count"),
    service: AnalyticsService = Depends(get_analytics_service),
) -> dict[str, Any]:
    """
    Batch analytics on ingested catalog data (genres, release trends, popularity leaders).
    """
    return service.get_catalog_analytics(
        content_type=content_type,
        start_year=start_year,
        end_year=end_year,
        min_votes=min_votes,
    )


@router.get("/catalog/export")
def export_catalog_analytics(
    format: Literal["json", "csv"] = Query(default="json", description="Export format"),
    content_type: Literal["movie", "tv"] | None = Query(default=None),
    start_year: int | None = Query(default=None, ge=1900, le=2100),
    end_year: int | None = Query(default=None, ge=1900, le=2100),
    min_votes: int = Query(default=0, ge=0),
    service: AnalyticsService = Depends(get_analytics_service),
) -> Response:
    """
    Export catalog analytics dataset as JSON or CSV file.
    """
    content, media_type = service.export_catalog_analytics(
        format=format,
        content_type=content_type,
        start_year=start_year,
        end_year=end_year,
        min_votes=min_votes,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="catalog_analytics.{format}"'},
    )


@router.get("/operations")
def get_operational_analytics(
    service: AnalyticsService = Depends(get_analytics_service),
) -> dict[str, Any]:
    """
    Real-time usage telemetry, latency metrics, interaction breakdowns, and rate-limit bypass state.
    """
    return service.get_operational_analytics()


@router.get("/overview")
def get_analytics_overview(
    service: AnalyticsService = Depends(get_analytics_service),
) -> dict[str, Any]:
    """
    High-level dashboard overview combining catalog statistics and live operational metrics.
    """
    return service.get_overview()


@router.get("/users/me")
def get_my_profile_analytics(
    user_id: str = Depends(get_current_user_id),
    service: AnalyticsService = Depends(get_analytics_service),
) -> dict[str, Any]:
    """
    Personal taste profile metrics for the authenticated user (genres, ratings, decades, persona).
    Requires internal JWT authentication via X-Internal-Auth.
    """
    return service.get_user_profile_analytics(user_id=user_id)
