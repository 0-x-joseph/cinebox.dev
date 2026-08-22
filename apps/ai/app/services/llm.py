from __future__ import annotations

import json
import logging
import random
import re
import time
from typing import Any, Generator
from google import genai
from google.genai import types

try:
    import groq
except ImportError:
    groq = None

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
        self.gemini_api_key = settings.gemini_api_key
        self.gemini_client = genai.Client(api_key=self.gemini_api_key) if self.gemini_api_key else None
        
        self.groq_api_key = settings.groq_api_key
        self.groq_client = groq.Groq(api_key=self.groq_api_key) if (groq and self.groq_api_key) else None

        # Gemini model hierarchy (updated to valid models)
        self.gemini_primary_model = "gemini-3.6-flash"
        self.gemini_fallback_model = "gemini-3.5-flash-lite"

        # Groq model
        self.groq_model = "openai/gpt-oss-120b"

    def _extract_retry_delay(self, error: Exception) -> float | None:
        """Extracts retry delay in seconds from Google/Groq rate-limit errors if present."""
        err_str = str(error)
        # Look for e.g. "retry in 42.7s" or "retryDelay': '42s'"
        match = re.search(r'retry(?:Delay|\s+in\s+)?[\'":\s]*([0-9]+(?:\.[0-9]+)?)s?', err_str, re.IGNORECASE)
        if match:
            try:
                delay = float(match.group(1))
                if 0 < delay <= 10.0:
                    return delay
            except (ValueError, TypeError):
                pass
        return None

    def _generate_gemini(self, prompt: str, temperature: float = 0.0, max_tokens: int | None = None) -> str | None:
        """Calls Gemini with backoff, jitter, and fallback model."""
        if not self.gemini_client:
            return None

        models_to_try = [self.gemini_primary_model, self.gemini_fallback_model]
        config = types.GenerateContentConfig(
            temperature=temperature,
            max_output_tokens=max_tokens,
        )

        for model in models_to_try:
            delay = 0.8
            for attempt in range(2):
                try:
                    resp = self.gemini_client.models.generate_content(
                        model=model,
                        contents=prompt,
                        config=config,
                    )
                    if resp and resp.text:
                        return resp.text.strip()
                except Exception as e:
                    logger.warning(f"Gemini generation failed on model={model} attempt={attempt+1}: {e}")
                    server_delay = self._extract_retry_delay(e)
                    wait_time = server_delay if server_delay else (delay + random.uniform(0.1, 0.3))
                    time.sleep(wait_time)
                    delay *= 1.5

        return None

    def _generate_groq(self, prompt: str, temperature: float = 0.0, max_tokens: int | None = None) -> str | None:
        """Calls Groq (openai/gpt-oss-120b) as secondary vendor fallback."""
        if not self.groq_client:
            return None

        try:
            resp = self.groq_client.chat.completions.create(
                model=self.groq_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=max_tokens or 256,
            )
            if resp and resp.choices and resp.choices[0].message.content:
                return resp.choices[0].message.content.strip()
        except Exception as e:
            logger.warning(f"Groq generation failed on {self.groq_model}: {e}")

        return None

    def prepare_search_expansion(self, query: str, history: list[dict] | None = None) -> str:
        """
        Unified single LLM step: contextual multi-turn reformulation + HyDE thematic expansion.
        Tries Gemini -> Groq fallback -> raw query fallback.
        """
        history_str = "None"
        if history:
            history_str = "\n".join(
                f"{msg['role'].capitalize()}: {msg['content']}"
                for msg in history[-4:]
            )

        prompt = EXPANSION_PROMPT_TEMPLATE.format(history=history_str, query=query)

        # 1. Primary: Gemini
        result = self._generate_gemini(prompt, temperature=0.0)
        if result:
            return result

        # 2. Fallback: Groq
        result = self._generate_groq(prompt, temperature=0.0)
        if result:
            logger.info("Search expansion succeeded via Groq fallback.")
            return result

        # 3. Fallback: Raw query
        logger.warning("All LLM providers failed for search expansion. Falling back to raw query.")
        return query

    def reformulate_query(self, query: str, history: list[dict] | None = None) -> str:
        """Backwards-compatible alias for prepare_search_expansion."""
        return self.prepare_search_expansion(query, history=history)

    def filter_relevant_sources(self, query: str, candidates: list[dict], max_sources: int = 5) -> list[dict]:
        """Filters top-15 pgvector candidates to discard low-scoring outliers."""
        if not candidates:
            return []
        if len(candidates) <= max_sources:
            return candidates

        sorted_candidates = sorted(candidates, key=lambda x: x.get("score", 0.0), reverse=True)
        return sorted_candidates[:max_sources]

    def _stream_gemini(self, prompt: str) -> Generator[str, None, bool]:
        """Generator yielding tokens from Gemini streaming. Returns True if succeeded."""
        if not self.gemini_client:
            return False

        models_to_try = [self.gemini_primary_model, self.gemini_fallback_model]
        for model in models_to_try:
            delay = 0.8
            for attempt in range(2):
                try:
                    stream = self.gemini_client.models.generate_content_stream(
                        model=model,
                        contents=prompt,
                        config=types.GenerateContentConfig(temperature=0.3),
                    )
                    has_tokens = False
                    for chunk in stream:
                        if chunk.text:
                            has_tokens = True
                            yield chunk.text
                    if has_tokens:
                        return True
                except Exception as e:
                    logger.warning(f"Gemini streaming failed on model={model} attempt={attempt+1}: {e}")
                    server_delay = self._extract_retry_delay(e)
                    wait_time = server_delay if server_delay else (delay + random.uniform(0.1, 0.3))
                    time.sleep(wait_time)
                    delay *= 1.5

        return False

    def _stream_groq(self, prompt: str) -> Generator[str, None, bool]:
        """Generator yielding tokens from Groq streaming. Returns True if succeeded."""
        if not self.groq_client:
            return False

        try:
            stream = self.groq_client.chat.completions.create(
                model=self.groq_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                stream=True,
            )
            has_tokens = False
            for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    has_tokens = True
                    yield chunk.choices[0].delta.content
            if has_tokens:
                return True
        except Exception as e:
            logger.warning(f"Groq streaming failed: {e}")

        return False

    def stream_rag_response(
        self, query: str, context_items: list[dict], history: list[dict] | None = None
    ) -> Generator[dict[str, str], None, None]:
        """
        Streams grounded RAG response:
        1. Always yields verified sources first.
        2. Attempts Gemini streaming (with backoff & fallback model).
        3. If Gemini fails, falls back to Groq streaming.
        4. If both fail, streams a helpful catalog-grounded fallback summary.
        """
        # 1. Yield ONLY verified relevant sources
        sources = [
            {"tmdb_id": item["tmdb_id"], "title": item["title"]}
            for item in context_items
        ]
        yield {"event": "sources", "data": json.dumps(sources)}

        # If no API keys at all, mock response (offline / test mode)
        if not self.gemini_client and not self.groq_client:
            logger.warning("No LLM API keys provided. Returning mock response.")
            yield {"event": "message", "data": json.dumps({"token": "[MOCK] No API key provided. Matching titles are shown above."})}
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

        # 3. Try Primary: Gemini Streaming
        gemini_success = False
        try:
            token_gen = self._stream_gemini(prompt)
            for token in token_gen:
                gemini_success = True
                yield {"event": "message", "data": json.dumps({"token": token})}
        except Exception as e:
            logger.warning(f"Error in Gemini streaming loop: {e}")

        if gemini_success:
            return

        # 4. Fallback Vendor: Groq Streaming
        logger.info("Falling back to Groq provider for RAG streaming...")
        groq_success = False
        try:
            token_gen = self._stream_groq(prompt)
            for token in token_gen:
                groq_success = True
                yield {"event": "message", "data": json.dumps({"token": token})}
        except Exception as e:
            logger.warning(f"Error in Groq streaming loop: {e}")

        if groq_success:
            return

        # 5. Last Resort Grounded Message Fallback (Step 4)
        logger.error("Both Gemini and Groq failed. Emitting graceful catalog fallback message.")
        fallback_msg = (
            "I found the relevant options listed above in our catalog matching your request, "
            "but I couldn't generate a full AI summary at this moment. Please check out the recommended titles!"
        )
        yield {"event": "message", "data": json.dumps({"token": fallback_msg})}
