import os
from copy import deepcopy
from datetime import timedelta
from unittest import skipUnless
from unittest.mock import MagicMock, patch

import httpx
from django.conf import settings
from django.db import OperationalError, connections
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import include, path
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
from redis.exceptions import ConnectionError as RedisConnectionError
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.health.services import CheckResult, CheckStatus, HealthReport, HealthService

CHECK_NAMES = (
    "database",
    "redis_cache",
    "redis_celery",
    "redis_channels",
    "ai_service",
)


def health_report(failed=None, *, degraded=False):
    checks = []
    for name in CHECK_NAMES:
        if name == failed:
            checks.append(CheckResult(name, CheckStatus.UNHEALTHY, "Unavailable."))
        elif name == "ai_service" and degraded:
            checks.append(
                CheckResult(name, CheckStatus.DEGRADED, "AI service is degraded.")
            )
        else:
            checks.append(CheckResult(name, CheckStatus.HEALTHY))
    return HealthReport(tuple(checks))


class DatabaseHealthTests(SimpleTestCase):
    def setUp(self):
        self.database = MagicMock()
        self.database.vendor = "postgresql"
        self.database.settings_dict = {"OPTIONS": {"options": "-c search_path=public"}}
        self.cursor = self.database.cursor.return_value.__enter__.return_value
        self.cursor.fetchone.return_value = (1,)
        connections_patch = patch("apps.health.services.connections")
        mocked_connections = connections_patch.start()
        self.addCleanup(connections_patch.stop)
        mocked_connections["default"].copy.return_value = self.database

    def test_query_executes_with_probe_timeouts_and_closes_resources(self):
        result = HealthService.check_database()
        self.assertTrue(result.ok)
        self.cursor.execute.assert_called_once_with("SELECT 1")
        self.cursor.fetchone.assert_called_once_with()
        self.database.cursor.return_value.__exit__.assert_called_once()
        self.database.close.assert_called_once_with()
        self.assertEqual(
            self.database.settings_dict["OPTIONS"],
            {
                "connect_timeout": 2,
                "options": "-c search_path=public -c statement_timeout=1000",
            },
        )

    def test_connection_and_query_failures_have_safe_details_and_close_connection(self):
        for operation in (self.database.cursor, self.cursor.execute):
            with self.subTest(operation=operation):
                self.database.close.reset_mock()
                operation.side_effect = OperationalError(
                    "postgres://private:secret@host"
                )
                result = HealthService.check_database()
                self.assertFalse(result.ok)
                self.assertEqual(result.detail, "Database is unavailable.")
                self.database.close.assert_called_once_with()
                operation.side_effect = None

    def test_unexpected_query_result_is_unhealthy(self):
        self.cursor.fetchone.return_value = None
        self.assertFalse(HealthService.check_database().ok)
        self.database.close.assert_called_once_with()

    def test_sqlite_does_not_receive_postgres_connection_options(self):
        self.database.vendor = "sqlite"
        self.database.settings_dict["OPTIONS"] = {}
        self.assertTrue(HealthService.check_database().ok)
        self.assertEqual(self.database.settings_dict["OPTIONS"], {})


