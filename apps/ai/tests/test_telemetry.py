import unittest

from fastapi.testclient import TestClient

from app.core.telemetry import TelemetryCollector
from app.main import app


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.collector = TelemetryCollector.get_instance()
        self.collector.clear()
        self.client = TestClient(app)

    def test_telemetry_captures_request_metrics(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)

        events = self.collector.get_recent_events(10)
        self.assertGreaterEqual(len(events), 1)
        last_event = events[-1]
        self.assertEqual(last_event["method"], "GET")
        self.assertEqual(last_event["path"], "/")
        self.assertEqual(last_event["status_code"], 200)
        self.assertIsNone(
            last_event["user_id"], "an unverified request must carry no user attribution"
        )
        self.assertGreater(last_event["duration_ms"], 0.0)

        summary = self.collector.get_summary()
        self.assertGreaterEqual(summary["total_requests"], 1)
        self.assertIn("200", summary["status_codes"])
        self.assertIn("/", summary["route_counts"])

    def test_unverified_user_id_sources_are_not_attributed(self):
        """Query parameters and request bodies are not authentication, so they are not logged."""
        self.client.get("/?user_id=query-param-user")
        self.client.post(
            "/ai/data/import?format=json",
            json={"user_id": "post-body-user", "interactions": []},
        )

        events = self.collector.get_recent_events(10)
        query_event = [e for e in events if e["path"] == "/"][-1]
        post_event = [e for e in events if e["path"] == "/ai/data/import"][-1]
        self.assertIsNone(query_event["user_id"], "query-param user_id must not be trusted")
        self.assertIsNone(post_event["user_id"], "body user_id must not be trusted")
        self.assertEqual(post_event["method"], "POST")

    def test_telemetry_captures_user_id_from_internal_auth_token(self):
        from app.core.auth import create_internal_token
        from app.core.config import get_settings

        token = create_internal_token(user_id="jwt-telemetry-user", secret=get_settings().ai_service_secret)
        response = self.client.get("/", headers={"X-Internal-Auth": token})
        self.assertEqual(response.status_code, 200)

        events = self.collector.get_recent_events(5)
        last_event = events[-1]
        self.assertEqual(last_event["user_id"], "jwt-telemetry-user")

    def test_metrics_are_exposed_without_telemetry_noise(self):
        response = self.client.get("/metrics")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response.headers["content-type"])
        self.assertIn("ai_http_requests_total", response.text)
        self.assertEqual(self.collector.get_summary()["total_requests"], 0)


if __name__ == "__main__":
    unittest.main()
