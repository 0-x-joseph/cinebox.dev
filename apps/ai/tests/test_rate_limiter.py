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