class RedisHealthTests(SimpleTestCase):
    def setUp(self):
        factory_patch = patch("apps.health.services.Redis.from_url")
        self.factory = factory_patch.start()
        self.addCleanup(factory_patch.stop)
        self.client = self.factory.return_value.__enter__.return_value

    def test_ping_uses_short_timeouts_without_retries_or_cache_writes(self):
        self.client.ping.return_value = True
        self.assertTrue(HealthService.check_redis("redis_cache", "redis://cache/0").ok)
        self.client.ping.assert_called_once_with()
        self.client.set.assert_not_called()
        self.factory.return_value.__exit__.assert_called_once()
        self.assertEqual(self.factory.call_args.args, ("redis://cache/0",))
        options = self.factory.call_args.kwargs
        self.assertEqual(options["socket_connect_timeout"], 2)
        self.assertEqual(options["socket_timeout"], 1)
        self.assertEqual(options["retry"].get_retries(), 0)

    def test_false_ping_and_connection_failure_are_unhealthy(self):
        self.client.ping.return_value = False
        self.assertFalse(HealthService.check_redis("redis_cache", "redis://cache/0").ok)
        self.client.ping.side_effect = RedisConnectionError(
            "redis://private:secret@cache"
        )
        result = HealthService.check_redis("redis_celery", "redis://broker/0")
        self.assertEqual(result.name, "redis_celery")
        self.assertFalse(result.ok)
        self.assertEqual(result.detail, "Redis is unavailable.")

    @override_settings(
        REDIS_CACHE_URL="redis://cache/0",
        CELERY_BROKER_URL="redis://broker/1",
        REDIS_CHANNEL_URL="redis://channels/2",
    )
    def test_all_dependencies_are_reported_even_when_database_or_redis_fails(self):
        def redis_check(name, url):
            return CheckResult(name, CheckStatus.UNHEALTHY, "Redis is unavailable.")

        with (
            patch.object(
                HealthService,
                "check_database",
                return_value=CheckResult(
                    "database", CheckStatus.UNHEALTHY, "Database is unavailable."
                ),
            ),
            patch.object(
                HealthService, "check_redis", side_effect=redis_check
            ) as redis,
            patch.object(
                HealthService,
                "check_ai",
                return_value=CheckResult("ai_service", CheckStatus.HEALTHY),
            ) as ai,
        ):
            report = HealthService.check_all()
        self.assertFalse(report.ready)
        self.assertEqual(report.status, CheckStatus.UNHEALTHY)
        self.assertEqual(tuple(check.name for check in report.checks), CHECK_NAMES)
        self.assertEqual(
            [call.args for call in redis.call_args_list],
            [
                ("redis_cache", "redis://cache/0"),
                ("redis_celery", "redis://broker/1"),
                ("redis_channels", "redis://channels/2"),
            ],
        )
        ai.assert_called_once_with()


@override_settings(AI_SERVICE_URL="https://ai.invalid/")
class AIHealthTests(SimpleTestCase):
    def probe(self, response):
        self.requests = []

        def receive(request):
            self.requests.append(request)
            if isinstance(response, Exception):
                raise response
            return response

        client = httpx.Client
        with patch(
            "apps.health.services.httpx.Client",
            side_effect=lambda **kwargs: client(
                transport=httpx.MockTransport(receive), **kwargs
            ),
        ):
            return HealthService.check_ai()

    def test_healthy_response_uses_health_route_and_short_timeouts(self):
        result = self.probe(httpx.Response(200, json={"status": "healthy"}))
        self.assertEqual(result.status, CheckStatus.HEALTHY)
        self.assertEqual(len(self.requests), 1)
        request = self.requests[0]
        self.assertEqual(str(request.url), "https://ai.invalid/ai/health")
        self.assertEqual(request.method, "GET")
        self.assertNotIn("authorization", request.headers)
        self.assertNotIn("x-internal-auth", request.headers)
        self.assertEqual(request.extensions["timeout"]["connect"], 2)
        self.assertEqual(request.extensions["timeout"]["read"], 1)

    def test_degraded_response_is_available_with_safe_diagnostic(self):
        result = self.probe(
            httpx.Response(
                200,
                json={
                    "status": "degraded",
                    "dependencies": {"redis": "private internal detail"},
                },
            )
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.status, CheckStatus.DEGRADED)
        self.assertEqual(result.detail, "AI service is degraded.")

    def test_redirects_errors_and_invalid_payloads_are_unhealthy(self):
        for response in (
            httpx.Response(302, headers={"Location": "https://other.invalid"}),
            httpx.Response(503, json={"detail": "private internal detail"}),
            httpx.Response(200, text="not JSON: private internal detail"),
            httpx.Response(200, json={"status": "unhealthy"}),
            httpx.Response(200, json={"status": "unexpected"}),
            httpx.Response(200, json={}),
            httpx.Response(200, json=[]),
            httpx.Response(201, json={"status": "healthy"}),
        ):
            with self.subTest(response=response):
                result = self.probe(response)
                self.assertFalse(result.ok)
                self.assertNotIn("private", result.detail)
                self.assertEqual(len(self.requests), 1)

    def test_timeouts_and_connection_errors_are_unhealthy(self):
        for error in (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout):
            with self.subTest(error=error):
                result = self.probe(error("https://private:secret@host"))
                self.assertFalse(result.ok)
                self.assertEqual(result.detail, "AI service is unavailable.")


