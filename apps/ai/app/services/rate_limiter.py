from __future__ import annotations

import logging

import redis

from app.core.config import Settings
from app.core.telemetry import TelemetryCollector

logger = logging.getLogger("cinebox.rate_limiter")


class RateLimitResult(tuple):
    """Tuple of (allowed: bool, retry_after: int) evaluating to bool(allowed) in boolean contexts."""

    def __new__(cls, allowed: bool, retry_after: int) -> RateLimitResult:
        return super().__new__(cls, (allowed, retry_after))

    @property
    def allowed(self) -> bool:
        return self[0]

    @property
    def retry_after(self) -> int:
        return self[1]

    def __bool__(self) -> bool:
        return bool(self[0])


class RateLimiter:
    def __init__(self, settings: Settings):
        self.redis = redis.Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_timeout=1.0,
            socket_connect_timeout=1.0,
        )

    def ping(self) -> bool:
        """Check if Redis connection is active and responsive."""
        try:
            return bool(self.redis.ping())
        except Exception as e:
            logger.warning(
                f"Redis ping failed: {str(e)}",
                extra={"redis.available": False, "error.type": type(e).__name__},
            )
            return False

    def check_rate_limit(
        self, user_id: str, max_requests: int = 10, window_seconds: int = 60
    ) -> RateLimitResult:
        """
        Check if the given user_id has exceeded the rate limit.
        Uses a fixed window approach in Redis.
        Fails open (returns RateLimitResult(True, 0)) if Redis is unreachable to avoid blocking traffic.
        Returns RateLimitResult(allowed: bool, retry_after: int).
        """
        key = f"rate_limit:chat:{user_id}"
        try:
            current = self.redis.incr(key)
            if current == 1:
                self.redis.expire(key, window_seconds)
            ttl = self.redis.ttl(key)
            retry_after = max(int(ttl), 0) if ttl is not None and ttl > 0 else window_seconds
            return RateLimitResult(current <= max_requests, retry_after)
        except Exception as e:
            logger.warning(
                f"Redis unavailable during rate limit check for user '{user_id}': {e}. Failing open.",
                extra={
                    "rate_limit.bypassed": True,
                    "rate_limit.scope": "user",
                    "rate_limit.subject": user_id,
                    "error.type": type(e).__name__,
                },
            )
            TelemetryCollector.get_instance().record_rate_limit_bypass()
            return RateLimitResult(True, 0)

    def check_jit_rate_limit(
        self, client_ip: str, max_requests: int = 30, window_seconds: int = 60
    ) -> RateLimitResult:
        """
        Check if the given client_ip has exceeded the JIT rate limit.
        Fails open if Redis is unreachable.
        """
        key = f"rate_limit:jit:{client_ip}"
        try:
            current = self.redis.incr(key)
            if current == 1:
                self.redis.expire(key, window_seconds)
            ttl = self.redis.ttl(key)
            retry_after = max(int(ttl), 0) if ttl is not None and ttl > 0 else window_seconds
            return RateLimitResult(current <= max_requests, retry_after)
        except Exception as e:
            logger.warning(
                f"Redis unavailable during JIT rate limit check for IP '{client_ip}': {e}. Failing open.",
                extra={
                    "rate_limit.bypassed": True,
                    "rate_limit.scope": "ip",
                    "rate_limit.subject": client_ip,
                    "error.type": type(e).__name__,
                },
            )
            TelemetryCollector.get_instance().record_rate_limit_bypass()
            return RateLimitResult(True, 0)



