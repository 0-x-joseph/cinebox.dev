import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.routes.chat import get_conversation_repository, resolve_citation_cap
from app.api.routes.recommendations import get_repository
from app.core.auth import create_internal_token, get_current_user_id
from app.core.config import get_settings
from app.main import app


class MockCatalogRepository:
    def __init__(self):
        self.filtered: list[dict] = [
            {"tmdb_id": 1, "title": "Movie 1", "text_document": "Plot 1", "score": 0.9}
        ]
        self.calls: list[dict] = []

    def search_by_text(self, query_embedding, limit, min_similarity=None):
        self.calls.append({"limit": limit, "min_similarity": min_similarity})
        if min_similarity is not None:
            return list(self.filtered)
        return [{"tmdb_id": 1, "title": "Movie 1", "text_document": "Plot 1", "score": 0.9}]

class MockConversationRepository:
    def get_history(self, conversation_id, user_id):
        return []

    def add_message(self, conversation_id, user_id, role, content):
        pass

def override_get_conversation_repository():
    return MockConversationRepository()

class ApiChatTests(unittest.TestCase):
    def setUp(self):
        self.mock_repo = MockCatalogRepository()
        app.dependency_overrides[get_repository] = lambda: self.mock_repo
        app.dependency_overrides[get_conversation_repository] = override_get_conversation_repository
        app.dependency_overrides[get_current_user_id] = lambda: "u1"
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    @patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384])
    @patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="reformulated")
    @patch("app.api.routes.chat.llm_service.stream_rag_response")
    def test_chat_endpoint_success(self, mock_stream, mock_reformulate, mock_embed, mock_rate_limit):
        def fake_stream(query, context, history=None, **kwargs):
            yield {"event": "sources", "data": "[]"}
            yield {"event": "message", "data": "{\"token\": \"Hi\"}"}

        mock_stream.side_effect = fake_stream

        response = self.client.post("/ai/chat", json={"message": "hello"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "text/event-stream; charset=utf-8")

        content = response.content.decode("utf-8")
        self.assertIn("event: conversation_id", content)
        self.assertIn("event: sources", content)
        self.assertIn("event: message", content)

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=False)
    def test_chat_rate_limit_exceeded(self, mock_rate_limit):
        response = self.client.post("/ai/chat", json={"message": "hello"})
        self.assertEqual(response.status_code, 429)
        self.assertIn("retry-after", response.headers)

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit")
    def test_chat_rate_limit_emits_dynamic_retry_after(self, mock_rate_limit):
        from app.services.rate_limiter import RateLimitResult
        mock_rate_limit.return_value = RateLimitResult(False, 42)
        response = self.client.post("/ai/chat", json={"message": "hello"})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers.get("retry-after"), "42")

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    def test_chat_empty_message(self, mock_rate_limit):
        response = self.client.post("/ai/chat", json={"message": "   "})
        self.assertEqual(response.status_code, 400)

    def test_chat_unauthorized_fails_401(self):
        app.dependency_overrides.pop(get_current_user_id, None)
        response = self.client.post("/ai/chat", json={"message": "hello"})
        self.assertEqual(response.status_code, 401)
        self.assertIn("Missing internal authentication token", response.json()["detail"])

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    @patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384])
    @patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="reformulated")
    @patch("app.api.routes.chat.llm_service.stream_rag_response")
    def test_chat_with_valid_internal_token(self, mock_stream, mock_reformulate, mock_embed, mock_rate_limit):
        app.dependency_overrides.pop(get_current_user_id, None)
        settings = get_settings()
        token = create_internal_token(user_id="verified-chat-user", secret=settings.ai_service_secret)

        def fake_stream(query, context, history=None, **kwargs):
            yield {"event": "sources", "data": "[]"}
            yield {"event": "message", "data": "{\"token\": \"Hi\"}"}

        mock_stream.side_effect = fake_stream

        response = self.client.post(
            "/ai/chat",
            headers={"X-Internal-Auth": token},
            json={"message": "hello"},
        )
        self.assertEqual(response.status_code, 200)

    def test_citation_cap_parsing(self):
        settings = get_settings()
        self.assertEqual(resolve_citation_cap("hello there", settings), settings.chat_max_citations)
        self.assertEqual(resolve_citation_cap("give me 10 movies", settings), 10)
        self.assertEqual(resolve_citation_cap("show me 3 shows", settings), settings.chat_max_citations)
        self.assertEqual(resolve_citation_cap("40 films please", settings), settings.chat_top_k)
        # The count may be separated from the noun by the genre (live-test regression)
        self.assertEqual(
            resolve_citation_cap("give me 10 thriller and science fiction movies", settings), 10
        )
        # A number without a media noun is not a request for more titles
        self.assertEqual(resolve_citation_cap("I have 9 unread notifications", settings), settings.chat_max_citations)

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    @patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384])
    @patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="reformulated")
    @patch("app.api.routes.chat.llm_service.stream_rag_response", return_value=[])
    def test_chat_applies_floor_and_top_k(self, mock_stream, mock_reformulate, mock_embed, mock_rate_limit):
        settings = get_settings()
        response = self.client.post("/ai/chat", json={"message": "hello"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.mock_repo.calls), 1)
        self.assertEqual(self.mock_repo.calls[0]["limit"], settings.chat_top_k)
        self.assertEqual(self.mock_repo.calls[0]["min_similarity"], settings.chat_min_similarity)

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    @patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384])
    @patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="reformulated")
    @patch("app.api.routes.chat.llm_service.stream_rag_response", return_value=[])
    def test_chat_falls_back_to_unfiltered_when_floor_empties_pool(self, mock_stream, mock_reformulate, mock_embed, mock_rate_limit):
        self.mock_repo.filtered = []
        response = self.client.post("/ai/chat", json={"message": "hello"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.mock_repo.calls), 2, "expected floor query + unfiltered fallback")
        self.assertIsNotNone(self.mock_repo.calls[0]["min_similarity"])
        self.assertIsNone(self.mock_repo.calls[1]["min_similarity"])

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    @patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384])
    @patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="reformulated")
    @patch("app.api.routes.chat.llm_service.stream_rag_response", return_value=[])
    def test_chat_passes_requested_citation_cap(self, mock_stream, mock_reformulate, mock_embed, mock_rate_limit):
        self.client.post("/ai/chat", json={"message": "give me 9 movies"})
        self.assertEqual(mock_stream.call_args.kwargs.get("max_citations"), 9)

if __name__ == "__main__":
    unittest.main()
