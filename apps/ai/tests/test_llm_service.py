import unittest
import json
from unittest.mock import MagicMock, patch
from app.services.llm import LLMService
from app.core.config import Settings

class TestLLMService(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(gemini_api_key="mock_key")
        self.llm_service = LLMService(self.settings)

    @patch("app.services.llm.genai.Client")
    def test_stream_rag_response_sources_event(self, mock_client_class):
        # Even without the client doing anything, the generator should yield sources first
        context_items = [
            {"tmdb_id": 1, "title": "Inception", "text_document": "A movie about dreams."},
            {"tmdb_id": 2, "title": "Interstellar", "text_document": "A movie about space."}
        ]
        
        # Override the service's client with a mock
        mock_client = MagicMock()
        self.llm_service.client = mock_client
        
        # Setup mock stream
        mock_chunk = MagicMock()
        mock_chunk.text = "Hello"
        mock_client.models.generate_content_stream.return_value = [mock_chunk]
        
        generator = self.llm_service.stream_rag_response("Query", context_items)
        
        # First yield should be the sources
        first_event = next(generator)
        self.assertEqual(first_event["event"], "sources")
        
        # Extract data payload
        sources_data = json.loads(first_event["data"])
        
        self.assertEqual(len(sources_data), 2)
        self.assertEqual(sources_data[0]["tmdb_id"], 1)
        self.assertEqual(sources_data[0]["title"], "Inception")
        
        # Second yield should be the message token
        second_event = next(generator)
        self.assertEqual(second_event["event"], "message")
        
        token_data = json.loads(second_event["data"])
        self.assertEqual(token_data["token"], "Hello")

    def test_stream_rag_response_error_handling(self):
        context_items = []
        
        mock_client = MagicMock()
        self.llm_service.client = mock_client
        
        # Simulate an exception during API call
        mock_client.models.generate_content_stream.side_effect = Exception("API Timeout")
        
        generator = self.llm_service.stream_rag_response("Query", context_items)
        
        # First is always sources
        next(generator)
        
        # Second should be the error event
        error_event = next(generator)
        self.assertEqual(error_event["event"], "error")
        self.assertIn("error", error_event["data"])

    def test_reformulate_query(self):
        mock_client = MagicMock()
        self.llm_service.client = mock_client
        
        mock_response = MagicMock()
        mock_response.text = "short movie about dreams"
        mock_client.models.generate_content.return_value = mock_response
        
        history = [
            {"role": "user", "content": "movie about stealing ideas in dreams"},
            {"role": "assistant", "content": "Inception is a good choice."}
        ]
        
        result = self.llm_service.reformulate_query("what about a shorter one?", history)
        
        self.assertEqual(result, "short movie about dreams")
        
        # Verify the prompt contained the history
        call_args = mock_client.models.generate_content.call_args
        prompt = call_args.kwargs["contents"]
        self.assertIn("stealing ideas in dreams", prompt)
        self.assertIn("Inception is a good choice.", prompt)
        
    def test_reformulate_query_fallback(self):
        mock_client = MagicMock()
        self.llm_service.client = mock_client
        
        mock_client.models.generate_content.side_effect = Exception("API Failure")
        
        history = [
            {"role": "user", "content": "hi"}
        ]
        
        # Should fallback to the raw query on failure
        result = self.llm_service.reformulate_query("what about a shorter one?", history)
        self.assertEqual(result, "what about a shorter one?")

if __name__ == "__main__":
    unittest.main()
