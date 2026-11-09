"""Recommendation API routes."""

import logging
import time
from collections import Counter
from collections.abc import Generator
from functools import lru_cache
from typing import Literal

import psycopg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.core.auth import get_current_user_id
from app.core.config import get_settings
from app.core.db import DatabaseConfigError, get_postgres_connection
from app.core.tmdb import get_tmdb_client
from app.pipelines.ingest_catalog import CatalogIngestionPipeline
from app.repositories.catalog import CatalogRepository
from app.repositories.interaction import InteractionRepository
from app.services.embedder import CatalogEmbedder
from app.services.jit_catalog import JitCatalogService
from app.services.recommender import HybridRecommenderService

logger = logging.getLogger("cinebox.api.recommendations")

router = APIRouter(prefix="/ai/recommend", tags=["recommendations"])


def match_type_counts(results: list[dict]) -> dict[str, int]:
    """Breakdown of how each recommendation was produced (similarity/cast/cover vs popularity)."""
    return dict(Counter(item.get("match_type", "unknown") for item in results))


# -----------------------------------------------------------------------
# Dependencies
# -----------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_embedder() -> CatalogEmbedder:
    """Return the process-wide catalog embedder."""
    return CatalogEmbedder()


def get_repository() -> Generator[CatalogRepository, None, None]:
    """Yield a catalog repository bound to the request connection."""
    connection: psycopg.Connection | None = None
    settings = get_settings()
    try:
        connection = get_postgres_connection(settings)
        yield CatalogRepository(connection)
    except DatabaseConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection failed",
        ) from e
    finally:
        if connection is not None:
            connection.close()


def get_jit_service(
    repository: CatalogRepository = Depends(get_repository),
    embedder: CatalogEmbedder = Depends(get_embedder),
) -> JitCatalogService:
    """Build a JIT catalog service for the current request."""
    settings = get_settings()
    pipeline = CatalogIngestionPipeline(get_tmdb_client())
    return JitCatalogService(
        repository=repository,
        pipeline=pipeline,
        embedder=embedder,
        settings=settings,
    )


def get_recommender_service() -> Generator[HybridRecommenderService, None, None]:
    """Yield a hybrid recommender with request-scoped repositories."""
    connection: psycopg.Connection | None = None
    settings = get_settings()
    try:
        connection = get_postgres_connection(settings)
        catalog_repo = CatalogRepository(connection)
        interaction_repo = InteractionRepository(connection)
        yield HybridRecommenderService(catalog_repo, interaction_repo)
    except DatabaseConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection failed",
        ) from e
    finally:
        if connection is not None:
            connection.close()


class RecommendationRequest(BaseModel):
    tmdb_id: int = Field(..., gt=0)
    content_type: Literal["movie", "tv"] = "movie"
    title: str | None = None
    overview: str | None = None
    genre_ids: list[int] | None = None
    poster_path: str | None = None
    release_date: str | None = None


class ItemIdentifier(BaseModel):
    tmdb_id: int = Field(..., gt=0)
    content_type: Literal["movie", "tv"] = "movie"
    poster_path: str | None = None


class ByCoversRequest(BaseModel):
    items: list[ItemIdentifier] = Field(
        ...,
        min_length=1,
        max_length=3,
        description="List of 1 to 3 distinct seed items for visual aesthetic matching",
    )


class RecommendationItem(BaseModel):
    tmdb_id: int
    content_type: str = "movie"
    title: str
    poster_path: str | None = None
    score: float
    reason: str | None = None
    match_type: Literal["similarity", "popularity", "cast", "cover"] = "similarity"


class RecommendationResponse(BaseModel):
    results: list[RecommendationItem]
    source: str


# -----------------------------------------------------------------------
# Endpoints
# -----------------------------------------------------------------------

@router.get("/for-you", response_model=RecommendationResponse)
def recommend_for_you(
    user_id: str = Depends(get_current_user_id),
    limit: int = Query(default=10, ge=1, le=50, description="Max items to return"),
    offset: int = Query(default=0, ge=0, description="Pagination offset"),
    service: HybridRecommenderService = Depends(get_recommender_service),
) -> RecommendationResponse:
    """Return hybrid recommendations for the verified user."""
    results_data = service.recommend_for_you(user_id=user_id, limit=limit, offset=offset)
    return RecommendationResponse(
        results=results_data["results"],
        source=results_data["source"],
    )


