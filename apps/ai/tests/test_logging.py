import asyncio
import json
import logging
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import (
    ECSFormatter,
    bind_request_context,
    reset_request_context,
    setup_logging,
)
from app.core.telemetry import (
    TelemetryCollector,
    TelemetryMiddleware,
)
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
        logger = logging.getLogger("cinebox.test")
        extra_data = {
            "http.request.method": "POST",
            "url.path": "/ai/test-endpoint",
            "http.response.status_code": 201,
            "event.duration": 42500000,
            "user.id": "test-user-42",
            "http.request.id": "req-12345",
        }
        logger.info("Test structured message", extra=extra_data)

        # Flush handlers
        for h in logging.getLogger().handlers:
            h.flush()

        lines = self._read_log_lines()
        matching = [l for l in lines if l.get("log", {}).get("logger") == "cinebox.test"]
        self.assertGreaterEqual(len(matching), 1)
        entry = matching[-1]

        # DevOps ECS Schema validations
        self.assertEqual(entry["log"]["level"], "info")
        self.assertEqual(entry["service"]["name"], "ai")
        self.assertEqual(entry["service"]["environment"], os.getenv("ENVIRONMENT", "development"))
        self.assertTrue(entry["host"]["name"])
        self.assertEqual(entry["log"]["logger"], "cinebox.test")
        self.assertEqual(entry["message"], "Test structured message")
        self.assertEqual(entry["http"]["request"]["id"], "req-12345")
        self.assertEqual(entry["event"]["dataset"], "ai.application")
        self.assertRegex(entry["@timestamp"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")

        # Access fields use the backend's ECS names
        self.assertEqual(entry["http"]["request"]["method"], "POST")
        self.assertEqual(entry["url"]["path"], "/ai/test-endpoint")
        self.assertEqual(entry["http"]["response"]["status_code"], 201)
        self.assertEqual(entry["event"]["duration"], 42500000)
        self.assertEqual(entry["user"]["id"], "test-user-42")

        # Deprecated / renamed fields cleaned up
        self.assertNotIn("asctime", entry)
        self.assertNotIn("levelname", entry)
        self.assertNotIn("name", entry)
        self.assertNotIn("request_id", entry)
        self.assertNotIn("request.id", entry)
        self.assertNotIn("method", entry)
        self.assertNotIn("path", entry)
        self.assertNotIn("status_code", entry)
        self.assertNotIn("duration_ms", entry)
        for flat in ("log.level", "log.logger", "service.name", "event.dataset"):
            self.assertNotIn(flat, entry, f"flat ECS key {flat!r} must not be emitted")
        self.assertIn("ecs.version", entry)
        self.assertIn("process", entry)
        self.assertIn("origin", entry["log"])

    def test_console_handler_emits_ecs_json_to_stdout(self):
        handler = next(
            h
            for h in logging.getLogger().handlers
            if isinstance(h, logging.StreamHandler)
            and not isinstance(h, logging.FileHandler)
        )
        self.assertIs(handler.stream, sys.stdout)
        self.assertIsInstance(handler.formatter, ECSFormatter)

        record = logging.LogRecord(
            "cinebox.console", logging.INFO, __file__, 1, "console line", None, None
        )
        line = handler.formatter.format(record)
        self.assertTrue(line.startswith('{"@timestamp":"'))
        self.assertEqual(json.loads(line)["log"]["level"], "info")

    def test_non_http_system_log_includes_ecs_defaults(self):
        logger = logging.getLogger("cinebox.api")
        logger.info("Database schema initialized and verified.")

        for h in logging.getLogger().handlers:
            h.flush()

        lines = self._read_log_lines()
        matching = [
            l for l in lines
            if l.get("log", {}).get("logger") == "cinebox.api"
            and l.get("message") == "Database schema initialized and verified."
        ]
        self.assertGreaterEqual(len(matching), 1)
        entry = matching[-1]

        self.assertEqual(entry["log"]["level"], "info")
        self.assertEqual(entry["service"]["name"], "ai")
        self.assertEqual(entry["log"]["logger"], "cinebox.api")
        self.assertEqual(entry["message"], "Database schema initialized and verified.")
        self.assertEqual(entry["event"]["dataset"], "ai.application")
        self.assertIn("ecs.version", entry)
        self.assertIsInstance(entry["process"]["pid"], int)
        self.assertNotIn("http", entry, "no request context outside a request")
        self.assertRegex(entry["@timestamp"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")

    def test_health_check_probes_are_suppressed_from_logs_but_recorded_in_telemetry(self):
        # Request health probes
        live_resp = self.client.get("/health/live")
        self.assertEqual(live_resp.status_code, 200)

        ready_resp = self.client.get("/health/ready")
        self.assertIn(ready_resp.status_code, (200, 503))

        ai_health_resp = self.client.get("/ai/health")
        self.assertIn(ai_health_resp.status_code, (200, 503))

        # Flush handlers
        for h in logging.getLogger().handlers:
            h.flush()

        # Telemetry collector SHOULD have recorded the events
        recent = self.collector.get_recent_events(10)
        paths = [e["path"] for e in recent]
        self.assertIn("/health/live", paths)
        self.assertIn("/health/ready", paths)
        self.assertIn("/ai/health", paths)

        # Log file should NOT contain any cinebox.telemetry lines for health checks
        lines = self._read_log_lines()
        telemetry_lines = [l for l in lines if l.get("log", {}).get("logger") == "cinebox.telemetry"]
        telemetry_paths = [l.get("url", {}).get("path") for l in telemetry_lines]
        self.assertNotIn("/health/live", telemetry_paths)
        self.assertNotIn("/health/ready", telemetry_paths)
        self.assertNotIn("/ai/health", telemetry_paths)

    def test_standard_requests_are_logged_to_file(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)

        for h in logging.getLogger().handlers:
            h.flush()

        lines = self._read_log_lines()
        matching = [
            l for l in lines
            if l.get("log", {}).get("logger") == "cinebox.telemetry" and l.get("url", {}).get("path") == "/"
        ]
        self.assertGreaterEqual(len(matching), 1)
        entry = matching[-1]
        self.assertEqual(entry["http"]["request"]["method"], "GET")
        self.assertEqual(entry["url"]["path"], "/")
        self.assertEqual(entry["http"]["response"]["status_code"], 200)
        self.assertGreaterEqual(entry["event"]["duration"], 0)
        self.assertEqual(entry["log"]["level"], "info")
        self.assertEqual(entry["service"]["name"], "ai")
        self.assertEqual(entry["log"]["logger"], "cinebox.telemetry")
        self.assertEqual(entry["event"]["dataset"], "ai.application")
        self.assertTrue(entry.get("http", {}).get("request", {}).get("id"))
        self.assertEqual(entry["message"], "AI Request Completed")
        self.assertEqual(entry["event"]["kind"], "event")
        self.assertEqual(entry["event"]["category"], ["web"])
        self.assertEqual(entry["event"]["type"], ["access"])
        self.assertEqual(entry["event"]["outcome"], "success")
        self.assertNotIn("user", entry, "no token presented -> no user attribution")

    def test_unverified_user_id_is_not_logged_as_user_id(self):
        """A query-param user_id must never appear as the ECS user.id field."""
        response = self.client.get("/?user_id=spoofed-user")
        self.assertEqual(response.status_code, 200)

        for h in logging.getLogger().handlers:
            h.flush()

        matching = [
            l for l in self._read_log_lines()
            if l.get("log", {}).get("logger") == "cinebox.telemetry" and l.get("url", {}).get("path") == "/"
        ]
        self.assertGreaterEqual(len(matching), 1)
        entry = matching[-1]
        # The value may legitimately appear inside the logged URL query, but it must
        # never be promoted to the ECS user.id field.
        self.assertNotIn("user", entry)
        self.assertNotEqual(entry.get("user", {}).get("id"), "spoofed-user")

    def test_verified_token_is_logged_as_user_id(self):
        from app.core.auth import create_internal_token
        from app.core.config import get_settings

        token = create_internal_token(
            user_id="verified-user-1", secret=get_settings().ai_service_secret
        )
        response = self.client.get("/", headers={"X-Internal-Auth": token})
        self.assertEqual(response.status_code, 200)

        for h in logging.getLogger().handlers:
            h.flush()

        matching = [
            l for l in self._read_log_lines()
            if l.get("log", {}).get("logger") == "cinebox.telemetry" and l.get("url", {}).get("path") == "/"
        ]
        self.assertGreaterEqual(len(matching), 1)
        self.assertEqual(matching[-1]["user"]["id"], "verified-user-1")

    def test_slow_request_logged_as_warning(self):
        logger = logging.getLogger("cinebox.telemetry")
        log_extra = {
            "http.request.method": "POST",
            "url.path": "/ai/recommend/by-description",
            "http.response.status_code": 200,
            "event.duration": 1500000000,
            "user.id": "test-user",
            "http.request.id": "req-slow-1",
        }
        logger.warning("Slow AI Request", extra=log_extra)

        for h in logging.getLogger().handlers:
            h.flush()

        lines = self._read_log_lines()
        slow_lines = [l for l in lines if l.get("http", {}).get("request", {}).get("id") == "req-slow-1"]
        self.assertEqual(len(slow_lines), 1)
        self.assertEqual(slow_lines[0]["log"]["level"], "warning")
        self.assertEqual(slow_lines[0]["event"]["duration"], 1500000000)
        self.assertEqual(slow_lines[0]["message"], "Slow AI Request")


    def test_request_context_is_merged_into_service_layer_logs(self):
        """A record emitted outside the middleware still carries the request context."""
        token = bind_request_context(
            {
                "url.path": "/ai/chat",
                "http.request.method": "POST",
                "client.ip": "203.0.113.7",
                "user_agent.original": "unit-test-agent",
                "some.optional.field": "",
                "another.optional.field": None,
            }
        )
        try:
            logging.getLogger("cinebox.service").info("service-layer line")
        finally:
            reset_request_context(token)

        entry = next(e for e in self._read_log_lines() if e["message"] == "service-layer line")
        self.assertEqual(entry["url"]["path"], "/ai/chat")
        self.assertEqual(entry["http"]["request"]["method"], "POST")
        self.assertEqual(entry["client"]["ip"], "203.0.113.7")
        self.assertEqual(entry["user_agent"]["original"], "unit-test-agent")
        self.assertEqual(entry["some"]["optional"]["field"], "", "empty strings are kept")
        self.assertNotIn("another", entry, "None values must be dropped")

    def test_middleware_binds_context_for_the_whole_request(self):
        """End-to-end: the middleware binds route/client context before the handler runs."""
        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/ai/recommend/by-covers",
            "raw_path": b"/ai/recommend/by-covers",
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"user-agent", b"unit-test-agent"),
                (b"x-forwarded-for", b"203.0.113.7"),
            ],
            "client": ("10.0.0.9", 51234),
            "server": ("testserver", 80),
        }

        async def call_next(_request):
            logging.getLogger("cinebox.service").info("inside-handler line")
            return Response(status_code=200)

        response = asyncio.run(TelemetryMiddleware(app=None).dispatch(Request(scope), call_next))

        self.assertEqual(response.status_code, 200)
        entry = next(e for e in self._read_log_lines() if e["message"] == "inside-handler line")
        self.assertEqual(entry["url"]["path"], "/ai/recommend/by-covers")
        self.assertEqual(entry["http"]["request"]["method"], "POST")
        self.assertEqual(entry["client"]["ip"], "203.0.113.7", "forwarded header wins over peer")
        self.assertEqual(entry["user_agent"]["original"], "unit-test-agent")
        self.assertIn("id", entry["http"]["request"])

    def test_request_context_does_not_leak_between_requests(self):
        """After the request ends the context is reset, so later logs carry no route."""
        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/ai/chat",
            "raw_path": b"/ai/chat",
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "client": ("10.0.0.9", 51234),
            "server": ("testserver", 80),
        }

        async def call_next(_request):
            return Response(status_code=200)

        asyncio.run(TelemetryMiddleware(app=None).dispatch(Request(scope), call_next))
        logging.getLogger("cinebox.service").info("after-request line")

        entry = next(e for e in self._read_log_lines() if e["message"] == "after-request line")
        self.assertNotIn("url", entry)
        self.assertNotIn("http", entry)

    def test_access_event_carries_taxonomy_and_redacted_urls(self):
        response = self.client.get("/?token=super-secret-value&user_id=someone")
        self.assertEqual(response.status_code, 200)

        for h in logging.getLogger().handlers:
            h.flush()

        matching = [
            l for l in self._read_log_lines()
            if l.get("log", {}).get("logger") == "cinebox.telemetry" and l.get("url", {}).get("path") == "/"
        ]
        self.assertGreaterEqual(len(matching), 1)
        entry = matching[-1]

        self.assertEqual(entry["event"]["outcome"], "success")
        self.assertEqual(entry["network"]["protocol"], "http")
        self.assertEqual(entry["url"]["scheme"], "http")
        self.assertIn("version", entry["http"])
        # Buffered bodies carry their size; streaming responses omit it, as in the backend.
        if "body" in entry["http"]["response"]:
            self.assertIsInstance(entry["http"]["response"]["body"]["bytes"], int)
        self.assertIn("token=REDACTED", entry["url"]["query"])
        self.assertNotIn("super-secret-value", json.dumps(entry))

    def test_server_error_is_logged_as_error_with_failure_outcome(self):
        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/ai/chat",
            "raw_path": b"/ai/chat",
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "client": ("10.0.0.9", 51234),
            "server": ("testserver", 80),
        }

        async def call_next(_request):
            return Response(status_code=500)

        asyncio.run(TelemetryMiddleware(app=None).dispatch(Request(scope), call_next))

        for h in logging.getLogger().handlers:
            h.flush()

        matching = [
            l for l in self._read_log_lines()
            if l.get("log", {}).get("logger") == "cinebox.telemetry" and l.get("url", {}).get("path") == "/ai/chat"
        ]
        self.assertGreaterEqual(len(matching), 1)
        entry = matching[-1]
        self.assertEqual(entry["log"]["level"], "error")
        self.assertEqual(entry["message"], "AI Request Failed")
        self.assertEqual(entry["event"]["outcome"], "failure")
        self.assertEqual(entry["http"]["response"]["status_code"], 500)

    def test_unhandled_exception_logs_nested_error_fields(self):
        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/ai/chat",
            "raw_path": b"/ai/chat",
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "client": ("10.0.0.9", 51234),
            "server": ("testserver", 80),
        }

        async def call_next(_request):
            raise ValueError("boom")

        with self.assertRaises(ValueError):
            asyncio.run(TelemetryMiddleware(app=None).dispatch(Request(scope), call_next))

        for h in logging.getLogger().handlers:
            h.flush()

        entry = next(
            l
            for l in self._read_log_lines()
            if l.get("url", {}).get("path") == "/ai/chat"
            and l.get("message") == "AI Request Failed"
        )
        self.assertEqual(entry["log"]["level"], "error")
        self.assertEqual(entry["error"]["type"], "ValueError")
        self.assertEqual(entry["error"]["message"], "boom")
        self.assertIn("ValueError", entry["error"]["stack_trace"])
        self.assertEqual(entry["event"]["outcome"], "failure")

    def test_slow_request_emits_separate_warning(self):
        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/ai/chat",
            "raw_path": b"/ai/chat",
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "client": ("10.0.0.9", 51234),
            "server": ("testserver", 80),
        }

        async def call_next(_request):
            return Response(status_code=200)

        with patch(
            "app.core.telemetry.time.perf_counter_ns",
            side_effect=[1_000_000_000, 2_500_000_000],
        ):
            asyncio.run(TelemetryMiddleware(app=None).dispatch(Request(scope), call_next))

        for h in logging.getLogger().handlers:
            h.flush()

        entries = [
            l
            for l in self._read_log_lines()
            if l.get("url", {}).get("path") == "/ai/chat"
        ]
        access = next(e for e in entries if e["message"] == "AI Request Completed")
        slow = next(e for e in entries if e["message"] == "Slow AI Request")
        self.assertEqual(access["log"]["level"], "info")
        self.assertEqual(access["event"]["duration"], 1_500_000_000)
        self.assertEqual(slow["log"]["level"], "warning")
        self.assertEqual(slow["event"]["duration"], 1_500_000_000)
        self.assertEqual(slow["http"]["response"]["status_code"], 200)
        self.assertNotIn("type", slow["event"], "slow notice is not an access event")

    def test_client_error_is_logged_as_warning(self):
        response = self.client.post("/ai/data/import?format=json", json={"interactions": []})
        self.assertEqual(response.status_code, 401)

        for h in logging.getLogger().handlers:
            h.flush()

        matching = [
            l for l in self._read_log_lines()
            if l.get("log", {}).get("logger") == "cinebox.telemetry"
            and l.get("url", {}).get("path") == "/ai/data/import"
        ]
        self.assertGreaterEqual(len(matching), 1)
        entry = matching[-1]
        self.assertEqual(entry["log"]["level"], "warning")
        self.assertEqual(entry["message"], "AI Request Rejected")
        self.assertEqual(entry["event"]["outcome"], "failure")

    def test_ecs_field_contract_is_complete_for_a_request_scoped_record(self):
        """One place that pins the whole contract: if a field is renamed again, this fails."""
        from app.core.auth import create_internal_token
        from app.core.config import get_settings

        token = create_internal_token(
            user_id="contract-user", secret=get_settings().ai_service_secret
        )
        response = self.client.get(
            "/ai/health?probe=1",
            headers={"X-Internal-Auth": token, "X-Request-ID": "contract-req-1"},
        )
        self.assertIn(response.status_code, (200, 503))

        # /ai/health is suppressed from the file; use a buffered route for the contract.
        response = self.client.get(
            "/openapi.json",
            headers={
                "X-Internal-Auth": token,
                "X-Request-ID": "contract-req-1",
                "User-Agent": "contract-agent",
                "X-Forwarded-For": "198.51.100.4",
            },
        )
        self.assertEqual(response.status_code, 200)

        for h in logging.getLogger().handlers:
            h.flush()

        entry = next(
            l for l in self._read_log_lines()
            if l.get("http", {}).get("request", {}).get("id") == "contract-req-1"
            and l.get("log", {}).get("logger") == "cinebox.telemetry"
        )

        # Core ECS envelope
        self.assertRegex(entry["@timestamp"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
        self.assertEqual(entry["log"]["level"], "info")
        self.assertEqual(entry["log"]["logger"], "cinebox.telemetry")
        self.assertEqual(entry["message"], "AI Request Completed")
        self.assertEqual(entry["service"]["name"], "ai")
        self.assertIn("environment", entry["service"])
        self.assertTrue(entry["host"]["name"])
        self.assertEqual(entry["event"]["dataset"], "ai.application")
        self.assertEqual(
            set(entry),
            {
                "@timestamp",
                "client",
                "ecs.version",
                "event",
                "host",
                "http",
                "log",
                "message",
                "network",
                "process",
                "service",
                "url",
                "user",
                "user_agent",
            },
        )
        self.assertIn("origin", entry["log"])

        # Request-scoped context
        self.assertEqual(entry["http"]["request"]["method"], "GET")
        self.assertEqual(entry["url"]["path"], "/openapi.json")
        self.assertEqual(entry["client"]["ip"], "198.51.100.4")
        self.assertEqual(entry["user_agent"]["original"], "contract-agent")
        self.assertEqual(entry["user"]["id"], "contract-user")

        # Access-event taxonomy and response metadata
        self.assertEqual(entry["http"]["response"]["status_code"], 200)
        self.assertIsInstance(entry["event"]["duration"], int)
        self.assertEqual(entry["event"]["kind"], "event")
        self.assertEqual(entry["event"]["category"], ["web"])
        self.assertEqual(entry["event"]["type"], ["access"])
        self.assertEqual(entry["event"]["outcome"], "success")
        self.assertIn("original", entry["url"])
        self.assertIn("query", entry["url"])
        self.assertEqual(entry["url"]["scheme"], "http")
        self.assertIn("version", entry["http"])
        self.assertEqual(entry["network"]["protocol"], "http")
        self.assertIn("body", entry["http"]["response"])

        # Legacy names must not creep back in
        for legacy in ("request.id", "user_id", "method", "path", "status_code", "duration_ms"):
            self.assertNotIn(legacy, entry, f"legacy field {legacy!r} must not be emitted")

    def test_library_log_messages_are_redacted(self):
        """A third-party request logger must not leak credentials in its message."""
        logging.getLogger("httpx2").warning(
            'HTTP Request: GET http://testserver/?token=super-secret-token&api_key=super-secret-key "HTTP/1.1 200 OK"'
        )

        for h in logging.getLogger().handlers:
            h.flush()

        raw = open(self.log_file, "r", encoding="utf-8").read()
        self.assertNotIn("super-secret-token", raw)
        self.assertNotIn("super-secret-key", raw)
        self.assertIn("token=REDACTED", raw)

    def test_secrets_never_reach_the_log_file(self):
        from app.core.auth import create_internal_token
        from app.core.config import get_settings

        token = create_internal_token(
            user_id="secret-test-user", secret=get_settings().ai_service_secret
        )
        self.client.get(
            "/?token=super-secret-token&api_key=super-secret-key&password=super-secret-pw",
            headers={"X-Internal-Auth": token},
        )

        for h in logging.getLogger().handlers:
            h.flush()

        raw = open(self.log_file, "r", encoding="utf-8").read()
        self.assertNotIn("super-secret-token", raw)
        self.assertNotIn("super-secret-key", raw)
        self.assertNotIn("super-secret-pw", raw)
        self.assertNotIn(token, raw, "the internal auth token must never be logged")
        self.assertIn("token=REDACTED", raw)

    def test_client_ip_falls_back_to_peer_without_forwarded_header(self):
        """A direct request (no proxy) must still be attributed to its peer address."""
        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/ai/chat",
            "raw_path": b"/ai/chat",
            "query_string": b"",
            "root_path": "",
            "headers": [],
            "client": ("10.0.0.9", 51234),
            "server": ("testserver", 80),
        }

        async def call_next(_request):
            logging.getLogger("cinebox.service").info("peer-fallback line")
            return Response(status_code=200)

        asyncio.run(TelemetryMiddleware(app=None).dispatch(Request(scope), call_next))

        entry = next(
            e for e in self._read_log_lines() if e["message"] == "peer-fallback line"
        )
        self.assertEqual(entry["client"]["ip"], "10.0.0.9")

if __name__ == "__main__":
    unittest.main()