class HealthEndpointTests(SimpleTestCase):
    def setUp(self):
        report_patch = patch.object(
            HealthService, "check_all", return_value=health_report()
        )
        self.report = report_patch.start()
        self.addCleanup(report_patch.stop)

    def test_basic_and_live_are_dependency_free_and_issue_csrf_cookie(self):
        self.report.side_effect = AssertionError(
            "Availability must not probe dependencies"
        )
        for suffix, state in (("", "healthy"), ("live/", "live")):
            with self.subTest(suffix=suffix):
                response = self.client.get(f"/api/v1/health/{suffix}")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["data"]["status"], state)
                self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)
                self.assertIn("no-store", response["Cache-Control"])
                self.assertEqual(
                    response["X-Request-Id"], response.json()["meta"]["request_id"]
                )
        self.report.assert_not_called()

    def test_all_probes_ignore_bearer_tokens_and_expired_cookies(self):
        expired = AccessToken()
        expired["user_id"] = "unqueried-user"
        expired.set_exp(lifetime=timedelta(seconds=-1))
        for suffix in ("", "live/", "ready/", "detailed/"):
            for credential in ("header", "cookie"):
                with self.subTest(suffix=suffix, credential=credential):
                    browser = APIClient(enforce_csrf_checks=True)
                    if credential == "cookie":
                        browser.cookies[settings.REST_AUTH["JWT_AUTH_COOKIE"]] = str(
                            expired
                        )
                    else:
                        browser.credentials(HTTP_AUTHORIZATION="Bearer invalid")
                    response = browser.get(f"/api/v1/health/{suffix}")
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)

    def test_ready_and_detailed_success_contracts(self):
        ready = self.client.get("/api/v1/health/ready/")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(
            ready.json()["data"],
            {
                "status": "ready",
                "checks": {name: "ready" for name in CHECK_NAMES},
                "details": {},
            },
        )
        detailed = self.client.get("/api/v1/health/detailed/")
        self.assertEqual(detailed.status_code, 200)
        self.assertEqual(
            detailed.json()["data"],
            {
                "status": "healthy",
                "checks": {name: {"status": "healthy"} for name in CHECK_NAMES},
            },
        )
        for response in (ready, detailed):
            self.assertTrue(response.json()["success"])
            self.assertIsNone(response.json()["errors"])
            self.assertIn("no-store", response["Cache-Control"])

    def test_every_required_dependency_can_fail_readiness_with_all_checks_present(self):
        for name in CHECK_NAMES:
            self.report.return_value = health_report(failed=name)
            for suffix in ("ready/", "detailed/"):
                with self.subTest(check=name, suffix=suffix):
                    response = self.client.get(f"/api/v1/health/{suffix}")
                    payload = response.json()
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(payload["status_code"], 503)
                    self.assertFalse(payload["success"])
                    self.assertIsNone(payload["data"])
                    self.assertEqual(set(payload["errors"]["checks"]), set(CHECK_NAMES))
                    self.assertIn("no-store", response["Cache-Control"])
                    if suffix == "ready/":
                        self.assertEqual(payload["errors"]["status"], "not_ready")
                        self.assertEqual(payload["errors"]["checks"][name], "not_ready")
                    else:
                        self.assertEqual(payload["errors"]["status"], "unhealthy")
                        self.assertEqual(
                            payload["errors"]["checks"][name]["status"], "unhealthy"
                        )

    def test_degraded_ai_is_ready_and_visible_in_diagnostics(self):
        self.report.return_value = health_report(degraded=True)
        ready = self.client.get("/api/v1/health/ready/")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()["data"]["checks"]["ai_service"], "ready")
        self.assertEqual(
            ready.json()["data"]["details"]["ai_service"], "AI service is degraded."
        )
        detailed = self.client.get("/api/v1/health/detailed/")
        self.assertEqual(detailed.status_code, 200)
        self.assertEqual(detailed.json()["data"]["status"], "degraded")
        self.assertEqual(
            detailed.json()["data"]["checks"]["ai_service"]["status"], "degraded"
        )
        self.report.return_value = health_report(failed="redis_cache", degraded=True)
        self.assertEqual(self.client.get("/api/v1/health/ready/").status_code, 503)


