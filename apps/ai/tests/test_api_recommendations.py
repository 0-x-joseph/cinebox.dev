import unittest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from app.main import app
from app.api.routes.recommendations import get_repository, get_recommender_service
from app.core.auth import get_current_user_id, create_internal_token
from app.core.config import get_settings


class MockCatalogRepository:
    def recommend_by_description(self, tmdb_id: int, content_type: str, limit: int = 10, offset: int = 0) -> list[dict]:
        if tmdb_id == 1 and content_type == "movie":
            return [{"tmdb_id": 2, "content_type": "movie", "title": "Movie 2", "score": 0.87, "reason": "similar plot themes"}]
        return []

    def recommend_by_cast(self, tmdb_id: int, content_type: str, limit: int = 10, offset: int = 0) -> list[dict]:
        if tmdb_id == 1 and content_type == "movie":
            return [{"tmdb_id": 3, "content_type": "movie", "title": "Movie 3", "score": 3.0, "reason": "shares cast or director"}]
        return []

    def recommend_by_covers(self, seeds: list[tuple[int, str]], limit: int = 10, offset: int = 0) -> list[dict]:
        if set(seeds).issubset({(1, "movie"), (2, "movie"), (3, "movie")}) and len(seeds) > 0:
            return [{"tmdb_id": 4, "content_type": "movie", "title": "Movie 4", "score": 0.95, "reason": "similar cover art style"}]
        return []

    def item_exists(self, tmdb_id: int, content_type: str) -> bool:
        return True

    def has_people(self, tmdb_id: int, content_type: str) -> bool:
        return True

    def has_poster_embedding(self, tmdb_id: int, content_type: str) -> bool:
        return True



class ApiRecommendationsTests(unittest.TestCase):
    def setUp(self):
        self.mock_repo = MockCatalogRepository()
        self.mock_recommender_service = MagicMock()
        app.dependency_overrides[get_repository] = lambda: self.mock_repo
        app.dependency_overrides[get_recommender_service] = lambda: self.mock_recommender_service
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


if __name__ == "__main__":
    unittest.main()
