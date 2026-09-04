from fastapi import APIRouter, Depends, HTTPException, Query, status
from collections.abc import Generator
import psycopg
from pydantic import BaseModel, Field
from typing import Any, Literal

from app.core.auth import get_current_user_id
from app.core.config import get_settings
from app.core.db import get_postgres_connection, DatabaseConfigError
from app.repositories.catalog import CatalogRepository
from app.repositories.interaction import InteractionRepository
from app.services.recommender import HybridRecommenderService

router = APIRouter(prefix="/ai/recommend", tags=["recommendations"])


def get_repository() -> Generator[CatalogRepository, None, None]:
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


def get_recommender_service() -> Generator[HybridRecommenderService, None, None]:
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


class ItemIdentifier(BaseModel):
    tmdb_id: int = Field(..., gt=0)
    content_type: Literal["movie", "tv"] = "movie"


class ByCoversRequest(BaseModel):
    items: list[ItemIdentifier]


class RecommendationItem(BaseModel):
    tmdb_id: int
    content_type: str = "movie"
    title: str
    score: float
    reason: str | None = None


class RecommendationResponse(BaseModel):
    results: list[RecommendationItem]
    source: str


@router.get("/for-you", response_model=RecommendationResponse)
def recommend_for_you(
    user_id: str = Depends(get_current_user_id),
    limit: int = Query(default=10, ge=1, le=50, description="Max items to return"),
    offset: int = Query(default=0, ge=0, description="Pagination offset"),
    service: HybridRecommenderService = Depends(get_recommender_service),
) -> RecommendationResponse:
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
) -> RecommendationResponse:
    results = repository.recommend_by_description(
        req.tmdb_id, req.content_type, limit=limit, offset=offset
    )
    return RecommendationResponse(results=results, source="content-based")


@router.post("/by-cast", response_model=RecommendationResponse)
def recommend_by_cast(
    req: RecommendationRequest,
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    repository: CatalogRepository = Depends(get_repository),
) -> RecommendationResponse:
    results = repository.recommend_by_cast(
        req.tmdb_id, req.content_type, limit=limit, offset=offset
    )
    return RecommendationResponse(results=results, source="content-based")


@router.post("/by-covers", response_model=RecommendationResponse)
def recommend_by_covers(
    req: ByCoversRequest,
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    repository: CatalogRepository = Depends(get_repository),
) -> RecommendationResponse:
    if len(req.items) != 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Exactly 3 items must be provided",
        )
    seed_tuples = [(item.tmdb_id, item.content_type) for item in req.items]
    if len(set(seed_tuples)) != 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The 3 items must be distinct",
        )
    results = repository.recommend_by_covers(seed_tuples, limit=limit, offset=offset)
    return RecommendationResponse(results=results, source="content-based")