class DatabaseHealthIntegrationTests(TestCase):
    def test_probe_connection_is_closed_and_application_options_are_preserved(self):
        database = connections["default"]
        before = deepcopy(database.settings_dict)
        probe = database.copy(alias="health")
        self.addCleanup(probe.close)
        with patch.object(database, "copy", return_value=probe):
            self.assertTrue(HealthService.check_database().ok)
        self.assertIsNone(probe.connection)
        self.assertEqual(database.settings_dict, before)
        with database.cursor() as cursor:
            cursor.execute("SELECT 1")
            self.assertEqual(cursor.fetchone(), (1,))


@skipUnless(
    os.environ.get("REDIS_CACHE_URL"), "Redis integration URL is not configured"
)
class RedisHealthIntegrationTests(TestCase):
    def test_ready_uses_real_database_and_redis_even_with_test_in_memory_cache(self):
        self.assertIn("LocMemCache", settings.CACHES["default"]["BACKEND"])
        with (
            override_settings(
                CELERY_BROKER_URL=settings.REDIS_CACHE_URL,
                REDIS_CHANNEL_URL=settings.REDIS_CACHE_URL,
            ),
            patch.object(
                HealthService,
                "check_ai",
                return_value=CheckResult("ai_service", CheckStatus.HEALTHY),
            ),
        ):
            response = self.client.get("/api/v1/health/ready/")
        self.assertEqual(response.status_code, 200, response.json())
        self.assertEqual(
            response.json()["data"]["checks"], {name: "ready" for name in CHECK_NAMES}
        )


class HealthSchemaTests(SimpleTestCase):
    def test_schema_documents_public_wrapped_success_and_failure_responses(self):
        schema = SchemaGenerator(
            patterns=[path("api/v1/health/", include("apps.health.urls"))]
        ).get_schema(public=True)
        validate_schema(schema)
        components = schema["components"]["schemas"]
        self.assertEqual(
            components["HealthStatusEnum"]["enum"],
            ["healthy", "unhealthy", "degraded"],
        )
        for suffix in ("", "live/", "ready/", "detailed/"):
            operation = schema["paths"][f"/api/v1/health/{suffix}"]["get"]
            self.assertFalse(operation.get("security"))
            responses = operation["responses"]
            self.assertIn("200", responses)
            if suffix in ("ready/", "detailed/"):
                self.assertIn("503", responses)
                for code, field in (("200", "data"), ("503", "errors")):
                    ref = responses[code]["content"]["application/json"]["schema"][
                        "$ref"
                    ]
                    envelope = components[ref.rsplit("/", 1)[-1]]["properties"]
                    self.assertIn("$ref", envelope[field])


class MetricsEndpointTests(SimpleTestCase):
    def test_metrics_are_exposed_in_prometheus_format(self):
        response = self.client.get("/metrics")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response["Content-Type"])
        self.assertIn(b"django_http_requests", response.content)
