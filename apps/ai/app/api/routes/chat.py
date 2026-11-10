"""Chat and RAG streaming routes."""

import json
import logging
import re
import uuid
from collections.abc import Generator

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sse_starlette.sse import EventSourceResponse
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool

from app.api.routes.recommendations import get_repository
from app.core.auth import get_current_user_id
from app.core.config import Settings, get_settings
from app.core.db import DatabaseConfigError, get_postgres_connection
from app.repositories.catalog import CatalogRepository
from app.repositories.conversation import ConversationRepository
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

# A media noun makes an explicit count meaningful ("give me 10 movies"). The number
# and the noun are matched independently because the genre often sits between them
# ("give me 10 thriller and science fiction movies").
_MEDIA_NOUN_RE = re.compile(
    r"\b(?:movies?|films?|titles?|shows?|series|suggestions?|recommendations?)\b",
    re.IGNORECASE,
)
_COUNT_RE = re.compile(r"\b(\d{1,2})\b")


def resolve_citation_cap(message: str, config: Settings) -> int:
    """Citations allowed this turn: default, widened to an explicit request, clamped to k."""
    requested = 0
    if _MEDIA_NOUN_RE.search(message):
        match = _COUNT_RE.search(message)
        if match:
            requested = int(match.group(1))
    return min(max(config.chat_max_citations, requested), config.chat_top_k)


# Media-type intent: "movies like X" / "shows like Y". Both or neither -> no constraint.
_MOVIE_INTENT_RE = re.compile(r"\b(movies?|films?)\b", re.IGNORECASE)
_TV_INTENT_RE = re.compile(r"\b(tv|shows?|series|episodes?|seasons?|binge)\b", re.IGNORECASE)

# Floor relaxation ladder: start strict, step down until the pool is usable.
_FLOOR_STEPS = (0.45, 0.40, 0.35)


def detect_media_intent(message: str) -> str | None:
    """Return "movie", "tv", or None when the request is not media-type specific."""
    wants_movie = bool(_MOVIE_INTENT_RE.search(message))
    wants_tv = bool(_TV_INTENT_RE.search(message))
    if wants_movie and not wants_tv:
        return "movie"
    if wants_tv and not wants_movie:
        return "tv"
    return None


def retrieval_floor_ladder(configured: float) -> list[float | None]:
    """Similarity floors to try, strictest first, ending with no floor at all."""
    return [*sorted({configured, *_FLOOR_STEPS}, reverse=True), None]


def partition_by_intent(candidates: list[dict], intent: str, limit: int) -> list[dict]:
    """Float the requested media type to the front, backfilling from the rest."""
    wanted = [c for c in candidates if c.get("content_type") == intent]
    other = [c for c in candidates if c.get("content_type") != intent]
    return (wanted + other)[:limit]


# -----------------------------------------------------------------------
# Dependencies
# -----------------------------------------------------------------------

def get_conversation_repository(
    repository: CatalogRepository = Depends(get_repository),
) -> Generator[ConversationRepository, None, None]:
    """Yield a conversation repository sharing the request database connection."""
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


class ChatRequest(BaseModel):
    user_id: str | None = Field(
        default=None, description="Optional user identifier in body (ignored; verified token identity takes precedence)"
    )
    message: str = Field(..., min_length=1)
    conversation_id: str | None = Field(default=None)

    @field_validator("conversation_id")
    @classmethod
    def validate_conversation_id(cls, v: str | None) -> str | None:
        """Normalize an optional conversation ID and reject malformed UUIDs."""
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

# -----------------------------------------------------------------------
# Chat endpoint
# -----------------------------------------------------------------------

