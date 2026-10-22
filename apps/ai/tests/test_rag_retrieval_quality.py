import json
import unittest
from unittest.mock import patch

from app.core.config import Settings
from app.services.llm import LLMService


class RAGRetrievalQualityTests(unittest.TestCase):
    def setUp(self):
        # Pin the provider so this test never depends on the ambient .env value
        # (e.g. PRIMARY_LLM_PROVIDER=groq) and can never reach a live API.
        self.settings = Settings(
            gemini_api_key="mock-api-key",
            primary_llm_provider="gemini",
        )
        self.service = LLMService(self.settings)

    def test_prepare_search_expansion_fallback_without_client(self):
        service_no_client = LLMService(Settings(gemini_api_key="", groq_api_key=""))
        raw_query = "mind-bending sci-fi with dreams"
        res = service_no_client.prepare_search_expansion(raw_query)
        self.assertEqual(res, raw_query)

    @patch.object(LLMService, "_generate_gemini")
    def test_fixture_mind_bending_sci_fi_dreams(self, mock_gen):
        mock_gen.return_value = "A science fiction psychological thriller exploring lucid dreams, subconscious manipulation, and reality-bending illusions."
        query = "mind-bending sci-fi with dreams"
        expanded = self.service.prepare_search_expansion(query)
        self.assertIn("science fiction", expanded.lower())
        self.assertIn("dreams", expanded.lower())

    @patch.object(LLMService, "_generate_gemini")
    def test_fixture_funny_with_strong_female_lead(self, mock_gen):
        mock_gen.return_value = "A witty comedy film featuring a strong, independent female protagonist navigating humorous personal and professional misadventures."
        query = "funny with strong female lead"
        expanded = self.service.prepare_search_expansion(query)
        self.assertIn("comedy", expanded.lower())
        self.assertIn("female protagonist", expanded.lower())

    @patch.object(LLMService, "_generate_gemini")
    def test_fixture_multi_turn_time_travel_shorter(self, mock_gen):
        mock_gen.return_value = "A compact, fast-paced science fiction film centered on temporal paradoxes and time travel with tight pacing."
        history = [
            {"role": "user", "content": "recommend time travel movie"},
            {"role": "assistant", "content": "Here are some time travel movies: Predestination, Back to the Future..."},
        ]
        query = "what about something shorter?"
        expanded = self.service.prepare_search_expansion(query, history=history)
        self.assertIn("time travel", expanded.lower())
        self.assertIn("compact", expanded.lower())

    def test_filter_relevant_sources_excludes_low_scoring_outliers(self):
        # 15 raw candidates from pgvector containing relevant and irrelevant titles
        raw_candidates = [
            {"tmdb_id": 101, "title": "Primer", "score": 0.85},
            {"tmdb_id": 102, "title": "Timecrimes", "score": 0.82},
            {"tmdb_id": 103, "title": "Predestination", "score": 0.79},
            {"tmdb_id": 104, "title": "Beyond the Infinite Two Minutes", "score": 0.75},
            {"tmdb_id": 105, "title": "Run Lola Run", "score": 0.71},
            {"tmdb_id": 999, "title": "The Big Short", "score": 0.42}, # irrelevant keyword match
            {"tmdb_id": 888, "title": "Random Title", "score": 0.35},
        ]
        filtered = self.service.filter_relevant_sources("time travel", raw_candidates, max_sources=5)
        self.assertEqual(len(filtered), 5)
        filtered_titles = [item["title"] for item in filtered]
        self.assertIn("Primer", filtered_titles)
        self.assertIn("Timecrimes", filtered_titles)
        # The Big Short is ranked below the top-5 relevant items and filtered out
        self.assertNotIn("The Big Short", filtered_titles)

    def test_stream_rag_response_yields_only_filtered_sources(self):
        filtered_items = [
            {"tmdb_id": 101, "content_type": "movie", "title": "Primer", "text_document": "Time travel indie."},
            {"tmdb_id": 102, "content_type": "movie", "title": "Timecrimes", "text_document": "Time loop thriller."},
        ]
        # Offline mock stream (both keys empty)
        offline_service = LLMService(Settings(gemini_api_key="", groq_api_key=""))
        events = list(offline_service.stream_rag_response("any query", filtered_items))

        sources_event = events[0]
        self.assertEqual(sources_event["event"], "sources")
        sources_data = json.loads(sources_event["data"])
        self.assertEqual(len(sources_data), 2)
        self.assertEqual(sources_data[0]["tmdb_id"], 101)
        self.assertEqual(sources_data[0]["content_type"], "movie")
        self.assertEqual(sources_data[1]["tmdb_id"], 102)


    def test_stream_rag_response_truncates_citations_to_cap(self):
        items = [
            {"tmdb_id": i, "content_type": "movie", "title": f"T{i}", "text_document": "x"}
            for i in range(1, 9)
        ]
        service = LLMService(Settings(gemini_api_key="mock-api-key", primary_llm_provider="gemini"))
        service.gemini_client = object()

        def fake_tokens():
            yield '["movie:1","movie:2","movie:3","movie:4","movie:5","movie:6","movie:7","movie:8"]\n'
            yield "Here are the picks."

        service._stream_gemini = lambda prompt, temperature=None: fake_tokens()

        events = list(service.stream_rag_response("give me 8 movies", items, max_citations=3))
        self.assertEqual(events[0]["event"], "sources")
        sources = json.loads(events[0]["data"])
        self.assertEqual(len(sources), 3, "server-side cap must truncate the citation list")

    def test_stream_rag_response_logs_provider_and_timings(self):
        items = [
            {"tmdb_id": i, "content_type": "movie", "title": f"T{i}", "text_document": "x"}
            for i in range(1, 4)
        ]
        service = LLMService(Settings(gemini_api_key="mock-api-key", primary_llm_provider="gemini"))
        service.gemini_client = object()

        def fake_tokens():
            yield '["movie:1"]\n'
            yield "Answer."

        service._stream_gemini = lambda prompt, temperature=None: fake_tokens()

        with self.assertLogs("cinebox.llm", level="INFO") as captured:
            list(service.stream_rag_response("q", items, max_citations=3))

        record = next(r for r in captured.records if r.getMessage() == "RAG response streamed")
        extra = record.__dict__
        self.assertEqual(extra["llm.provider"], "gemini")
        self.assertFalse(extra["llm.failed_over"])
        self.assertEqual(extra["llm.fallback_chain"], ["gemini"])
        self.assertIn("llm.model", extra)
        self.assertIn("llm.time_to_first_token_ms", extra)
        self.assertIn("llm.total_ms", extra)

    def test_stream_rag_response_logs_provider_failover(self):
        items = [
            {"tmdb_id": i, "content_type": "movie", "title": f"T{i}", "text_document": "x"}
            for i in range(1, 4)
        ]
        service = LLMService(
            Settings(
                gemini_api_key="mock-api-key",
                groq_api_key="mock-api-key",
                primary_llm_provider="gemini",
            )
        )
        service.gemini_client = object()
        service.groq_client = object()
        service._stream_gemini = lambda prompt, temperature=None: iter([])

        def groq_tokens():
            yield "Answer from the fallback provider."

        service._stream_groq = lambda prompt, temperature=None: groq_tokens()

        with self.assertLogs("cinebox.llm", level="INFO") as captured:
            list(service.stream_rag_response("q", items, max_citations=3))

        record = next(r for r in captured.records if r.getMessage() == "RAG response streamed")
        extra = record.__dict__
        self.assertEqual(extra["llm.provider"], "groq")
        self.assertTrue(extra["llm.failed_over"])
        self.assertEqual(extra["llm.fallback_chain"], ["gemini", "groq"])

if __name__ == "__main__":
    unittest.main()
