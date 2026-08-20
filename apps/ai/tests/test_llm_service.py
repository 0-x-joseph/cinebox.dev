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
        self.assertTrue(first_event.startswith("event: sources"))
        
        # Extract data payload
        data_str = first_event.split("data: ")[1].strip()
        sources_data = json.loads(data_str)
        
        self.assertEqual(len(sources_data), 2)
        self.assertEqual(sources_data[0]["tmdb_id"], 1)
        self.assertEqual(sources_data[0]["title"], "Inception")
        
        # Second yield should be the message token
        second_event = next(generator)
        self.assertTrue(second_event.startswith("event: message"))
        
        token_data = json.loads(second_event.split("data: ")[1].strip())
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
        self.assertTrue(error_event.startswith("event: error"))
        self.assertIn("error", error_event)

if __name__ == "__main__":
    unittest.main()