@router.post("")
async def chat(
    req: ChatRequest,
    user_id: str = Depends(get_current_user_id),
    repository: CatalogRepository = Depends(get_repository),
    conv_repo: ConversationRepository = Depends(get_conversation_repository)
):
    """Stream a grounded RAG answer and persist both conversation turns."""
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

    # 3. Retrieve candidates, honouring the media type the user asked for and
    #    relaxing the similarity floor until the pool is big enough to choose from.
    citation_cap = resolve_citation_cap(req.message, settings)
    min_pool = max(settings.chat_min_pool, citation_cap * 2)
    intent = detect_media_intent(req.message)

    # Retrieval bookkeeping for the log line below: which rung of the floor ladder
    # satisfied the pool, and how much the strictest rung had left.
    ladder_stats: dict[str, object] = {
        "floor_used": None,
        "pool_before": 0,
        "pool_after": 0,
        "fallback_used": False,
    }

    async def retrieve(content_type: str | None) -> list[dict]:
        """Retrieve candidates while relaxing the similarity floor until the pool is large enough."""
        for position, floor in enumerate(retrieval_floor_ladder(settings.chat_min_similarity)):
            rows = await run_in_threadpool(
                repository.search_by_text,
                query_embedding,
                settings.chat_top_k,
                floor,
                content_type,
            )
            if position == 0:
                ladder_stats["pool_before"] = len(rows)
            if len(rows) >= min_pool or floor is None:
                ladder_stats["floor_used"] = floor
                return rows
        return []

    raw_candidates = await retrieve(intent)
    if intent is not None and len(raw_candidates) < min_pool:
        # The requested type is too rare to fill a pool on its own: search mixed
        # and float the requested type to the front instead of returning nothing.
        ladder_stats["fallback_used"] = True
        raw_candidates = partition_by_intent(
            await retrieve(None), intent, settings.chat_top_k
        )
    ladder_stats["pool_after"] = len(raw_candidates)

    logger.info(
        "Chat retrieval resolved",
        extra={
            "chat.conversation_id": conversation_id,
            "chat.history_turns": len(history),
            "chat.message.length": len(req.message),
            "chat.expansion.length": len(search_query),
            "chat.expansion.preview": search_query[:80],
            "chat.citations.cap": citation_cap,
            "retrieval.k": settings.chat_top_k,
            "retrieval.min_pool": min_pool,
            "retrieval.floor_used": (
                ladder_stats["floor_used"] if ladder_stats["floor_used"] is not None else "unfiltered"
            ),
            "retrieval.pool_before": ladder_stats["pool_before"],
            "retrieval.pool_after": ladder_stats["pool_after"],
            "retrieval.media_intent": intent or "none",
            "retrieval.fallback_used": ladder_stats["fallback_used"],
        },
    )

    # Save the user's message
    conv_repo.add_message(conversation_id, user_id, "user", req.message)

    # 4. Stream response using SSE with dynamic citation prefix parsing
    async def stream_wrapper():
        """Stream the LLM events and persist the completed assistant response."""
        # First, yield the conversation_id so the frontend can track it
        yield {"event": "conversation_id", "data": json.dumps({"conversation_id": conversation_id})}

        full_response = []
        cited_ids: list[str] = []
        # Then stream the actual RAG response (LLM selects cited sources from raw_candidates pool)
        response_events = llm_service.stream_rag_response(
            req.message,
            raw_candidates,
            history=history,
            max_citations=citation_cap,
        )
        async for event in iterate_in_threadpool(response_events):
            if event["event"] == "sources":
                try:
                    cited_ids = [
                        f"{item.get('content_type', 'movie')}:{item['tmdb_id']}"
                        for item in json.loads(event["data"])
                    ]
                except (json.JSONDecodeError, KeyError, TypeError):
                    cited_ids = []
            elif event["event"] == "message":
                try:
                    data = json.loads(event["data"])
                    if "token" in data:
                        full_response.append(data["token"])
                except json.JSONDecodeError:
                    pass
            yield event

        logger.info(
            "Chat response completed",
            extra={
                "chat.conversation_id": conversation_id,
                "chat.citations.count": len(cited_ids),
                "chat.citations.ids": cited_ids,
                "chat.response.length": len("".join(full_response)),
            },
        )

        # Finally, save the assistant's response to the database
        if full_response:
            conv_repo.add_message(conversation_id, user_id, "assistant", "".join(full_response))

    return EventSourceResponse(stream_wrapper())
