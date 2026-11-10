"""Interaction recording routes."""

from __future__ import annotations

from collections.abc import Generator
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from app.core.auth import get_current_user_id
from app.core.config import get_settings
from app.core.db import DatabaseConfigError, get_postgres_connection
from app.repositories.interaction import InteractionRepository

router = APIRouter(prefix="/ai/interactions", tags=["interactions"])


def get_interaction_repository() -> Generator[InteractionRepository, None, None]:
    """Yield an interaction repository bound to the request connection."""
    connection: psycopg.Connection | None = None
    settings = get_settings()
    try:
        connection = get_postgres_connection(settings)
        yield InteractionRepository(connection)
    except DatabaseConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection failed",
        ) from e
    finally:
        if connection is not None:
            connection.close()


ActionType = Literal[
    "view",
    "like",
    "dislike",
    "watchlist",
    "rate",
    "search_query",
    "removed_watchlist",
    "liked_review",
    "downvote_comment",
    "edit_review",
    "delete_review",
    "comment",
]


class InteractionCreateRequest(BaseModel):
    user_id: str | None = Field(
        default=None, description="Optional user identifier in body (ignored; verified token identity takes precedence)"
    )
    tmdb_id: int = Field(..., gt=0, description="TMDB item identifier")
    content_type: Literal["movie", "tv"] = Field(
        default="movie", description="Item content type"
    )
    action: ActionType = Field(
        ..., description="Type of interaction"
    )
    rating_value: float | None = Field(
        default=None, ge=0.0, le=10.0, description="Optional score if action is rate"
    )

    @model_validator(mode="after")
    def validate_rating_value(self) -> "InteractionCreateRequest":
        """Require a rating for rate actions and reject it for other actions."""
        if self.action == "rate" and self.rating_value is None:
            raise ValueError("rating_value is required when action is 'rate'")
        if self.action != "rate" and self.rating_value is not None:
            raise ValueError("rating_value is only allowed when action is 'rate'")
        return self


class InteractionCreateResponse(BaseModel):
    status: str = "success"
    interaction_id: int


@router.post("", response_model=InteractionCreateResponse, status_code=status.HTTP_201_CREATED)
def record_interaction(
    req: InteractionCreateRequest,
    user_id: str = Depends(get_current_user_id),
    repo: InteractionRepository = Depends(get_interaction_repository),
) -> InteractionCreateResponse:
    """Record one interaction for the verified user."""
    try:
        interaction_id = repo.record_interaction(
            user_id=user_id,
            tmdb_id=req.tmdb_id,
            content_type=req.content_type,
            action=req.action,
            rating_value=req.rating_value,
        )
        return InteractionCreateResponse(status="success", interaction_id=interaction_id)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to record interaction: {str(e)}",
        ) from e
