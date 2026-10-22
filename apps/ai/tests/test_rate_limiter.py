import unittest

from app.core.config import Settings
from app.services.rate_limiter import RateLimiter


class TestRateLimiter(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.rate_limiter = RateLimiter(self.settings)
        self.redis_available = False
        try:
            self.rate_limiter.redis.ping()
            self.rate_limiter.redis.flushdb()
            self.redis_available = True
        except Exception:
            self.redis_available = False

    def tearDown(self):
        if getattr(self, "redis_available", False):
            try:
                self.rate_limiter.redis.flushdb()
            except Exception:
                pass

    def _require_redis(self):
        if not self.redis_available:
            raise unittest.SkipTest("Redis is not available")

    def test_rate_limiter_allows_requests_under_limit(self):
        self._require_redis()
        user_id = "test_user_1"
        for _ in range(5):
            allowed = self.rate_limiter.check_rate_limit(user_id, max_requests=5, window_seconds=60)
            self.assertTrue(allowed)

    def test_rate_limiter_blocks_requests_over_limit(self):
        self._require_redis()
        user_id = "test_user_2"
        for _ in range(5):
            self.rate_limiter.check_rate_limit(user_id, max_requests=5, window_seconds=60)

        # The 6th request should be blocked
        allowed = self.rate_limiter.check_rate_limit(user_id, max_requests=5, window_seconds=60)
        self.assertFalse(allowed)

    def test_rate_limiter_fails_open_on_redis_error(self):
        # Create rate limiter pointing to unreachable port
        bad_settings = Settings(redis_url="redis://localhost:9999/0")
        broken_limiter = RateLimiter(bad_settings)
        # Should gracefully return True instead of throwing
        self.assertFalse(broken_limiter.ping())
        allowed = broken_limiter.check_rate_limit("u_broken", max_requests=1)
        self.assertTrue(allowed)

    def test_rate_limiter_logs_bypass_with_structured_fields(self):
        bad_settings = Settings(redis_url="redis://localhost:9999/0")
        broken_limiter = RateLimiter(bad_settings)

        with self.assertLogs("cinebox.rate_limiter", level="WARNING") as captured:
            broken_limiter.check_rate_limit("u_bypass", max_requests=1)

        record = next(r for r in captured.records if "Failing open" in r.getMessage())
        extra = record.__dict__
        self.assertTrue(extra["rate_limit.bypassed"])
        self.assertEqual(extra["rate_limit.scope"], "user")
        self.assertEqual(extra["rate_limit.subject"], "u_bypass")
        self.assertIn("error.type", extra)

    def test_jit_rate_limiter_logs_bypass_scope_ip(self):
        bad_settings = Settings(redis_url="redis://localhost:9999/0")
        broken_limiter = RateLimiter(bad_settings)

        with self.assertLogs("cinebox.rate_limiter", level="WARNING") as captured:
            broken_limiter.check_jit_rate_limit("203.0.113.9")

        record = next(r for r in captured.records if "Failing open" in r.getMessage())
        extra = record.__dict__
        self.assertTrue(extra["rate_limit.bypassed"])
        self.assertEqual(extra["rate_limit.scope"], "ip")
        self.assertEqual(extra["rate_limit.subject"], "203.0.113.9")

    def test_rate_limiter_returns_retry_after_and_unpacks(self):
        self._require_redis()
        user_id = "test_user_retry"
        for _ in range(3):
            res = self.rate_limiter.check_rate_limit(user_id, max_requests=3, window_seconds=60)
            self.assertTrue(res)

        # Exceeded
        res = self.rate_limiter.check_rate_limit(user_id, max_requests=3, window_seconds=60)
        self.assertFalse(res)
        self.assertGreater(res.retry_after, 0)
        self.assertLessEqual(res.retry_after, 60)

        # Unpacking works as a 2-tuple
        allowed, retry_after = res
        self.assertFalse(allowed)
        self.assertEqual(retry_after, res.retry_after)


if __name__ == "__main__":
    unittest.main()
