import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.main import app


class OpsHardeningTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    @patch("app.api.health.get_postgres_connection")
    @patch("app.api.health.RateLimiter")
    def test_health_healthy_when_all_dependencies_ok(self, mock_limiter_cls, mock_db_conn):
        # Mock database OK
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = (1,)
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_db_conn.return_value = mock_conn

        # Mock Redis OK
        mock_limiter = MagicMock()
        mock_limiter.ping.return_value = True
        mock_limiter_cls.return_value = mock_limiter

        response = self.client.get("/ai/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["dependencies"]["database"], "ok")
        self.assertEqual(data["dependencies"]["redis"], "ok")
        self.assertEqual(data["mode"], "normal")
        mock_conn.rollback.assert_called_once()

    @patch("app.api.health.get_postgres_connection")
    @patch("app.api.health.RateLimiter")
    def test_health_unhealthy_when_vector_extension_missing(self, mock_limiter_cls, mock_db_conn):
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = None
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_db_conn.return_value = mock_conn

        mock_limiter = MagicMock()
        mock_limiter.ping.return_value = True
        mock_limiter_cls.return_value = mock_limiter

        response = self.client.get("/ai/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["dependencies"]["database"], "vector_extension_missing")

    @patch("app.api.health.get_postgres_connection")
    @patch("app.api.health.RateLimiter")
    def test_health_unhealthy_when_catalog_is_empty(self, mock_limiter_cls, mock_db_conn):
        mock_cursor = MagicMock()
        mock_cursor.fetchone.side_effect = [(1,), (False,)]  # vector present, catalog empty
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_db_conn.return_value = mock_conn

        mock_limiter = MagicMock()
        mock_limiter.ping.return_value = True
        mock_limiter_cls.return_value = mock_limiter

        response = self.client.get("/ai/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["dependencies"]["catalog"], "empty")

    @patch("app.api.health.get_postgres_connection")
    @patch("app.api.health.RateLimiter")
    def test_health_degraded_when_redis_down(self, mock_limiter_cls, mock_db_conn):
        # Mock database OK
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = (1,)
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_db_conn.return_value = mock_conn

        # Mock Redis DOWN
        mock_limiter = MagicMock()
        mock_limiter.ping.return_value = False
        mock_limiter_cls.return_value = mock_limiter

        response = self.client.get("/ai/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "degraded")
        self.assertEqual(data["dependencies"]["database"], "ok")
        self.assertEqual(data["dependencies"]["redis"], "unreachable")
        self.assertEqual(data["mode"], "rate_limiting_bypassed")

    @patch("app.api.health.get_postgres_connection")
    def test_health_503_unhealthy_when_database_down(self, mock_db_conn):
        # Mock database failure
        mock_db_conn.side_effect = Exception("Connection refused to database")

        response = self.client.get("/ai/health")
        self.assertEqual(response.status_code, 503)
        data = response.json()
        self.assertEqual(data["detail"]["status"], "unhealthy")
        self.assertIn("Connection refused", data["detail"]["dependencies"]["database"])

    def test_health_live_endpoint(self):
        response = self.client.get("/health/live")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
