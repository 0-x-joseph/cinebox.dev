import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.routes.chat import (
    detect_media_intent,
    get_conversation_repository,
    partition_by_intent,
    resolve_citation_cap,
    retrieval_floor_ladder,
)
from app.api.routes.recommendations import get_repository
from app.core.auth import create_internal_token, get_current_user_id
from app.core.config import get_settings
from app.main import app


class MockCatalogRepository:
    """Configurable pool sizes so the floor ladder and type filter can be exercised."""

    def __init__(self):
        self.filtered_count = 30        # rows when a similarity floor is set
        self.unfiltered_count = 30      # rows when no floor and no type filter
        self.type_filtered_count = 30   # rows when a content_type filter is applied
        self.calls: list[dict] = []

    def search_by_text(self, query_embedding, limit, min_similarity=None, content_type=None):
        self.calls.append(
            {"limit": limit, "min_similarity": min_similarity, "content_type": content_type}
        )
        if content_type is not None:
            count = self.type_filtered_count
        elif min_similarity is not None:
            count = self.filtered_count
        else:
            count = self.unfiltered_count
        return [
            {
                "tmdb_id": i,
                "content_type": content_type or "movie",
                "title": f"T{i}",
                "text_document": "x",
                "score": round(0.9 - i * 0.01, 3),
            }
            for i in range(count)
        ]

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

    def test_media_intent_detection(self):
        self.assertIsNone(detect_media_intent("what should I watch tonight?"))
        self.assertIsNone(detect_media_intent("a movie or a show, surprise me"))
        self.assertEqual(detect_media_intent("movies like Inception"), "movie")
        self.assertEqual(detect_media_intent("TV shows like The 100"), "tv")
        self.assertEqual(detect_media_intent("a movie night with friends"), "movie")

    def test_floor_ladder_is_strictest_first_and_ends_unfiltered(self):
        self.assertEqual(retrieval_floor_ladder(0.40), [0.45, 0.40, 0.35, None])
        self.assertEqual(retrieval_floor_ladder(0.55), [0.55, 0.45, 0.40, 0.35, None])

    def test_partition_by_intent_floats_requested_type(self):
        candidates = [
            {"tmdb_id": 1, "content_type": "tv"},
            {"tmdb_id": 2, "content_type": "movie"},
            {"tmdb_id": 3, "content_type": "movie"},
        ]
        ordered = partition_by_intent(candidates, "movie", 3)
        self.assertEqual([c["tmdb_id"] for c in ordered], [2, 3, 1])

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    @patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384])
    @patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="reformulated")
    @patch("app.api.routes.chat.llm_service.stream_rag_response", return_value=[])
    def test_chat_starts_at_the_strictest_floor(self, mock_stream, mock_reformulate, mock_embed, mock_rate_limit):
        settings = get_settings()
        response = self.client.post("/ai/chat", json={"message": "hello"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.mock_repo.calls), 1)
        self.assertEqual(self.mock_repo.calls[0]["limit"], settings.chat_top_k)
        self.assertEqual(self.mock_repo.calls[0]["min_similarity"], 0.45)
        self.assertIsNone(self.mock_repo.calls[0]["content_type"])

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    @patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384])
    @patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="reformulated")
    @patch("app.api.routes.chat.llm_service.stream_rag_response", return_value=[])
    def test_floor_ladder_relaxes_until_pool_is_big_enough(self, mock_stream, mock_reformulate, mock_embed, mock_rate_limit):
        self.mock_repo.filtered_count = 3  # below min_pool at every floor
        self.client.post("/ai/chat", json={"message": "hello"})
        floors = [call["min_similarity"] for call in self.mock_repo.calls]
        self.assertEqual(floors, [0.45, 0.40, 0.35, None])

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    @patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384])
    @patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="reformulated")
    @patch("app.api.routes.chat.llm_service.stream_rag_response", return_value=[])
    def test_chat_filters_by_detected_media_intent(self, mock_stream, mock_reformulate, mock_embed, mock_rate_limit):
        self.client.post("/ai/chat", json={"message": "movies like Inception"})
        self.assertEqual(self.mock_repo.calls[0]["content_type"], "movie")

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    @patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384])
    @patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="reformulated")
    @patch("app.api.routes.chat.llm_service.stream_rag_response", return_value=[])
    def test_chat_falls_back_to_mixed_when_requested_type_is_too_rare(self, mock_stream, mock_reformulate, mock_embed, mock_rate_limit):
        self.mock_repo.type_filtered_count = 2
        self.client.post("/ai/chat", json={"message": "TV shows like The 100"})
        self.assertEqual(self.mock_repo.calls[0]["content_type"], "tv")
        self.assertIsNone(self.mock_repo.calls[-1]["content_type"], "expected a mixed fallback search")

    @patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True)
    @patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384])
    @patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="reformulated")
    @patch("app.api.routes.chat.llm_service.stream_rag_response", return_value=[])
    def test_chat_passes_requested_citation_cap(self, mock_stream, mock_reformulate, mock_embed, mock_rate_limit):
        self.client.post("/ai/chat", json={"message": "give me 9 movies"})
        self.assertEqual(mock_stream.call_args.kwargs.get("max_citations"), 9)

    def test_chat_logs_retrieval_decisions(self):
        with self.assertLogs("cinebox.api.chat", level="INFO") as captured:
            with patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True), \
                 patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384]), \
                 patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="expanded query"), \
                 patch("app.api.routes.chat.llm_service.stream_rag_response", return_value=[]):
                response = self.client.post("/ai/chat", json={"message": "movies like Inception"})
        self.assertEqual(response.status_code, 200)

        record = next(r for r in captured.records if r.getMessage() == "Chat retrieval resolved")
        extra = record.__dict__
        self.assertEqual(extra["retrieval.k"], 30)
        self.assertEqual(extra["retrieval.floor_used"], 0.45)
        self.assertEqual(extra["retrieval.pool_before"], 30)
        self.assertEqual(extra["retrieval.pool_after"], 30)
        self.assertEqual(extra["retrieval.media_intent"], "movie")
        self.assertFalse(extra["retrieval.fallback_used"])
        self.assertEqual(extra["chat.expansion.length"], len("expanded query"))
        self.assertEqual(extra["chat.expansion.preview"], "expanded query")
        self.assertEqual(extra["chat.message.length"], len("movies like Inception"))

    def test_chat_logs_citations_after_streaming(self):
        cited = [
            {"tmdb_id": 27205, "content_type": "movie", "title": "Inception"},
            {"tmdb_id": 693134, "content_type": "movie", "title": "Dune: Part Two"},
        ]

        def fake_stream(query, context, history=None, **kwargs):
            yield {"event": "sources", "data": json.dumps(cited)}
            yield {"event": "message", "data": json.dumps({"token": "Hello"})}

        with self.assertLogs("cinebox.api.chat", level="INFO") as captured:
            with patch("app.api.routes.chat.rate_limiter.check_rate_limit", return_value=True), \
                 patch("app.api.routes.chat.embedder.generate_text_embeddings", return_value=[[0.1] * 384]), \
                 patch("app.api.routes.chat.llm_service.prepare_search_expansion", return_value="q"), \
                 patch("app.api.routes.chat.llm_service.stream_rag_response", side_effect=fake_stream):
                response = self.client.post("/ai/chat", json={"message": "hello"})
        self.assertEqual(response.status_code, 200)

        record = next(r for r in captured.records if r.getMessage() == "Chat response completed")
        extra = record.__dict__
        self.assertEqual(extra["chat.citations.count"], 2)
        self.assertEqual(extra["chat.citations.ids"], ["movie:27205", "movie:693134"])
        self.assertEqual(extra["chat.response.length"], len("Hello"))

if __name__ == "__main__":
    unittest.main()
