import unittest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from app.main import app
from app.api.routes.interactions import get_interaction_repository


class ApiInteractionsTests(unittest.TestCase):
    def setUp(self):
        self.mock_repo = MagicMock()
        app.dependency_overrides[get_interaction_repository] = lambda: self.mock_repo
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_record_interaction_success(self):
        self.mock_repo.record_interaction.return_value = 42

        payload = {
            "user_id": "user-123",
            "tmdb_id": 550,
            "content_type": "movie",
            "action": "like",
        }
        response = self.client.post("/ai/interactions", json=payload)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["interaction_id"], 42)
        self.mock_repo.record_interaction.assert_called_once_with(
            user_id="user-123",
            tmdb_id=550,
            content_type="movie",
            action="like",
            rating_value=None,
        )

    def test_record_interaction_with_rating(self):
        self.mock_repo.record_interaction.return_value = 43

        payload = {
            "user_id": "user-123",
            "tmdb_id": 1399,
            "content_type": "tv",
            "action": "rate",
            "rating_value": 9.5,
        }
        response = self.client.post("/ai/interactions", json=payload)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["interaction_id"], 43)
        self.mock_repo.record_interaction.assert_called_once_with(
            user_id="user-123",
            tmdb_id=1399,
            content_type="tv",
            action="rate",
            rating_value=9.5,
        )

    def test_record_interaction_invalid_action(self):
        payload = {
            "user_id": "user-123",
            "tmdb_id": 550,
            "content_type": "movie",
            "action": "invalid_action",
        }
        response = self.client.post("/ai/interactions", json=payload)
        self.assertEqual(response.status_code, 422)

    def test_rate_requires_rating_value(self):
        response = self.client.post(
            "/ai/interactions",
            json={
                "user_id": "user-123",
                "tmdb_id": 550,
                "content_type": "movie",
                "action": "rate",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_non_rate_rejects_rating_value(self):
        response = self.client.post(
            "/ai/interactions",
            json={
                "user_id": "user-123",
                "tmdb_id": 550,
                "content_type": "movie",
                "action": "like",
                "rating_value": 8.0,
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_invalid_content_type_is_rejected(self):
        response = self.client.post(
            "/ai/interactions",
            json={
                "user_id": "user-123",
                "tmdb_id": 550,
                "content_type": "podcast",
                "action": "like",
            },
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
