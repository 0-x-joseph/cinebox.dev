"""Redis-backed fixed-window rate limiting."""

from __future__ import annotations

import logging

import redis

from app.core.config import Settings
from app.core.telemetry import TelemetryCollector

logger = logging.getLogger("cinebox.rate_limiter")

# INCR and EXPIRE must be one operation: a failure between them would leave a
# rate-limit key with no TTL and block the subject forever.
_RATE_LIMIT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
local ttl = redis.call('TTL', KEYS[1])
if ttl < 0 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
    ttl = tonumber(ARGV[1])
end
return {current, ttl}
"""


# -----------------------------------------------------------------------
# Result
# -----------------------------------------------------------------------

class RateLimitResult(tuple):
    """Tuple of (allowed: bool, retry_after: int) evaluating to bool(allowed) in boolean contexts."""

    def __new__(cls, allowed: bool, retry_after: int) -> RateLimitResult:
        return super().__new__(cls, (allowed, retry_after))

    @property
    def allowed(self) -> bool:
        """Whether the request is within the current window."""
        return self[0]

    @property
    def retry_after(self) -> int:
        """Seconds remaining in the current window."""
        return self[1]

    def __bool__(self) -> bool:
        return bool(self[0])


# -----------------------------------------------------------------------
# Limiter
# -----------------------------------------------------------------------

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

    def _consume(
        self, key: str, max_requests: int, window_seconds: int
    ) -> RateLimitResult:
        """Atomically increment the window and return its state."""
        current, ttl = self.redis.eval(
            _RATE_LIMIT_SCRIPT, 1, key, int(window_seconds)
        )
        current = int(current)
        ttl = int(ttl)
        retry_after = ttl if ttl > 0 else int(window_seconds)
        return RateLimitResult(current <= max_requests, retry_after)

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
            return self._consume(key, max_requests, window_seconds)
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
            return self._consume(key, max_requests, window_seconds)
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



