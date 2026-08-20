import logging
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from app.core.config import get_settings, Settings
from app.repositories.catalog import CatalogRepository
from app.api.routes.recommendations import get_repository
from app.services.embedder import CatalogEmbedder
from app.services.llm import LLMService
from app.services.rate_limiter import RateLimiter

logger = logging.getLogger("cinesphere.api.chat")
router = APIRouter(prefix="/ai/chat", tags=["chat"])

# We instantiate these globally for the router to avoid reloading models/redis on every request
# In a larger app, you might use Depends() with a singleton, but this works fine for our scale.
settings = get_settings()
embedder = CatalogEmbedder()
llm_service = LLMService(settings)
rate_limiter = RateLimiter(settings)

class ChatRequest(BaseModel):
    user_id: str
    message: str
    conversation_id: str | None = None

@router.post("")
async def chat(
    req: ChatRequest,
    repository: CatalogRepository = Depends(get_repository),
):
    # 1. Rate Limiting
    if not rate_limiter.check_rate_limit(req.user_id, max_requests=10, window_seconds=60):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again later.",
        )

    # 2. Embed user query
    if not req.message.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message cannot be empty",
        )
        
    try:
        # get the 384-dimensional vector for the user's message
        query_embedding = embedder.generate_text_embeddings([req.message])[0]
    except Exception as e:
        logger.error(f"Failed to embed query: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process text.",
        )

    # 3. Retrieve context from Postgres
    context_items = repository.search_by_text(query_embedding, limit=5)

    # 4. Stream response using SSE
    generator = llm_service.stream_rag_response(req.message, context_items)
    
    return EventSourceResponse(generator)
