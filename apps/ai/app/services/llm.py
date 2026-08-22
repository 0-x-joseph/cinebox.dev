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
        self.primary_provider = getattr(settings, "primary_llm_provider", "gemini").lower()

    def _extract_retry_delay(self, error: Exception) -> float | None:
        """Extracts retry delay in seconds from Google/Groq rate-limit errors if small."""
        err_str = str(error)
        match = re.search(r'retry(?:Delay|\s+in\s+)?[\'":\s]*([0-9]+(?:\.[0-9]+)?)s?', err_str, re.IGNORECASE)
        if match:
            try:
                delay = float(match.group(1))
                if 0 < delay <= 2.0:
                    return delay
            except (ValueError, TypeError):
                pass
        return None

    def _generate_gemini(self, prompt: str, temperature: float = 0.0) -> str | None:
        """Calls Gemini with backoff, jitter, and fallback model."""
        if not self.gemini_client:
            return None

        models_to_try = [self.gemini_primary_model, self.gemini_fallback_model]
        config = types.GenerateContentConfig(temperature=temperature)

        for model in models_to_try:
            delay = 0.5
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
                    if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                        break # Immediately move to fallback model or Groq
                    server_delay = self._extract_retry_delay(e)
                    wait_time = server_delay if server_delay else (delay + random.uniform(0.1, 0.2))
                    time.sleep(wait_time)
                    delay *= 1.5

        return None

    def _generate_groq(self, prompt: str, temperature: float = 0.0) -> str | None:
        """Calls Groq (openai/gpt-oss-120b) as secondary vendor fallback."""
        if not self.groq_client:
            return None

        try:
            resp = self.groq_client.chat.completions.create(
                model=self.groq_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=300,
            )
            if resp and resp.choices and resp.choices[0].message.content:
                return resp.choices[0].message.content.strip()
        except Exception as e:
            logger.warning(f"Groq generation failed on {self.groq_model}: {e}")

        return None

    def prepare_search_expansion(self, query: str, history: list[dict] | None = None) -> str:
        """
        Unified single LLM step: contextual multi-turn reformulation + HyDE thematic expansion.
        Tries primary provider -> secondary provider -> raw query fallback.
        """
        history_str = "None"
        if history:
            history_str = "\n".join(
                f"{msg['role'].capitalize()}: {msg['content']}"
                for msg in history[-4:]
            )

        prompt = EXPANSION_PROMPT_TEMPLATE.format(history=history_str, query=query)

        providers = ["groq", "gemini"] if self.primary_provider == "groq" else ["gemini", "groq"]

        for provider in providers:
            if provider == "gemini":
                result = self._generate_gemini(prompt, temperature=0.0)
                if result:
                    return result
            elif provider == "groq":
                result = self._generate_groq(prompt, temperature=0.0)
                if result:
                    logger.info("Search expansion succeeded via Groq.")
                    return result

        # Fallback: Raw query
        logger.warning("All LLM providers failed for search expansion. Falling back to raw query.")
        return query

    def reformulate_query(self, query: str, history: list[dict] | None = None) -> str:
        """Backwards-compatible alias for prepare_search_expansion."""
        return self.prepare_search_expansion(query, history=history)

    def filter_relevant_sources(self, query: str, candidates: list[dict], max_sources: int = 5) -> list[dict]:
        """Passes candidates to stream_rag_response where the model selects exact cited sources."""
        if not candidates:
            return []
        sorted_candidates = sorted(candidates, key=lambda x: x.get("score", 0.0), reverse=True)
        return sorted_candidates[:max_sources]

    def _stream_gemini(self, prompt: str) -> Generator[str, None, bool]:
        """Generator yielding tokens from Gemini streaming."""
        if not self.gemini_client:
            return

        models_to_try = [self.gemini_primary_model, self.gemini_fallback_model]
        for model in models_to_try:
            delay = 0.5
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
                        return
                except Exception as e:
                    logger.warning(f"Gemini streaming failed on model={model} attempt={attempt+1}: {e}")
                    if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                        break # Immediately move to fallback model or Groq
                    server_delay = self._extract_retry_delay(e)
                    wait_time = server_delay if server_delay else (delay + random.uniform(0.1, 0.2))
                    time.sleep(wait_time)
                    delay *= 1.5

    def _stream_groq(self, prompt: str) -> Generator[str, None, bool]:
        """Generator yielding tokens from Groq streaming."""
        if not self.groq_client:
            return

        try:
            stream = self.groq_client.chat.completions.create(
                model=self.groq_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                stream=True,
            )
            for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as e:
            logger.warning(f"Groq streaming failed: {e}")

    def _parse_and_yield_stream(self, token_gen, context_items: list[dict]) -> Generator[dict[str, str], None, bool]:
        """
        Consumes tokens from provider, parses the initial JSON array of cited tmdb_ids,
        emits the filtered 'sources' event first, then streams remaining prose as 'message' events.
        """
        buffer = ""
        prefix_done = False
        context_map = {item["tmdb_id"]: item["title"] for item in context_items}
        streamed_any = False

        for token in token_gen:
            streamed_any = True
            if not prefix_done:
                buffer += token
                match = re.search(r'(?:```(?:json)?\s*)?\[\s*([0-9\s,]*)\s*\](?:\s*```)?(?:\n|\r\n)?', buffer, re.DOTALL)
                if match:
                    id_str = match.group(1)
                    raw_ids = [int(x.strip()) for x in id_str.split(',') if x.strip().isdigit()]
                    cited_sources = [
                        {"tmdb_id": tmdb_id, "title": context_map[tmdb_id]}
                        for tmdb_id in raw_ids if tmdb_id in context_map
                    ]
                    # Emit ONLY the cited/relevant sources
                    yield {"event": "sources", "data": json.dumps(cited_sources)}
                    prefix_done = True
                    rem_text = buffer[match.end():].lstrip('\r\n')
                    if rem_text:
                        yield {"event": "message", "data": json.dumps({"token": rem_text})}
                elif len(buffer) > 300 or "\n\n" in buffer:
                    # Fallback if no array detected
                    fallback_sources = [{"tmdb_id": item["tmdb_id"], "title": item["title"]} for item in context_items[:5]]
                    yield {"event": "sources", "data": json.dumps(fallback_sources)}
                    prefix_done = True
                    yield {"event": "message", "data": json.dumps({"token": buffer})}
            else:
                yield {"event": "message", "data": json.dumps({"token": token})}

        if not prefix_done and streamed_any:
            fallback_sources = [{"tmdb_id": item["tmdb_id"], "title": item["title"]} for item in context_items[:5]]
            yield {"event": "sources", "data": json.dumps(fallback_sources)}
            if buffer:
                yield {"event": "message", "data": json.dumps({"token": buffer})}

        return streamed_any

    def stream_rag_response(
        self, query: str, context_items: list[dict], history: list[dict] | None = None
    ) -> Generator[dict[str, str], None, None]:
        """
        Streams grounded RAG response:
        1. Prompts the model to prefix its response with a JSON array of the tmdb_ids it actually cites.
        2. Parses that prefix into the 'sources' SSE event on-the-fly.
        3. Streams the grounded prose as 'message' SSE events.
        """
        # If no API keys at all, mock response (offline / test mode)
        if not self.gemini_client and not self.groq_client:
            logger.warning("No LLM API keys provided. Returning mock response.")
            sources = [{"tmdb_id": item["tmdb_id"], "title": item["title"]} for item in context_items[:5]]
            yield {"event": "sources", "data": json.dumps(sources)}
            yield {"event": "message", "data": json.dumps({"token": "[MOCK] No API key provided. Matching titles are shown above."})}
            return

        # 2. Build the grounded prompt with structured citation instructions
        context_str = "\n".join(
            f"- {item['title']} (tmdb_id: {item['tmdb_id']}): {item.get('text_document', item.get('title', ''))}"
            for item in context_items
        )
        
        history_str = ""
        if history:
            history_str = "CONVERSATION HISTORY:\n" + "\n".join(
                f"{msg['role'].capitalize()}: {msg['content']}"
                for msg in history[-4:]
            ) + "\n\n"

        prompt = (
            "You are CineSphere AI, an expert movie and TV show assistant.\n"
            "Answer the user's question based strictly on the following catalog context.\n\n"
            "IMPORTANT FORMATTING INSTRUCTIONS:\n"
            "1. On the very first line of your response, output ONLY a JSON array containing the tmdb_id integers of the titles from CONTEXT that are genuinely relevant and that you will recommend/cite in your answer. Example: [1368881, 309798] or [] if none match.\n"
            "2. After the JSON array on a new line, provide your natural, helpful, grounded answer explaining why the chosen titles fit the user's request.\n"
            "3. If the context does not contain relevant information, state that clearly and do not invent movies or facts.\n\n"
            f"CONTEXT:\n{context_str}\n\n"
            f"{history_str}"
            f"USER QUESTION: {query}"
        )

        # 3. Stream from Primary Provider -> Secondary Provider Fallback
        providers = ["groq", "gemini"] if self.primary_provider == "groq" else ["gemini", "groq"]

        for provider in providers:
            if provider == "gemini":
                gemini_tokens = list(self._stream_gemini(prompt))
                if gemini_tokens:
                    for event in self._parse_and_yield_stream(gemini_tokens, context_items):
                        yield event
                    return
            elif provider == "groq":
                groq_tokens = list(self._stream_groq(prompt))
                if groq_tokens:
                    for event in self._parse_and_yield_stream(groq_tokens, context_items):
                        yield event
                    return

        # 4. Last Resort Grounded Fallback
        logger.error("All LLM providers failed. Emitting graceful catalog fallback message.")
        fallback_sources = [{"tmdb_id": item["tmdb_id"], "title": item["title"]} for item in context_items[:5]]
        yield {"event": "sources", "data": json.dumps(fallback_sources)}
        fallback_msg = (
            "I found the relevant options listed above in our catalog matching your request, "
            "but I couldn't generate a full AI summary at this moment. Please check out the recommended titles!"
        )
        yield {"event": "message", "data": json.dumps({"token": fallback_msg})}
