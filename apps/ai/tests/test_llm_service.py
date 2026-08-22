import unittest
import json
from unittest.mock import MagicMock, patch
from app.services.llm import LLMService
from app.core.config import Settings

class TestLLMService(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(gemini_api_key="mock_key", groq_api_key="mock_groq")
        self.llm_service = LLMService(self.settings)

    def test_stream_rag_response_sources_event(self):
        context_items = [
            {"tmdb_id": 1, "title": "Inception", "text_document": "A movie about dreams."},
            {"tmdb_id": 2, "title": "Interstellar", "text_document": "A movie about space."}
        ]
        
        # Mock streaming tokens from provider prefixing with cited source IDs [1]
        tokens = ["[1]\n\n", "Inception is a great film."]
        with patch.object(self.llm_service, "_stream_gemini", return_value=iter(tokens)):
            generator = self.llm_service.stream_rag_response("Query", context_items)
            
            # First yield should be the verified cited sources
            first_event = next(generator)
            self.assertEqual(first_event["event"], "sources")
            
            sources_data = json.loads(first_event["data"])
            self.assertEqual(len(sources_data), 1)
            self.assertEqual(sources_data[0]["tmdb_id"], 1)
            self.assertEqual(sources_data[0]["title"], "Inception")
            
            # Second yield should be the message token
            second_event = next(generator)
            self.assertEqual(second_event["event"], "message")
            token_data = json.loads(second_event["data"])
            self.assertIn("Inception is a great film", token_data["token"])

    def test_stream_rag_response_error_handling(self):
        context_items = [{"tmdb_id": 1, "title": "Inception"}]
        
        # Simulate both Gemini and Groq failing
        with patch.object(self.llm_service, "_stream_gemini", return_value=iter([])), \
             patch.object(self.llm_service, "_stream_groq", return_value=iter([])):
            generator = self.llm_service.stream_rag_response("Query", context_items)
            
            # First is always sources
            first_event = next(generator)
            self.assertEqual(first_event["event"], "sources")
            
            # Second should be the graceful fallback message event
            fallback_event = next(generator)
            self.assertEqual(fallback_event["event"], "message")
            self.assertIn("I found the relevant options listed above", fallback_event["data"])

    def test_reformulate_query(self):
        with patch.object(self.llm_service, "_generate_gemini", return_value="short movie about dreams"):
            history = [
                {"role": "user", "content": "movie about stealing ideas in dreams"},
                {"role": "assistant", "content": "Inception is a good choice."}
            ]
            result = self.llm_service.reformulate_query("what about a shorter one?", history)
            self.assertEqual(result, "short movie about dreams")
        
    def test_reformulate_query_fallback(self):
        with patch.object(self.llm_service, "_generate_gemini", return_value=None), \
             patch.object(self.llm_service, "_generate_groq", return_value=None):
            history = [{"role": "user", "content": "hi"}]
            result = self.llm_service.reformulate_query("what about a shorter one?", history)
            self.assertEqual(result, "what about a shorter one?")

if __name__ == "__main__":
    unittest.main()