@router.post("/by-description", response_model=RecommendationResponse)
def recommend_by_description(
    req: RecommendationRequest,
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    repository: CatalogRepository = Depends(get_repository),
    embedder: CatalogEmbedder = Depends(get_embedder),
    jit_service: JitCatalogService = Depends(get_jit_service),
) -> RecommendationResponse:
    """Return titles with similar plot and theme embeddings."""
    # Resolve films the catalog has never seen, so a known title still gets
    # plot-similar results on the first request instead of a popular backfill.
    if not repository.item_exists(req.tmdb_id, req.content_type):
        jit_service.ensure_item(req.tmdb_id, req.content_type)

    try:
        results = repository.recommend_by_description(
            req.tmdb_id,
            req.content_type,
            limit=limit,
            offset=offset,
            fallback_title=req.title,
            fallback_overview=req.overview,
            fallback_genre_ids=req.genre_ids,
            fallback_poster_path=req.poster_path,
            fallback_release_date=req.release_date,
            embedder=embedder,
        )
    except TypeError as e:
        if "unexpected keyword argument" in str(e):
            results = repository.recommend_by_description(
                req.tmdb_id,
                req.content_type,
                limit=limit,
                offset=offset,
            )
        else:
            raise
    logger.info(
        "Recommendation served",
        extra={
            "recommend.method": "description",
            "recommend.seed": f"{req.content_type}:{req.tmdb_id}",
            "recommend.limit": limit,
            "recommend.offset": offset,
            "recommend.results": len(results),
            "recommend.match_types": match_type_counts(results),
            "recommend.client_metadata_supplied": bool(req.overview),
        },
    )
    return RecommendationResponse(results=results, source="content-based")


@router.post("/by-cast", response_model=RecommendationResponse)
def recommend_by_cast(
    req: RecommendationRequest,
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    repository: CatalogRepository = Depends(get_repository),
    jit_service: JitCatalogService = Depends(get_jit_service),
) -> RecommendationResponse:
    """Return titles sharing cast or crew with the seed."""
    jit_service.ensure_item(req.tmdb_id, req.content_type, require_people=True)

    try:
        results = repository.recommend_by_cast(
            req.tmdb_id,
            req.content_type,
            limit=limit,
            offset=offset,
            fallback_genre_ids=req.genre_ids,
        )
    except TypeError as e:
        if "unexpected keyword argument" in str(e):
            results = repository.recommend_by_cast(
                req.tmdb_id,
                req.content_type,
                limit=limit,
                offset=offset,
            )
        else:
            raise
    logger.info(
        "Recommendation served",
        extra={
            "recommend.method": "cast",
            "recommend.seed": f"{req.content_type}:{req.tmdb_id}",
            "recommend.limit": limit,
            "recommend.offset": offset,
            "recommend.results": len(results),
            "recommend.match_types": match_type_counts(results),
        },
    )
    return RecommendationResponse(results=results, source="content-based")


@router.post("/by-covers", response_model=RecommendationResponse)
def recommend_by_covers(
    req: ByCoversRequest,
    background_tasks: BackgroundTasks,
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    repository: CatalogRepository = Depends(get_repository),
    jit_service: JitCatalogService = Depends(get_jit_service),
) -> RecommendationResponse:
    """Return titles with visually similar poster embeddings."""
    if not (1 <= len(req.items) <= 3):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Between 1 and 3 items must be provided",
        )
    seed_tuples = [(item.tmdb_id, item.content_type) for item in req.items]
    if len(set(seed_tuples)) != len(req.items):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Seed items must be distinct",
        )

    # Time-budgeted visual JIT:
    # If vision model is cold, immediately offloads to BackgroundTasks without blocking.
    # If vision model is warm, synchronously embeds within configured budget.
    start_time = time.monotonic()
    budget_s = getattr(jit_service._settings, "jit_covers_budget_s", 1.5)
    model_ready_at_start = jit_service.vision_model_ready
    seeds_without_embedding = 0
    cold_model_bypass = False

    for item in req.items:
        if not repository.has_poster_embedding(item.tmdb_id, item.content_type):
            seeds_without_embedding += 1
            if not model_ready_at_start:
                # Cold CLIP is never loaded in the request path; the seed is embedded by a
                # background task, so this response necessarily falls back to popularity.
                cold_model_bypass = True
            poster_path = getattr(item, "poster_path", None)
            if not poster_path:
                ingested = jit_service.ensure_item(item.tmdb_id, item.content_type)
                if ingested:
                    poster_path = ingested.poster_path
                else:
                    row = repository._connection.execute(
                        "SELECT poster_path FROM catalog_items WHERE tmdb_id = %s AND content_type = %s",
                        (item.tmdb_id, item.content_type),
                    ).fetchone()
                    if row:
                        poster_path = row.get("poster_path")

            elapsed = time.monotonic() - start_time
            remaining_budget = max(0.0, budget_s - elapsed)

            jit_service.ensure_poster_embedding(
                tmdb_id=item.tmdb_id,
                content_type=item.content_type,
                poster_path=poster_path,
                background_tasks=background_tasks,
                time_budget_s=remaining_budget,
            )

    results = repository.recommend_by_covers(seed_tuples, limit=limit, offset=offset)
    logger.info(
        "Recommendation served",
        extra={
            "recommend.method": "covers",
            "recommend.seeds": len(req.items),
            "recommend.seed": ",".join(f"{content_type}:{tmdb_id}" for tmdb_id, content_type in seed_tuples),
            "recommend.limit": limit,
            "recommend.offset": offset,
            "recommend.results": len(results),
            "recommend.match_types": match_type_counts(results),
            "recommend.seeds_without_poster_embedding": seeds_without_embedding,
            "recommend.cold_model_bypass": cold_model_bypass,
            "recommend.background_scheduled": cold_model_bypass,
        },
    )
    return RecommendationResponse(results=results, source="content-based")
