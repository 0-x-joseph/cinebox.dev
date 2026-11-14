import logging
from contextlib import closing
from dataclasses import dataclass
from enum import StrEnum

import httpx
from django.conf import settings
from django.db import connections
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

logger = logging.getLogger("trans")
CONNECT_TIMEOUT = 2
READ_TIMEOUT = 1


class CheckStatus(StrEnum):
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    DEGRADED = "degraded"


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: CheckStatus
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status in (CheckStatus.HEALTHY, CheckStatus.DEGRADED)


@dataclass(frozen=True)
class HealthReport:
    checks: tuple[CheckResult, ...]

    @property
    def ready(self) -> bool:
        return all(check.ok for check in self.checks)

    @property
    def status(self) -> CheckStatus:
        if not self.ready:
            return CheckStatus.UNHEALTHY
        if any(check.status == CheckStatus.DEGRADED for check in self.checks):
            return CheckStatus.DEGRADED
        return CheckStatus.HEALTHY


class HealthService:
    @classmethod
    def check_database(cls) -> CheckResult:
        try:
            with closing(connections["default"].copy(alias="health")) as connection:
                if connection.vendor == "postgresql":
                    options = connection.settings_dict["OPTIONS"]
                    options["connect_timeout"] = CONNECT_TIMEOUT
                    options["options"] = (
                        f"{options.get('options', '')} "
                        f"-c statement_timeout={READ_TIMEOUT * 1000}"
                    ).strip()
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    if cursor.fetchone() != (1,):
                        return CheckResult(
                            "database",
                            CheckStatus.UNHEALTHY,
                            "Database returned an unexpected result.",
                        )
        except Exception:
            logger.exception("Database health check failed")
            return CheckResult(
                "database", CheckStatus.UNHEALTHY, "Database is unavailable."
            )
        return CheckResult("database", CheckStatus.HEALTHY)

    @classmethod
    def check_redis(cls, name: str, url: str) -> CheckResult:
        try:
            with Redis.from_url(
                url,
                socket_connect_timeout=CONNECT_TIMEOUT,
                socket_timeout=READ_TIMEOUT,
                retry=Retry(NoBackoff(), 0),
            ) as client:
                if client.ping():
                    return CheckResult(name, CheckStatus.HEALTHY)
        except Exception:
            logger.exception("Redis health check failed", extra={"health.check": name})
        return CheckResult(name, CheckStatus.UNHEALTHY, "Redis is unavailable.")

    @classmethod
    def check_ai(cls) -> CheckResult:
        try:
            with httpx.Client(
                timeout=httpx.Timeout(READ_TIMEOUT, connect=CONNECT_TIMEOUT),
                follow_redirects=False,
            ) as client:
                response = client.get(
                    f"{settings.AI_SERVICE_URL.rstrip('/')}/ai/health"
                )
                response.raise_for_status()
                payload = response.json()
        except Exception:
            logger.exception("AI service health check failed")
            return CheckResult(
                "ai_service", CheckStatus.UNHEALTHY, "AI service is unavailable."
            )
        state = payload.get("status") if isinstance(payload, dict) else None
        if response.status_code == 200 and state == "healthy":
            return CheckResult("ai_service", CheckStatus.HEALTHY)
        if response.status_code == 200 and state == "degraded":
            return CheckResult(
                "ai_service", CheckStatus.DEGRADED, "AI service is degraded."
            )
        return CheckResult(
            "ai_service",
            CheckStatus.UNHEALTHY,
            "AI service returned an unhealthy or invalid health response.",
        )

    @classmethod
    def check_all(cls) -> HealthReport:
        return HealthReport(
            (
                cls.check_database(),
                cls.check_redis("redis_cache", settings.REDIS_CACHE_URL),
                cls.check_redis("redis_celery", settings.CELERY_BROKER_URL),
                cls.check_redis("redis_channels", settings.REDIS_CHANNEL_URL),
                cls.check_ai(),
            )
        )
