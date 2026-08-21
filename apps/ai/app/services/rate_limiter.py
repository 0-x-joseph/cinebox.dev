import logging
import redis
from app.core.config import Settings
from app.core.telemetry import TelemetryCollector

logger = logging.getLogger("cinesphere.rate_limiter")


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
            logger.warning(f"Redis ping failed: {str(e)}")
            return False

    def check_rate_limit(self, user_id: str, max_requests: int = 10, window_seconds: int = 60) -> bool:
        """
        Check if the given user_id has exceeded the rate limit.
        Uses a fixed window approach in Redis.
        Fails open (returns True) if Redis is unreachable to avoid blocking traffic.
        """
        key = f"rate_limit:chat:{user_id}"
        try:
            current = self.redis.incr(key)
            if current == 1:
                self.redis.expire(key, window_seconds)
            return current <= max_requests
        except Exception as e:
            logger.warning(f"Redis unavailable during rate limit check for user '{user_id}': {e}. Failing open.")
            TelemetryCollector.get_instance().record_rate_limit_bypass()
            return True


