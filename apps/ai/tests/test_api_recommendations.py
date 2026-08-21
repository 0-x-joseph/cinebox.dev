import unittest
from fastapi.testclient import TestClient

from app.main import app
from app.api.routes.recommendations import get_repository
from app.repositories.catalog import CatalogRepository

class MockCatalogRepository:
    def recommend_by_description(self, tmdb_id: int, content_type: str, limit: int = 5) -> list[dict]:
        if tmdb_id == 1 and content_type == "movie":
            return [{"tmdb_id": 2, "title": "Movie 2", "score": 0.87, "reason": "similar plot themes and keywords"}]
        return []

    def recommend_by_cast(self, tmdb_id: int, content_type: str, limit: int = 5) -> list[dict]:
        if tmdb_id == 1 and content_type == "movie":
            return [{"tmdb_id": 3, "title": "Movie 3", "score": 3.0, "reason": "shares cast or director"}]
        return []

    def recommend_by_covers(self, seeds: list[tuple[int, str]], limit: int = 5, offset: int = 0) -> list[dict]:
        if set(seeds) == {(1, "movie"), (2, "movie"), (3, "movie")}:
            return [{"tmdb_id": 4, "title": "Movie 4", "score": 0.95, "reason": "similar cover art style"}]
        return []


def override_get_repository():
    return MockCatalogRepository()


class ApiRecommendationsTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_repository] = override_get_repository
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

    def test_recommend_by_cast(self):
        response = self.client.post("/ai/recommend/by-cast", json={"tmdb_id": 1, "content_type": "movie"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "content-based")
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["tmdb_id"], 3)

    def test_recommend_by_covers(self):
        response = self.client.post("/ai/recommend/by-covers", json={"items": [{"tmdb_id": 1, "content_type": "movie"}, {"tmdb_id": 2, "content_type": "movie"}, {"tmdb_id": 3, "content_type": "movie"}]})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "content-based")
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["tmdb_id"], 4)
        
    def test_recommend_by_covers_wrong_length(self):
        response = self.client.post("/ai/recommend/by-covers", json={"items": [{"tmdb_id": 1, "content_type": "movie"}, {"tmdb_id": 2, "content_type": "movie"}]})
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
