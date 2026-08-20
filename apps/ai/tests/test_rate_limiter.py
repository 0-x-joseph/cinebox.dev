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

if __name__ == "__main__":
    unittest.main()
