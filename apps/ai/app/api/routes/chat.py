import logging
import json
from collections.abc import Generator
import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool

from app.core.auth import get_current_user_id
from app.core.config import get_settings, Settings
from app.repositories.catalog import CatalogRepository
from app.api.routes.recommendations import get_repository
from app.services.embedder import CatalogEmbedder
from app.services.llm import LLMService
from app.services.rate_limiter import RateLimiter

logger = logging.getLogger("cinebox.api.chat")
router = APIRouter(prefix="/ai/chat", tags=["chat"])

# We instantiate these globally for the router to avoid reloading models/redis on every request
# In a larger app, you might use Depends() with a singleton, but this works fine for our scale.
settings = get_settings()
embedder = CatalogEmbedder()
llm_service = LLMService(settings)
rate_limiter = RateLimiter(settings)

import uuid
from app.repositories.conversation import ConversationRepository
from app.core.db import get_postgres_connection, DatabaseConfigError

def get_conversation_repository(
    repository: CatalogRepository = Depends(get_repository),
) -> Generator[ConversationRepository, None, None]:
    if isinstance(repository, CatalogRepository) and hasattr(repository, "_connection"):
        yield ConversationRepository(repository._connection)
        return

    connection: psycopg.Connection | None = None
    settings = get_settings()
    try:
        connection = get_postgres_connection(settings)
        yield ConversationRepository(connection)
    except DatabaseConfigError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection failed",
        ) from e
    finally:
        if connection is not None:
            connection.close()

from pydantic import BaseModel, Field, field_validator

class ChatRequest(BaseModel):
    user_id: str | None = Field(
        default=None, description="Optional user identifier in body (ignored; verified token identity takes precedence)"
    )
    message: str = Field(..., min_length=1)
    conversation_id: str | None = Field(default=None)

    @field_validator("conversation_id")
    @classmethod
    def validate_conversation_id(cls, v: str | None) -> str | None:
        if v is not None:
            v_clean = v.strip()
            if not v_clean:
                return None
            try:
                uuid.UUID(v_clean)
            except ValueError:
                raise ValueError("Invalid conversation_id: must be a valid UUID string")
            return v_clean
        return None

@router.post("")
async def chat(
    req: ChatRequest,
    user_id: str = Depends(get_current_user_id),
    repository: CatalogRepository = Depends(get_repository),
    conv_repo: ConversationRepository = Depends(get_conversation_repository)
):
    # 1. Rate Limiting
    limit_result = rate_limiter.check_rate_limit(user_id, max_requests=10, window_seconds=60)
    allowed = bool(limit_result[0]) if isinstance(limit_result, (tuple, list)) else bool(limit_result)
    retry_after = (
        limit_result[1]
        if isinstance(limit_result, (tuple, list)) and len(limit_result) > 1
        else 60
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    # 2. Embed user query
    if not req.message.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message cannot be empty",
        )
        
    conversation_id = req.conversation_id or str(uuid.uuid4())
    history = conv_repo.get_history(conversation_id, user_id)
    
    # 2. Single unified step: multi-turn context resolution & thematic HyDE expansion
    search_query = await run_in_threadpool(
        llm_service.prepare_search_expansion,
        req.message,
        history,
    )
        
    try:
        # get the 384-dimensional vector for the expanded search query
        query_vectors = await run_in_threadpool(
            embedder.generate_text_embeddings,
            [search_query],
        )
        query_embedding = query_vectors[0]
    except Exception as e:
        logger.error(f"Failed to embed query: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process text.",
        )

    # 3. Retrieve k=15 candidates from Postgres pgvector
    raw_candidates = await run_in_threadpool(
        repository.search_by_text,
        query_embedding,
        15,
    )
    
    # Save the user's message
    conv_repo.add_message(conversation_id, user_id, "user", req.message)

    # 4. Stream response using SSE with dynamic citation prefix parsing
    async def stream_wrapper():
        # First, yield the conversation_id so the frontend can track it
        yield {"event": "conversation_id", "data": json.dumps({"conversation_id": conversation_id})}
        
        full_response = []
        # Then stream the actual RAG response (LLM selects cited sources from raw_candidates pool)
        response_events = llm_service.stream_rag_response(
            req.message,
            raw_candidates,
            history=history,
        )
        async for event in iterate_in_threadpool(response_events):
            if event["event"] == "message":
                try:
                    data = json.loads(event["data"])
                    if "token" in data:
                        full_response.append(data["token"])
                except json.JSONDecodeError:
                    pass
            yield event
            
        # Finally, save the assistant's response to the database
        if full_response:
            conv_repo.add_message(conversation_id, user_id, "assistant", "".join(full_response))
    
    return EventSourceResponse(stream_wrapper())
