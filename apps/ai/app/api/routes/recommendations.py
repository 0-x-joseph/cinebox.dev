from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from typing import Any

from app.core.config import get_settings, Settings
from app.core.db import get_postgres_connection, DatabaseConfigError
from app.repositories.catalog import CatalogRepository

router = APIRouter(prefix="/ai/recommend", tags=["recommendations"])

def get_repository() -> CatalogRepository:
    settings = get_settings()
    try:
        connection = get_postgres_connection(settings)
        return CatalogRepository(connection)
    except DatabaseConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection failed",
        ) from e


class RecommendationRequest(BaseModel):
    tmdb_id: int
    content_type: str = "movie"

class ItemIdentifier(BaseModel):
    tmdb_id: int
    content_type: str = "movie"

class ByCoversRequest(BaseModel):
    items: list[ItemIdentifier]



class RecommendationResponse(BaseModel):
    results: list[dict[str, Any]]
    source: str


@router.post("/by-description", response_model=RecommendationResponse)
def recommend_by_description(
    req: RecommendationRequest,
    repository: CatalogRepository = Depends(get_repository),
) -> RecommendationResponse:
    results = repository.recommend_by_description(req.tmdb_id, req.content_type, limit=5)
    return RecommendationResponse(results=results, source="content-based")


@router.post("/by-cast", response_model=RecommendationResponse)
def recommend_by_cast(
    req: RecommendationRequest,
    repository: CatalogRepository = Depends(get_repository),
) -> RecommendationResponse:
    results = repository.recommend_by_cast(req.tmdb_id, req.content_type, limit=5)
    return RecommendationResponse(results=results, source="content-based")


@router.post("/by-covers", response_model=RecommendationResponse)
def recommend_by_covers(
    req: ByCoversRequest,
    limit: int = Query(10, le=50),
    offset: int = Query(0, ge=0),
    repository: CatalogRepository = Depends(get_repository),
) -> RecommendationResponse:
    if len(req.items) != 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Exactly 3 items must be provided",
        )
    # Convert list of Pydantic models to list of tuples for repository
    seed_tuples = [(item.tmdb_id, item.content_type) for item in req.items]
    results = repository.recommend_by_covers(seed_tuples, limit=limit, offset=offset)
    return RecommendationResponse(results=results, source="content-based")
