from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from django.core.cache import cache
from django.db import connections

import logging

logger = logging.getLogger("trans")


class CheckStatus(str, Enum):
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"

    def __str__(self):
        return self.value


@dataclass
class CheckResult:
    """Immutable result from a single health check."""

    name: str
    status: CheckStatus
    detail: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == CheckStatus.HEALTHY


STATUS_LABELS = {
    "health": {
        CheckStatus.HEALTHY: "healthy",
        CheckStatus.UNHEALTHY: "unhealthy",
        CheckStatus.UNKNOWN: "unknown",
    },
    "liveness": {
        CheckStatus.HEALTHY: "alive",
        CheckStatus.UNHEALTHY: "not_alive",
        CheckStatus.UNKNOWN: "unknown",
    },
    "readiness": {
        CheckStatus.HEALTHY: "ready",
        CheckStatus.UNHEALTHY: "not_ready",
        CheckStatus.UNKNOWN: "unknown",
    },
}


def label(status: CheckStatus, contract: str = "health") -> str:
    return STATUS_LABELS[contract][status]


def check_database(alias: str = "default") -> CheckResult:
    try:
        connections[alias].cursor()
        return CheckResult("database", CheckStatus.HEALTHY)
    except Exception as e:
        logger.error(
            "Database health check failed",
            exc_info=True,
            extra={"db.connection_name": alias},
        )
        return CheckResult("database", CheckStatus.UNHEALTHY, detail=str(e))


def check_cache() -> CheckResult:
    key = "health_check"
    try:
        cache.set(key, "test", 10)
        if cache.get(key) == "test":
            return CheckResult("cache", CheckStatus.HEALTHY)
        return CheckResult(
            "cache", CheckStatus.UNHEALTHY, detail="cache round-trip mismatch"
        )
    except Exception as e:
        logger.error("Cache health check failed", exc_info=True)
        return CheckResult("cache", CheckStatus.UNHEALTHY, detail=str(e))


def check_migrations() -> CheckResult:
    try:
        from django.db.migrations.executor import MigrationExecutor

        executor = MigrationExecutor(connections["default"])
        plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
        if plan:
            return CheckResult(
                "migrations",
                CheckStatus.HEALTHY,
                detail=f"{len(plan)} pending migration(s)",
                metadata={"pending": len(plan)},
            )
        return CheckResult("migrations", CheckStatus.HEALTHY)
    except Exception as e:
        logger.error("Migration check failed", exc_info=True)
        return CheckResult("migrations", CheckStatus.UNKNOWN, detail=str(e))


def run_checks(*checks) -> list[CheckResult]:
    return [c() for c in checks]
