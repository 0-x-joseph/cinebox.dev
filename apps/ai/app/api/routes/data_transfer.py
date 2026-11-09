"""User data export and import routes."""

from __future__ import annotations

from collections.abc import Generator
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel

from app.core.auth import get_current_user_id
from app.core.config import get_settings
from app.core.db import DatabaseConfigError, get_postgres_connection
from app.repositories.conversation import ConversationRepository
from app.repositories.interaction import InteractionRepository
from app.services.data_transfer import DataTransferService, DataTransferValidationError

router = APIRouter(prefix="/ai/data", tags=["data-transfer"])


def get_data_transfer_service() -> Generator[DataTransferService, None, None]:
    """Yield a data-transfer service with request-scoped repositories."""
    connection: psycopg.Connection | None = None
    settings = get_settings()
    try:
        connection = get_postgres_connection(settings)
        interaction_repo = InteractionRepository(connection)
        conversation_repo = ConversationRepository(connection)
        yield DataTransferService(interaction_repo, conversation_repo)
    except DatabaseConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection failed",
        ) from e
    finally:
        if connection is not None:
            connection.close()


class ImportResponse(BaseModel):
    status: str = "success"
    imported_interactions: int
    imported_conversations: int


@router.get("/export")
def export_user_data(
    user_id: str = Depends(get_current_user_id),
    data_type: Literal["all", "interactions", "conversations"] = Query(
        default="all", description="Type of data to export"
    ),
    format: Literal["json", "csv", "xml"] = Query(
        default="json", description="Output format"
    ),
    service: DataTransferService = Depends(get_data_transfer_service),
) -> Response:
    """Export the verified user's interactions and conversations."""
    try:
        content, mime_type = service.export_data(
            user_id=user_id, data_type=data_type, format=format
        )
        return Response(
            content=content,
            media_type=mime_type,
            headers={
                "Content-Disposition": f'attachment; filename="user_{user_id}_{data_type}.{format}"'
            },
        )
    except DataTransferValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e


@router.post("/import", response_model=ImportResponse, status_code=status.HTTP_200_OK)
async def import_user_data(
    request: Request,
    format: Literal["json", "csv", "xml"] = Query(
        default="json", description="Format of the incoming payload"
    ),
    user_id: str = Depends(get_current_user_id),
    service: DataTransferService = Depends(get_data_transfer_service),
) -> ImportResponse:
    """Validate and import user-owned records for the verified user."""
    body = await request.body()
    try:
        result = service.import_data(raw_content=body, format=format, target_user_id=user_id)
        return ImportResponse(
            status=result["status"],
            imported_interactions=result["imported_interactions"],
            imported_conversations=result["imported_conversations"],
        )
    except DataTransferValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Import failed: {str(e)}",
        ) from e
