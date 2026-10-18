import unittest
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.routes.recommendations import (
    get_jit_service,
    get_recommender_service,
    get_repository,
)
from app.core.auth import create_internal_token, get_current_user_id
from app.core.config import get_settings
from app.main import app


class MockCatalogRepository:
    def __init__(self):
        self.has_poster = True

    def recommend_by_description(self, tmdb_id: int, content_type: str, limit: int = 10, offset: int = 0) -> list[dict]:
        if tmdb_id == 1 and content_type == "movie":
            return [{"tmdb_id": 2, "content_type": "movie", "title": "Movie 2", "score": 0.87, "reason": "similar plot themes", "match_type": "similarity"}]
        return []

    def recommend_by_cast(self, tmdb_id: int, content_type: str, limit: int = 10, offset: int = 0) -> list[dict]:
        if tmdb_id == 1 and content_type == "movie":
            return [{"tmdb_id": 3, "content_type": "movie", "title": "Movie 3", "score": 3.0, "reason": "shares cast or director", "match_type": "cast"}]
        return []

    def recommend_by_covers(self, seeds: list[tuple[int, str]], limit: int = 10, offset: int = 0) -> list[dict]:
        if set(seeds).issubset({(1, "movie"), (2, "movie"), (3, "movie")}) and len(seeds) > 0:
            return [{"tmdb_id": 4, "content_type": "movie", "title": "Movie 4", "score": 0.95, "reason": "similar cover art style", "match_type": "cover"}]
        return []

    def item_exists(self, tmdb_id: int, content_type: str) -> bool:
        return True

    def has_people(self, tmdb_id: int, content_type: str) -> bool:
        return True

    def has_poster_embedding(self, tmdb_id: int, content_type: str) -> bool:
        return self.has_poster



