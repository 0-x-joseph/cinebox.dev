import json
import unittest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from app.main import app
from app.api.routes.analytics import get_analytics_service
from app.services.analytics import AnalyticsService
from app.core.auth import create_internal_token
from app.core.config import Settings, get_settings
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

    def test_user_profile_analytics(self):
        self.mock_interaction_repo.get_user_activity_summary.return_value = {
            "total_events": 12,
            "unique_titles": 8,
            "total_views": 5,
            "total_likes": 3,
            "total_dislikes": 0,
            "total_ratings": 3,
            "total_watchlist": 1,
            "total_searches": 2,
            "total_watchlist_removed": 0,
            "average_rating": 8.5,
            "action_breakdown": {"view": 5, "like": 3, "rate": 3, "search_query": 2, "watchlist": 1},
        }
        self.mock_interaction_repo.get_user_genre_affinity.return_value = [
            {"genre_id": 878, "affinity_score": 7.5, "share_percentage": 60.0},
            {"genre_id": 18, "affinity_score": 5.0, "share_percentage": 40.0},
        ]
        self.mock_interaction_repo.get_user_rating_distribution.return_value = [
            {"rating_bucket": 9, "count": 2, "percentage": 66.7},
            {"rating_bucket": 8, "count": 1, "percentage": 33.3},
        ]
        self.mock_interaction_repo.get_user_decade_breakdown.return_value = [
            {"decade": "2020s", "count": 6, "percentage": 75.0},
            {"decade": "2010s", "count": 2, "percentage": 25.0},
        ]
        self.mock_interaction_repo.get_user_content_type_breakdown.return_value = {
            "total_items": 12,
            "movie": {"count": 9, "percentage": 75.0},
            "tv": {"count": 3, "percentage": 25.0},
            "preferred_type": "movie",
        }
        self.mock_interaction_repo.get_user_critic_divergence.return_value = {
            "rated_titles_count": 3,
            "user_average": 8.5,
            "catalog_average": 7.3,
            "divergence_delta": 1.2,
            "critic_persona": "Generous Enthusiast",
        }
        self.mock_interaction_repo.get_user_temporal_patterns.return_value = {
            "total_events": 12,
            "peak_time_of_day": "Prime-Time Viewer",
            "peak_day_of_week": "Friday",
            "time_of_day_breakdown": {
                "morning": {"count": 1, "percentage": 8.3},
                "afternoon": {"count": 3, "percentage": 25.0},
                "evening": {"count": 7, "percentage": 58.3},
                "night": {"count": 1, "percentage": 8.3},
            },
            "day_of_week_breakdown": {"Friday": 7, "Saturday": 5},
        }

        profile = self.service.get_user_profile_analytics("user-42")
        self.assertEqual(profile["user_id"], "user-42")
        self.assertEqual(profile["taste_persona"], "Sci-Fi Visionary")
        self.assertEqual(profile["top_genre"], "Science Fiction")
        self.assertEqual(len(profile["genre_affinity"]), 2)
        self.assertEqual(profile["genre_affinity"][0]["genre_name"], "Science Fiction")
        self.assertEqual(profile["activity_summary"]["total_events"], 12)
        self.assertEqual(profile["activity_summary"]["average_rating"], 8.5)
        self.assertEqual(len(profile["rating_distribution"]), 2)
        self.assertEqual(len(profile["decade_breakdown"]), 2)
        self.assertEqual(profile["critic_profile"]["divergence_delta"], 1.2)
        self.assertEqual(profile["critic_profile"]["critic_persona"], "Generous Enthusiast")
        self.assertEqual(profile["content_type_breakdown"]["preferred_type"], "movie")
        self.assertEqual(profile["temporal_patterns"]["peak_time_of_day"], "Prime-Time Viewer")
        self.assertEqual(profile["engagement_metrics"]["discovery_ratio"], 2.5)
        self.assertEqual(profile["engagement_metrics"]["sentiment_approval_rate"], 100.0)
        self.assertEqual(profile["engagement_metrics"]["rating_completion_rate"], 60.0)

    def test_user_profile_cold_start(self):
        self.mock_interaction_repo.get_user_activity_summary.return_value = {
            "total_events": 0,
            "unique_titles": 0,
            "total_views": 0,
            "total_likes": 0,
            "total_dislikes": 0,
            "total_ratings": 0,
            "total_watchlist": 0,
            "total_searches": 0,
            "total_watchlist_removed": 0,
            "average_rating": None,
            "action_breakdown": {},
        }
        self.mock_interaction_repo.get_user_genre_affinity.return_value = []
        self.mock_interaction_repo.get_user_rating_distribution.return_value = []
        self.mock_interaction_repo.get_user_decade_breakdown.return_value = []
        self.mock_interaction_repo.get_user_content_type_breakdown.return_value = {
            "total_items": 0,
            "movie": {"count": 0, "percentage": 0.0},
            "tv": {"count": 0, "percentage": 0.0},
            "preferred_type": None,
        }
        self.mock_interaction_repo.get_user_critic_divergence.return_value = {
            "rated_titles_count": 0,
            "user_average": None,
            "catalog_average": None,
            "divergence_delta": 0.0,
            "critic_persona": "Unrated Explorer",
        }
        self.mock_interaction_repo.get_user_temporal_patterns.return_value = {
            "total_events": 0,
            "peak_time_of_day": None,
            "peak_day_of_week": None,
            "time_of_day_breakdown": {
                "morning": {"count": 0, "percentage": 0.0},
                "afternoon": {"count": 0, "percentage": 0.0},
                "evening": {"count": 0, "percentage": 0.0},
                "night": {"count": 0, "percentage": 0.0},
            },
            "day_of_week_breakdown": {},
        }

        profile = self.service.get_user_profile_analytics("newbie")
        self.assertEqual(profile["user_id"], "newbie")
        self.assertEqual(profile["taste_persona"], "Curious Newcomer")
        self.assertIsNone(profile["top_genre"])
        self.assertEqual(profile["genre_affinity"], [])
        self.assertEqual(profile["activity_summary"]["total_events"], 0)
        self.assertIsNone(profile["critic_profile"]["user_average"])
        self.assertEqual(profile["critic_profile"]["critic_persona"], "Unrated Explorer")
        self.assertIsNone(profile["content_type_breakdown"]["preferred_type"])
        self.assertIsNone(profile["temporal_patterns"]["peak_time_of_day"])
        self.assertIsNone(profile["engagement_metrics"]["discovery_ratio"])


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

    def test_get_my_profile_analytics_success(self):
        settings = get_settings()
        token = create_internal_token(user_id="user-verified-777", secret=settings.ai_service_secret)
        self.mock_service.get_user_profile_analytics.return_value = {
            "user_id": "user-verified-777",
            "taste_persona": "Noir Investigator",
            "top_genre": "Crime",
            "critic_profile": {"divergence_delta": -0.5, "critic_persona": "Selective Critic"},
            "content_type_breakdown": {"preferred_type": "movie"},
            "temporal_patterns": {"peak_time_of_day": "Night Owl"},
            "engagement_metrics": {"discovery_ratio": 3.0},
            "activity_summary": {"total_events": 10},
            "genre_affinity": [{"genre_id": 80, "genre_name": "Crime", "share_percentage": 50.0}],
            "rating_distribution": [],
            "decade_breakdown": [],
            "generated_at": "2026-09-14T23:00:00Z",
        }

        res = self.client.get(
            "/ai/analytics/users/me",
            headers={"X-Internal-Auth": token},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["user_id"], "user-verified-777")
        self.assertEqual(data["taste_persona"], "Noir Investigator")
        self.assertEqual(data["critic_profile"]["critic_persona"], "Selective Critic")
        self.assertEqual(data["content_type_breakdown"]["preferred_type"], "movie")
        self.assertEqual(data["temporal_patterns"]["peak_time_of_day"], "Night Owl")
        self.assertEqual(data["engagement_metrics"]["discovery_ratio"], 3.0)
        self.mock_service.get_user_profile_analytics.assert_called_once_with(user_id="user-verified-777")

    def test_get_my_profile_analytics_unauthorized(self):
        res = self.client.get("/ai/analytics/users/me")
        self.assertEqual(res.status_code, 401)
        self.assertIn("Missing internal authentication token", res.json()["detail"])


if __name__ == "__main__":
    unittest.main()
