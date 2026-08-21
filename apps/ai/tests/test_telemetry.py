import unittest
from fastapi.testclient import TestClient

from app.main import app
from app.core.telemetry import TelemetryCollector, TelemetryEvent


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.collector = TelemetryCollector.get_instance()
        self.collector.clear()
        self.client = TestClient(app)

    def test_telemetry_captures_request_metrics(self):
        response = self.client.get("/?user_id=test-user-1")
        self.assertEqual(response.status_code, 200)

        events = self.collector.get_recent_events(10)
        self.assertGreaterEqual(len(events), 1)
        last_event = events[-1]
        self.assertEqual(last_event["method"], "GET")
        self.assertEqual(last_event["path"], "/")
        self.assertEqual(last_event["status_code"], 200)
        self.assertEqual(last_event["user_id"], "test-user-1")
        self.assertGreater(last_event["duration_ms"], 0.0)

        summary = self.collector.get_summary()
        self.assertGreaterEqual(summary["total_requests"], 1)
        self.assertIn("200", summary["status_codes"])
        self.assertIn("/", summary["route_counts"])


if __name__ == "__main__":
    unittest.main()