class ApiRecommendationsTests(unittest.TestCase):
    def setUp(self):
        self.mock_repo = MockCatalogRepository()
        self.mock_recommender_service = MagicMock()
        self.mock_jit_service = MagicMock()
        self.mock_jit_service.vision_model_ready = True
        self.mock_jit_service._settings.jit_covers_budget_s = 1.5
        app.dependency_overrides[get_repository] = lambda: self.mock_repo
        app.dependency_overrides[get_recommender_service] = lambda: self.mock_recommender_service
        app.dependency_overrides[get_jit_service] = lambda: self.mock_jit_service
        app.dependency_overrides[get_current_user_id] = lambda: "user-123"
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_recommend_by_description(self):
        response = self.client.post("/ai/recommend/by-description", json={"tmdb_id": 1, "content_type": "movie"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "content-based")
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["tmdb_id"], 2)
        self.assertEqual(data["results"][0]["content_type"], "movie")

    def test_recommend_by_cast(self):
        response = self.client.post("/ai/recommend/by-cast", json={"tmdb_id": 1, "content_type": "movie"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "content-based")
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["tmdb_id"], 3)
        self.assertEqual(data["results"][0]["content_type"], "movie")

    def test_recommend_by_covers(self):
        response = self.client.post("/ai/recommend/by-covers", json={"items": [{"tmdb_id": 1, "content_type": "movie"}, {"tmdb_id": 2, "content_type": "movie"}, {"tmdb_id": 3, "content_type": "movie"}]})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "content-based")
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["tmdb_id"], 4)
        self.assertEqual(data["results"][0]["content_type"], "movie")

    def test_recommend_by_covers_single_seed(self):
        response = self.client.post("/ai/recommend/by-covers", json={"items": [{"tmdb_id": 1, "content_type": "movie"}]})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "content-based")
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["tmdb_id"], 4)

    def test_recommend_by_covers_two_seeds(self):
        response = self.client.post("/ai/recommend/by-covers", json={"items": [{"tmdb_id": 1, "content_type": "movie"}, {"tmdb_id": 2, "content_type": "movie"}]})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "content-based")
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["tmdb_id"], 4)

    def test_recommend_by_covers_wrong_length(self):
        # Empty list (0 items) fails
        response = self.client.post("/ai/recommend/by-covers", json={"items": []})
        self.assertEqual(response.status_code, 422)

        # More than 3 items (4 items) fails
        response = self.client.post("/ai/recommend/by-covers", json={"items": [
            {"tmdb_id": 1, "content_type": "movie"},
            {"tmdb_id": 2, "content_type": "movie"},
            {"tmdb_id": 3, "content_type": "movie"},
            {"tmdb_id": 4, "content_type": "movie"},
        ]})
        self.assertEqual(response.status_code, 422)

    def test_recommend_by_covers_rejects_duplicate_seeds(self):
        response = self.client.post(
            "/ai/recommend/by-covers",
            json={
                "items": [
                    {"tmdb_id": 1, "content_type": "movie"},
                    {"tmdb_id": 1, "content_type": "movie"},
                ]
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_recommendation_rejects_invalid_identifier(self):
        response = self.client.post(
            "/ai/recommend/by-description",
            json={"tmdb_id": 0, "content_type": "podcast"},
        )
        self.assertEqual(response.status_code, 422)

    def test_recommend_for_you(self):
        self.mock_recommender_service.recommend_for_you.return_value = {
            "results": [
                {
                    "tmdb_id": 500,
                    "content_type": "movie",
                    "title": "Inception",
                    "score": 0.92,
                    "reason": "Because you liked The Matrix",
                }
            ],
            "source": "hybrid",
        }
        response = self.client.get("/ai/recommend/for-you?limit=5&offset=0")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "hybrid")
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["tmdb_id"], 500)
        self.assertEqual(data["results"][0]["reason"], "Because you liked The Matrix")
        self.mock_recommender_service.recommend_for_you.assert_called_once_with(
            user_id="user-123", limit=5, offset=0
        )

    def test_recommend_for_you_unauthorized_fails_401(self):
        app.dependency_overrides.pop(get_current_user_id, None)
        response = self.client.get("/ai/recommend/for-you?limit=5&offset=0")
        self.assertEqual(response.status_code, 401)
        self.assertIn("Missing internal authentication token", response.json()["detail"])

    def test_recommend_for_you_with_valid_internal_token(self):
        app.dependency_overrides.pop(get_current_user_id, None)
        settings = get_settings()
        token = create_internal_token(user_id="verified-user-888", secret=settings.ai_service_secret)
        self.mock_recommender_service.recommend_for_you.return_value = {
            "results": [],
            "source": "hybrid",
        }
        response = self.client.get(
            "/ai/recommend/for-you?limit=5&offset=0",
            headers={"X-Internal-Auth": token},
        )
        self.assertEqual(response.status_code, 200)
        self.mock_recommender_service.recommend_for_you.assert_called_once_with(
            user_id="verified-user-888", limit=5, offset=0
        )


    def test_recommend_by_description_logs_match_types(self):
        with self.assertLogs("cinebox.api.recommendations", level="INFO") as captured:
            response = self.client.post(
                "/ai/recommend/by-description", json={"tmdb_id": 1, "content_type": "movie"}
            )
        self.assertEqual(response.status_code, 200)
        record = next(r for r in captured.records if r.getMessage() == "Recommendation served")
        extra = record.__dict__
        self.assertEqual(extra["recommend.method"], "description")
        self.assertEqual(extra["recommend.seed"], "movie:1")
        self.assertEqual(extra["recommend.match_types"], {"similarity": 1})

    def test_recommend_by_covers_logs_fallback_when_model_is_cold(self):
        """The whole point: a popularity fallback must be readable from the logs."""
        self.mock_repo.has_poster = False
        self.mock_jit_service.vision_model_ready = False

        with self.assertLogs("cinebox.api.recommendations", level="INFO") as captured:
            response = self.client.post(
                "/ai/recommend/by-covers",
                json={"items": [{"tmdb_id": 1, "content_type": "movie"}]},
            )
        self.assertEqual(response.status_code, 200)

        record = next(r for r in captured.records if r.getMessage() == "Recommendation served")
        extra = record.__dict__
        self.assertEqual(extra["recommend.method"], "covers")
        self.assertEqual(extra["recommend.seeds"], 1)
        self.assertEqual(extra["recommend.seeds_without_poster_embedding"], 1)
        self.assertTrue(extra["recommend.cold_model_bypass"])
        self.assertTrue(extra["recommend.background_scheduled"])
        self.assertEqual(extra["recommend.match_types"], {"cover": 1})

    def test_recommend_by_covers_reports_warm_model_with_embeddings_present(self):
        self.mock_repo.has_poster = True
        self.mock_jit_service.vision_model_ready = True

        with self.assertLogs("cinebox.api.recommendations", level="INFO") as captured:
            response = self.client.post(
                "/ai/recommend/by-covers",
                json={"items": [{"tmdb_id": 1, "content_type": "movie"}]},
            )
        self.assertEqual(response.status_code, 200)

        record = next(r for r in captured.records if r.getMessage() == "Recommendation served")
        extra = record.__dict__
        self.assertEqual(extra["recommend.seeds_without_poster_embedding"], 0)
        self.assertFalse(extra["recommend.cold_model_bypass"])

    def test_by_description_resolves_an_unknown_seed_first(self):
        """A film the catalog has never seen must be ingested before searching."""
        self.mock_repo.item_exists = lambda tmdb_id, content_type: False

        with self.assertLogs("cinebox.api.recommendations", level="INFO") as captured:
            response = self.client.post(
                "/ai/recommend/by-description",
                json={"tmdb_id": 777, "content_type": "movie"},
            )

        self.assertEqual(response.status_code, 200)
        self.mock_jit_service.ensure_item.assert_called_once_with(777, "movie")
        record = next(r for r in captured.records if r.getMessage() == "Recommendation served")
        self.assertEqual(record.__dict__["recommend.method"], "description")

    def test_by_description_skips_resolution_for_known_seeds(self):
        self.mock_repo.item_exists = lambda tmdb_id, content_type: True

        self.client.post(
            "/ai/recommend/by-description", json={"tmdb_id": 1, "content_type": "movie"}
        )

        self.mock_jit_service.ensure_item.assert_not_called()


if __name__ == "__main__":
    unittest.main()
