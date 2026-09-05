import json
import unittest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from app.main import app
from app.api.routes.analytics import get_analytics_service
from app.services.analytics import AnalyticsService
from app.core.config import Settings
from app.core.telemetry import TelemetryCollector, TelemetryEvent


class AnalyticsServiceTests(unittest.TestCase):
    def setUp(self):
        self.mock_catalog_repo = MagicMock()
        self.mock_interaction_repo = MagicMock()
        self.settings = Settings()
        self.service = AnalyticsService(
            catalog_repo=self.mock_catalog_repo,
            interaction_repo=self.mock_interaction_repo,
            settings=self.settings,
        )
        self.telemetry = TelemetryCollector.get_instance()
        self.telemetry.clear()

    def test_catalog_analytics_delegation(self):
        self.mock_catalog_repo.get_catalog_analytics.return_value = {
            "summary": {"total_items": 10, "movie_count": 8, "tv_count": 2},
            "genre_distribution": [{"genre_id": 28, "genre_name": "Action", "count": 5, "avg_rating": 8.0}],
            "release_year_trends": [{"year": 2020, "count": 4, "avg_rating": 7.5, "avg_popularity": 50.0}],
            "popularity_leaders": [],
            "metadata": {"data_source": "tmdb_catalog_batch"},
        }
        res = self.service.get_catalog_analytics(content_type="movie", start_year=2000)
        self.assertEqual(res["summary"]["total_items"], 10)
        self.mock_catalog_repo.get_catalog_analytics.assert_called_once_with(
            content_type="movie", start_year=2000, end_year=None, min_votes=0
        )

    def test_catalog_export_json_and_csv(self):
        self.mock_catalog_repo.get_catalog_analytics.return_value = {
            "summary": {"total_items": 1},
            "genre_distribution": [{"genre_id": 28, "genre_name": "Action", "count": 1, "avg_rating": 8.0}],
            "release_year_trends": [{"year": 2022, "count": 1, "avg_rating": 8.0, "avg_popularity": 100.0}],
            "popularity_leaders": [{"tmdb_id": 10, "content_type": "movie", "title": "Top Movie", "popularity": 100.0, "vote_average": 8.0, "vote_count": 500, "release_date": "2022-01-01"}],
            "metadata": {"data_source": "tmdb_catalog_batch"},
        }
        # JSON export
        content_json, mime_json = self.service.export_catalog_analytics(format="json")
        self.assertEqual(mime_json, "application/json")
        self.assertIn("Top Movie", content_json)

        # CSV export
        content_csv, mime_csv = self.service.export_catalog_analytics(format="csv")
        self.assertEqual(mime_csv, "text/csv")
        self.assertIn("--- CATALOG SUMMARY ---", content_csv)
        self.assertIn("--- GENRE DISTRIBUTION ---", content_csv)
        self.assertIn("Action", content_csv)
        self.assertIn("Top Movie", content_csv)

    def test_operational_analytics_with_rate_limit_fail_open(self):
        # Record some telemetry
        self.telemetry.record(
            TelemetryEvent(
                request_id="req-1",
                timestamp="2026-08-21T15:00:00Z",
                method="GET",
                path="/ai/recommend/for-you",
                status_code=200,
                duration_ms=45.2,
                user_id="u1",
            )
        )
        # Simulate rate limit bypass
        self.telemetry.record_rate_limit_bypass()

        self.mock_interaction_repo.get_platform_stats.return_value = {
            "total_positive_interactions": 15,
            "distinct_active_users": 4,
        }
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            {"action": "like", "count": 8},
            {"action": "dislike", "count": 2},
            {"action": "watchlist", "count": 5},
        ]
        self.mock_interaction_repo._connection.execute.return_value = mock_cursor

        ops = self.service.get_operational_analytics()
        self.assertEqual(ops["telemetry"]["total_requests"], 1)
        self.assertEqual(ops["rate_limiting"]["bypassed_requests_count"], 1)
        self.assertEqual(ops["interactions"]["action_breakdown"]["like"], 8)
        self.assertEqual(ops["interactions"]["action_breakdown"]["dislike"], 2)


class ApiAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.mock_service = MagicMock()
        app.dependency_overrides[get_analytics_service] = lambda: self.mock_service
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_get_catalog_endpoint(self):
        self.mock_service.get_catalog_analytics.return_value = {
            "summary": {"total_items": 100},
            "genre_distribution": [],
        }
        res = self.client.get("/ai/analytics/catalog?content_type=movie&start_year=2010")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["summary"]["total_items"], 100)

    def test_export_catalog_endpoint(self):
        self.mock_service.export_catalog_analytics.return_value = ("Metric,Value\nTotal,100", "text/csv")
        res = self.client.get("/ai/analytics/catalog/export?format=csv")
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/csv", res.headers["content-type"])
        self.assertIn("catalog_analytics.csv", res.headers["content-disposition"])

    def test_get_operations_endpoint(self):
        self.mock_service.get_operational_analytics.return_value = {
            "telemetry": {"total_requests": 250},
            "rate_limiting": {"status": "active", "bypassed_requests_count": 0},
            "interactions": {"total_interactions": 80},
        }
        res = self.client.get("/ai/analytics/operations")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["telemetry"]["total_requests"], 250)
        self.assertEqual(res.json()["rate_limiting"]["status"], "active")

    def test_get_overview_endpoint(self):
        self.mock_service.get_overview.return_value = {
            "catalog_summary": {"total_items": 500},
            "operational_summary": {"total_requests": 1200},
        }
        res = self.client.get("/ai/analytics/overview")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["catalog_summary"]["total_items"], 500)


if __name__ == "__main__":
    unittest.main()
