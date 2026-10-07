import unittest
from app.services.rate_limiter import RateLimiter
from app.core.config import Settings

class TestRateLimiter(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.rate_limiter = RateLimiter(self.settings)
        # Clear redis for tests
        self.rate_limiter.redis.flushdb()

    def tearDown(self):
        self.rate_limiter.redis.flushdb()

    def test_rate_limiter_allows_requests_under_limit(self):
        user_id = "test_user_1"
        for _ in range(5):
            allowed = self.rate_limiter.check_rate_limit(user_id, max_requests=5, window_seconds=60)
            self.assertTrue(allowed)

    def test_rate_limiter_blocks_requests_over_limit(self):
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
