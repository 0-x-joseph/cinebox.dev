import json
import logging
import os
import shutil
import tempfile
import unittest
from fastapi.testclient import TestClient

from app.core.logging import setup_logging
from app.core.telemetry import TelemetryCollector, TelemetryMiddleware, SLOW_REQUEST_THRESHOLD_MS
from app.main import app


class LoggingTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.log_file = os.path.join(self.test_dir, "test_ai.log")
        setup_logging(log_level="DEBUG", log_file=self.log_file, force=True)
        self.collector = TelemetryCollector.get_instance()
        self.collector.clear()
        self.client = TestClient(app)

    def tearDown(self):
        root_logger = logging.getLogger()
        for h in list(root_logger.handlers):
            if isinstance(h, logging.FileHandler):
                h.close()
                root_logger.removeHandler(h)
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def _read_log_lines(self) -> list[dict]:
        if not os.path.exists(self.log_file):
            return []
        lines = []
        with open(self.log_file, "r", encoding="utf-8") as f:
            for raw_line in f:
                raw_line = raw_line.strip()
                if raw_line:
                    try:
                        lines.append(json.loads(raw_line))
                    except json.JSONDecodeError:
                        pass
        return lines

    def test_setup_logging_creates_valid_json_entries(self):
        logger = logging.getLogger("cinesphere.test")
        extra_data = {
            "method": "POST",
            "path": "/ai/test-endpoint",
            "status_code": 201,
            "duration_ms": 42.5,
            "user_id": "test-user-42",
            "request_id": "req-12345",
        }
        logger.info("Test structured message", extra=extra_data)

        # Flush handlers
        for h in logging.getLogger().handlers:
            h.flush()

        lines = self._read_log_lines()
        matching = [l for l in lines if l.get("log.logger") == "cinesphere.test"]
        self.assertGreaterEqual(len(matching), 1)
        entry = matching[-1]

        # DevOps ECS Schema validations
        self.assertEqual(entry["log.level"], "INFO")
        self.assertEqual(entry["service.name"], "ai")
        self.assertEqual(entry["log.logger"], "cinesphere.test")
        self.assertEqual(entry["message"], "Test structured message")
        self.assertEqual(entry["request.id"], "req-12345")
        self.assertEqual(entry["event.dataset"], "ai.application")
        self.assertRegex(entry["@timestamp"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")

        # Additional telemetry fields preserved
        self.assertEqual(entry["method"], "POST")
        self.assertEqual(entry["path"], "/ai/test-endpoint")
        self.assertEqual(entry["status_code"], 201)
        self.assertEqual(entry["duration_ms"], 42.5)
        self.assertEqual(entry["user_id"], "test-user-42")

        # Deprecated / renamed fields cleaned up
        self.assertNotIn("asctime", entry)
        self.assertNotIn("levelname", entry)
        self.assertNotIn("name", entry)
        self.assertNotIn("request_id", entry)

    def test_non_http_system_log_includes_ecs_defaults(self):
        logger = logging.getLogger("cinesphere.api")
        logger.info("Database schema initialized and verified.")

        for h in logging.getLogger().handlers:
            h.flush()

        lines = self._read_log_lines()
        matching = [
            l for l in lines
            if l.get("log.logger") == "cinesphere.api"
            and l.get("message") == "Database schema initialized and verified."
        ]
        self.assertGreaterEqual(len(matching), 1)
        entry = matching[-1]

        self.assertEqual(entry["log.level"], "INFO")
        self.assertEqual(entry["service.name"], "ai")
        self.assertEqual(entry["log.logger"], "cinesphere.api")
        self.assertEqual(entry["message"], "Database schema initialized and verified.")
        self.assertEqual(entry["event.dataset"], "ai.application")
        self.assertTrue(entry.get("request.id"))
        self.assertRegex(entry["@timestamp"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")

    def test_health_check_probes_are_suppressed_from_logs_but_recorded_in_telemetry(self):
        # Request health probes
        live_resp = self.client.get("/health/live")
        self.assertEqual(live_resp.status_code, 200)

        ai_health_resp = self.client.get("/ai/health")
        self.assertEqual(ai_health_resp.status_code, 200)

        # Flush handlers
        for h in logging.getLogger().handlers:
            h.flush()

        # Telemetry collector SHOULD have recorded the events
        recent = self.collector.get_recent_events(10)
        paths = [e["path"] for e in recent]
        self.assertIn("/health/live", paths)
        self.assertIn("/ai/health", paths)

        # Log file should NOT contain any cinesphere.telemetry lines for health checks
        lines = self._read_log_lines()
        telemetry_lines = [l for l in lines if l.get("log.logger") == "cinesphere.telemetry"]
        telemetry_paths = [l.get("path") for l in telemetry_lines]
        self.assertNotIn("/health/live", telemetry_paths)
        self.assertNotIn("/ai/health", telemetry_paths)

    def test_standard_requests_are_logged_to_file(self):
        response = self.client.get("/?user_id=verified-user-1")
        self.assertEqual(response.status_code, 200)

        for h in logging.getLogger().handlers:
            h.flush()

        lines = self._read_log_lines()
        matching = [
            l for l in lines
            if l.get("log.logger") == "cinesphere.telemetry" and l.get("path") == "/"
        ]
        self.assertGreaterEqual(len(matching), 1)
        entry = matching[-1]
        self.assertEqual(entry["method"], "GET")
        self.assertEqual(entry["path"], "/")
        self.assertEqual(entry["status_code"], 200)
        self.assertEqual(entry["user_id"], "verified-user-1")
        self.assertEqual(entry["log.level"], "INFO")
        self.assertEqual(entry["service.name"], "ai")
        self.assertEqual(entry["log.logger"], "cinesphere.telemetry")
        self.assertEqual(entry["event.dataset"], "ai.application")
        self.assertTrue(entry.get("request.id"))
        self.assertIn("AI Request:", entry["message"])

    def test_slow_request_logged_as_warning(self):
        logger = logging.getLogger("cinesphere.telemetry")
        log_extra = {
            "method": "POST",
            "path": "/ai/recommend/by-description",
            "status_code": 200,
            "duration_ms": 1500.0,
            "user_id": "test-user",
            "request_id": "req-slow-1",
        }
        logger.warning(
            "Slow AI Request: method=POST path=/ai/recommend/by-description status=200 duration_ms=1500.0 user_id=test-user req_id=req-slow-1",
            extra=log_extra,
        )

        for h in logging.getLogger().handlers:
            h.flush()

        lines = self._read_log_lines()
        slow_lines = [l for l in lines if l.get("request.id") == "req-slow-1"]
        self.assertEqual(len(slow_lines), 1)
        self.assertEqual(slow_lines[0]["log.level"], "WARNING")
        self.assertEqual(slow_lines[0]["duration_ms"], 1500.0)
        self.assertIn("Slow AI Request:", slow_lines[0]["message"])


if __name__ == "__main__":
    unittest.main()
