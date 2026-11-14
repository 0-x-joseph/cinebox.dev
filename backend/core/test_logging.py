"""Integration coverage for the configured ecs-logging handlers and middleware."""

import asyncio
import json
import logging
from copy import deepcopy
from logging.config import DictConfigurator
from types import SimpleNamespace
from unittest.mock import patch

import ecs_logging
from asgiref.sync import sync_to_async
from django.conf import settings
from django.http import HttpResponse, StreamingHttpResponse
from django.test import (
    AsyncRequestFactory,
    RequestFactory,
    SimpleTestCase,
    override_settings,
)
from django.utils.functional import SimpleLazyObject

from core.exceptions import custom_exception_handler
from core.logging import RequestContextFilter, request_context
from core.middlewares import (
    PerformanceLoggingMiddleware,
    RequestIdMiddleware,
    RequestResponseLoggingMiddleware,
    http_version,
    original_url,
)


class _CaptureHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(self.format(record))


class LoggingTestCase(SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.factory = RequestFactory()
        self.capture = _CaptureHandler()
        formatter_config = deepcopy(settings.LOGGING["formatters"]["ecs"])
        formatter = DictConfigurator({"version": 1}).configure_formatter(
            formatter_config
        )
        self.capture.setFormatter(formatter)
        self.capture.addFilter(RequestContextFilter())
        self.addCleanup(self.capture.close)

        # Settings disable logging during test runs. Restore all global state
        # after each test and keep captured records away from other handlers.
        self.addCleanup(logging.disable, logging.root.manager.disable)
        logging.disable(logging.NOTSET)
        self.logger = logging.getLogger("trans")
        for attr in ("handlers", "level", "propagate", "disabled"):
            self.addCleanup(setattr, self.logger, attr, getattr(self.logger, attr))
        self.logger.handlers = [self.capture]
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False
        self.logger.disabled = False

    def record(self, index=-1):
        return json.loads(self.capture.lines[index])


class ECSLoggingTests(LoggingTestCase):
    def test_configuration_uses_package_formatter_and_metadata(self):
        self.assertIsInstance(self.capture.formatter, ecs_logging.StdlibFormatter)
        self.logger.info(
            "Added media", extra={"movie.id": "m-1", "watchlist.id": "w-1"}
        )
        data = self.record()
        self.assertEqual(data["log"]["level"], "info")
        self.assertEqual(data["log"]["logger"], "trans")
        self.assertEqual(
            data["service"],
            {"name": "backend", "environment": settings.ENVIRONMENT},
        )
        self.assertEqual(data["event"]["dataset"], "backend.application")
        self.assertEqual(data["movie"]["id"], "m-1")
        self.assertEqual(data["watchlist"]["id"], "w-1")
        self.assertIsInstance(data["process"]["pid"], int)
        self.assertTrue(data["ecs.version"])
        self.assertRegex(data["@timestamp"], r"^\d{4}-\d{2}-\d{2}T.*\.\d{3}Z$")

    def test_log_level_is_nested_inside_the_log_object(self):
        # ECS defines log as an object with level inside it. The library's own
        # serialiser writes log.level as a flat dotted key beside that object,
        # which indexes the same way in Elasticsearch but reads as a split
        # document to anything parsing the raw line.
        self.logger.warning("Reconciling")
        data = self.record()
        self.assertEqual(data["log"]["level"], "warning")
        self.assertNotIn("log.level", data)

    def test_ecs_version_stays_a_top_level_dotted_field(self):
        # Unlike log, ECS defines ecs.version as one field whose name contains a
        # dot rather than a group of subfields.
        self.logger.info("Reconciling")
        data = self.record()
        self.assertIn("ecs.version", data)
        self.assertNotIn("ecs", data)

    def test_timestamp_is_the_first_field(self):
        self.logger.info("Reconciling")
        self.assertEqual(list(self.record())[0], "@timestamp")

    def test_django_request_is_enriched_without_serializing_the_raw_object(self):
        request = self.factory.get("/api/v1/missing/")
        request.request_id = "request-404"
        # Django may emit this record after the ambient context has ended.
        self.logger.warning("Not Found", extra={"request": request, "status_code": 404})
        data = self.record()
        self.assertEqual(data["http"]["request"]["id"], "request-404")
        self.assertEqual(data["http"]["response"]["status_code"], 404)
        self.assertEqual(data["url"]["path"], "/api/v1/missing/")
        self.assertNotIn("request", data)
        self.assertNotIn("status_code", data)

    def test_django_server_non_http_request_extra_is_excluded(self):
        self.logger.warning(
            "Bad request", extra={"request": object(), "status_code": 400}
        )
        self.assertEqual(self.record()["http"]["response"]["status_code"], 400)
        self.assertNotIn("request", self.record())

    def test_exception_handler_emits_native_error_fields_and_generic_response(self):
        request = self.factory.get("/api/v1/broken/")
        request.request_id = "request-500"
        with request_context(request):
            try:
                raise ValueError("failure\nwith a second line")
            except ValueError as exc:
                response = custom_exception_handler(exc, {"request": request})
        data = self.record()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("failure", response.data["detail"])
        self.assertEqual(data["error"]["type"], "ValueError")
        self.assertEqual(data["error"]["message"], "failure\nwith a second line")
        self.assertIn("test_logging.py", data["error"]["stack_trace"])
        self.assertEqual(data["http"]["request"]["id"], "request-500")
        self.assertEqual(len(self.capture.lines[-1].splitlines()), 1)

    def test_user_is_read_after_authentication_and_explicit_extra_takes_precedence(
        self,
    ):
        request = self.factory.get("/api/v1/probe/")
        with request_context(request):
            request.user = SimpleNamespace(is_authenticated=True, pk="u-1")
            self.logger.info("Authenticated")
            self.logger.info("Explicit actor", extra={"user.id": "u-2"})
        self.assertEqual(self.record(0)["user"]["id"], "u-1")
        self.assertEqual(self.record(1)["user"]["id"], "u-2")

    def test_logging_does_not_force_a_lazy_session_user_lookup(self):
        def unexpected_lookup():
            raise AssertionError("Logging must not resolve the session user")

        request = self.factory.get("/api/v1/probe/")
        request.user = SimpleLazyObject(unexpected_lookup)
        with request_context(request):
            self.logger.info("Before authentication")
        self.assertNotIn("user", self.record())

    def test_invalid_forwarded_ip_falls_back_to_peer(self):
        request = self.factory.get("/api/v1/probe/", HTTP_X_FORWARDED_FOR="not-an-ip")
        with request_context(request):
            self.logger.info("Incoming request")
        self.assertEqual(self.record()["client"]["ip"], "127.0.0.1")


class RequestLoggingTests(LoggingTestCase):
    def access_response(self, request, response=None):
        if response is None:
            response = HttpResponse(b"ok")
        middleware = RequestIdMiddleware(
            RequestResponseLoggingMiddleware(lambda request: response)
        )
        return middleware(request)

    def test_access_event_has_nanoseconds_and_redacted_url(self):
        request = self.factory.get(
            "/api/v1/probe/?tag=one&tag=two&Token=secret",
            headers={"x-request-id": "proxy-123"},
        )
        with patch(
            "core.middlewares.time.perf_counter_ns",
            side_effect=[1_000_000_000, 1_012_345_678],
        ):
            response = self.access_response(request)
        self.assertEqual(len(self.capture.lines), 1)
        data = self.record()
        self.assertEqual(response["X-Request-Id"], "proxy-123")
        self.assertEqual(data["http"]["request"], {"id": "proxy-123", "method": "GET"})
        self.assertEqual(
            data["http"]["response"],
            {"status_code": 200, "body": {"bytes": 2}},
        )
        self.assertEqual(data["event"]["duration"], 12_345_678)
        self.assertIsInstance(data["event"]["duration"], int)
        self.assertEqual(data["event"]["type"], ["access"])
        self.assertEqual(data["url"]["query"], "tag=one&tag=two&Token=REDACTED")
        self.assertNotIn("secret", self.capture.lines[-1])

    def test_status_controls_level_and_outcome(self):
        for status, level, outcome in (
            (200, "info", "success"),
            (302, "info", "success"),
            (403, "warning", "failure"),
            (500, "error", "failure"),
        ):
            with self.subTest(status=status):
                self.access_response(
                    self.factory.get("/api/v1/probe/"),
                    HttpResponse(status=status),
                )
                data = self.record()
                self.assertEqual(data["log"]["level"], level)
                self.assertEqual(data["event"]["outcome"], outcome)

    def test_health_probes_are_not_access_logged(self):
        self.access_response(self.factory.get("/api/v1/health/live/"))
        self.assertEqual(self.capture.lines, [])

    @override_settings(API_VERSION="v2")
    def test_health_logging_exclusion_uses_api_version_and_exact_prefix(self):
        middleware = RequestResponseLoggingMiddleware(
            PerformanceLoggingMiddleware(lambda request: HttpResponse())
        )
        with patch("core.middlewares.time.perf_counter_ns") as clock:
            for path in ("/api/v2/health", "/api/v2/health/ready/"):
                middleware(self.factory.get(path))
            clock.assert_not_called()
        self.assertEqual(self.capture.lines, [])
        middleware(self.factory.get("/api/v2/health-records/"))
        self.assertEqual(self.record()["message"], "API Request Completed")

    def test_streaming_body_size_is_omitted(self):
        response = StreamingHttpResponse(iter([b"hello"]))
        self.addCleanup(response.close)
        self.access_response(self.factory.get("/api/v1/probe/"), response)
        self.assertNotIn("body", self.record()["http"]["response"])

    def test_slow_warning_uses_nanoseconds(self):
        middleware = PerformanceLoggingMiddleware(lambda request: HttpResponse())
        with patch(
            "core.middlewares.time.perf_counter_ns",
            side_effect=[1_000_000_000, 2_500_000_000],
        ):
            middleware(self.factory.get("/api/v1/probe/"))
        self.assertEqual(self.record()["message"], "Slow Request")
        self.assertEqual(self.record()["event"]["duration"], 1_500_000_000)

    def test_context_is_cleared_when_handler_raises(self):
        def broken_view(request):
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            RequestIdMiddleware(broken_view)(self.factory.get("/api/v1/probe/"))
        self.logger.info("Outside request")
        self.assertNotIn("http", self.record())

    def test_response_envelope_and_header_share_generated_or_forwarded_id(self):
        for headers in ({}, {"x-request-id": "proxy-123"}):
            with self.subTest(headers=headers):
                response = self.client.get("/api/v1/health/live/", headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response["X-Request-Id"])
                self.assertEqual(
                    response.json()["meta"]["request_id"],
                    response["X-Request-Id"],
                )
                if headers:
                    self.assertEqual(response["X-Request-Id"], "proxy-123")

    async def test_concurrent_asgi_requests_keep_separate_contexts(self):
        ready = asyncio.Event()
        entered = set()

        async def view(request):
            entered.add(request.request_id)
            if len(entered) == 2:
                ready.set()
            await ready.wait()
            await sync_to_async(self.logger.info)(request.request_id)
            return HttpResponse()

        middleware = RequestIdMiddleware(view)
        requests = [
            AsyncRequestFactory().get(
                "/api/v1/probe/",
                headers={"x-request-id": request_id},
            )
            for request_id in ("first", "second")
        ]
        responses = await asyncio.wait_for(
            asyncio.gather(*(middleware(request) for request in requests)),
            timeout=5,
        )
        self.assertEqual(
            [response["X-Request-Id"] for response in responses],
            ["first", "second"],
        )
        self.assertEqual(len(self.capture.lines), 2)
        for line in self.capture.lines:
            data = json.loads(line)
            self.assertEqual(data["message"], data["http"]["request"]["id"])
        self.logger.info("Outside request")
        self.assertNotIn("http", self.record())

    def test_asgi_http_version_and_invalid_host_fallback(self):
        request = AsyncRequestFactory().get("/api/v1/probe/")
        request.scope["http_version"] = "2"
        self.assertEqual(http_version(request), "2")
        bad_host_request = self.factory.get(
            "/api/v1/probe/?key=secret",
            HTTP_HOST="invalid host",
        )
        self.assertEqual(original_url(bad_host_request), "/api/v1/probe/?key=REDACTED")


class LoggingConfigTests(SimpleTestCase):
    def test_handlers_share_package_formatter_and_context_filter(self):
        self.assertEqual(
            settings.LOGGING["formatters"]["ecs"]["()"],
            "core.logging.ECSFormatter",
        )
        for name in ("console", "file"):
            handler = settings.LOGGING["handlers"][name]
            self.assertEqual(handler["formatter"], "ecs")
            self.assertIn("request_context", handler["filters"])
        self.assertIn("console", settings.LOGGING["root"]["handlers"])
        for name in ("django", "django.server", "trans"):
            self.assertFalse(settings.LOGGING["loggers"][name]["propagate"])

    def test_celery_applies_the_same_logging_configuration(self):
        from core.celery import configure_logging

        with patch("core.celery.logging.config.dictConfig") as configure:
            configure_logging()
        configure.assert_called_once_with(settings.LOGGING)
