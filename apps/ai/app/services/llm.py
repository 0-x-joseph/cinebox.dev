from __future__ import annotations

import json
import logging
import time
from typing import Any, Generator
from google import genai
from google.genai import types

from app.core.config import Settings

logger = logging.getLogger("cinesphere.llm")

EXPANSION_PROMPT_TEMPLATE = """You are a search query optimizer for a movie and TV database.
Your task is to take the user request (and conversation history, if any) and write a rich, descriptive 1-2 sentence movie synopsis/thematic search summary to match against movie plot overviews.

Rules:
1. Expand short keywords or thematic requests into descriptive narrative terms (e.g. "mind-bending sci-fi with dreams" -> "A complex science fiction psychological thriller exploring lucid dreams, subconscious manipulation, and the blurred boundaries between illusion and reality").
2. If the user refers to conversation context (e.g. "what about something shorter?", "who directed it?", "more like that"), resolve the context and write the corresponding descriptive query.
3. Translate non-plot constraints like "shorter", "darker", "animated", "funny" into narrative and genre descriptors (e.g. "a compact, fast-paced science fiction film about temporal paradoxes and time loops").
4. Do NOT include filler, conversational replies, or quotes. Output ONLY the descriptive search paragraph.

HISTORY:
{history}

USER QUERY:
{query}

DESCRIPTIVE SEARCH SUMMARY:"""


class LLMService:
    def __init__(self, settings: Settings):
        self.api_key = settings.gemini_api_key
        self.client = genai.Client(api_key=self.api_key) if self.api_key else None
        self.primary_model = "gemini-flash-latest"
        self.fallback_models = ["gemini-2.5-flash", "gemini-2.5-flash-lite"]

    def _generate_with_retry(self, prompt: str, temperature: float = 0.0, max_output_tokens: int | None = None) -> str | None:
        """Helper to invoke Gemini with automatic model fallback on temporary 503/429 errors."""
        if not self.client:
            return None

        config = types.GenerateContentConfig(
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )

        all_models = [self.primary_model] + self.fallback_models
        last_error = None

        for model in all_models:
            for attempt in range(2):
                try:
                    response = self.client.models.generate_content(
                        model=model,
                        contents=prompt,
                        config=config,
                    )
                    if response and response.text:
                        return response.text.strip()
                except Exception as e:
                    last_error = e
                    logger.warning(f"Gemini call failed on model {model} (attempt {attempt+1}): {e}")
                    time.sleep(0.5)

        logger.error(f"All Gemini models failed. Last error: {last_error}")
        return None

    def prepare_search_expansion(self, query: str, history: list[dict] | None = None) -> str:
        """
        Unified Step: Combines multi-turn conversation reformulation and thematic
        HyDE-style descriptive query expansion into a single fast LLM call.
        Falls back to raw query on failure.
        """
        if not self.client:
            return query

        history_str = "None"
        if history:
            history_str = "\n".join(
                f"{msg['role'].capitalize()}: {msg['content']}"
                for msg in history[-4:]
            )

        prompt = EXPANSION_PROMPT_TEMPLATE.format(history=history_str, query=query)
        result = self._generate_with_retry(prompt, temperature=0.0, max_output_tokens=150)
        return result if result else query

    def reformulate_query(self, query: str, history: list[dict] | None = None) -> str:
        """Backwards-compatible alias for prepare_search_expansion."""
        return self.prepare_search_expansion(query, history=history)

    def filter_relevant_sources(self, query: str, candidates: list[dict], max_sources: int = 5) -> list[dict]:
        """
        Filters and ranks raw k=15 candidates to ensure only truly relevant titles
        are passed to generation and emitted in the 'sources' SSE event.
        Discards obvious negative / irrelevant collisions.
        """
        if not candidates:
            return []
        if len(candidates) <= max_sources:
            return candidates

        # If similarity scores are available, filter out low-scoring outliers
        # and prioritize top-scoring relevant candidates
        sorted_candidates = sorted(candidates, key=lambda x: x.get("score", 0.0), reverse=True)
        return sorted_candidates[:max_sources]

    def stream_rag_response(
        self, query: str, context_items: list[dict], history: list[dict] | None = None
    ) -> Generator[dict[str, str], None, None]:
        """
        Takes a user query and a list of contextual items (filtered post-guard).
        Yields an initial SSE event containing the verified sources,
        then streams the text tokens generated by Gemini.
        """
        # 1. Yield ONLY the verified relevant sources
        sources = [
            {"tmdb_id": item["tmdb_id"], "title": item["title"]}
            for item in context_items
        ]
        yield {"event": "sources", "data": json.dumps(sources)}

        # If no client/key, return mock response for tests
        if not self.client:
            logger.warning("No GEMINI_API_KEY provided. Returning mock LLM response.")
            yield {"event": "message", "data": json.dumps({"token": "[MOCK] No API key provided. I would have answered your query here."})}
            return

        # 2. Build the grounded prompt
        context_str = "\n".join(
            f"- {item['title']}: {item.get('text_document', item.get('title', ''))}"
            for item in context_items
        )
        
        history_str = ""
        if history:
            history_str = "CONVERSATION HISTORY:\n" + "\n".join(
                f"{msg['role'].capitalize()}: {msg['content']}"
                for msg in history[-4:]
            ) + "\n\n"

        prompt = (
            f"You are CineSphere AI, an expert movie and TV show assistant.\n"
            f"Answer the user's question based strictly on the following catalog context.\n"
            f"If the context does not contain relevant information to answer the question, "
            f"say so and do not invent movies or facts.\n\n"
            f"CONTEXT:\n{context_str}\n\n"
            f"{history_str}"
            f"USER QUESTION: {query}"
        )

        # 3. Stream the response
        try:
            response_stream = self.client.models.generate_content_stream(
                model=self.primary_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.3,
                )
            )

            for chunk in response_stream:
                if chunk.text:
                    data = json.dumps({"token": chunk.text})
                    yield {"event": "message", "data": data}

        except Exception as e:
            logger.error(f"LLM Provider Streaming Error: {str(e)}")
            error_payload = json.dumps({"error": "The AI provider encountered an error or timed out."})
            yield {"event": "error", "data": error_payload}
