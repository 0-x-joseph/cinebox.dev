import redis
from app.core.config import Settings

class RateLimiter:
    def __init__(self, settings: Settings):
        self.redis = redis.Redis.from_url(settings.redis_url, decode_responses=True)

    def check_rate_limit(self, user_id: str, max_requests: int = 10, window_seconds: int = 60) -> bool:
        """
        Check if the given user_id has exceeded the rate limit.
        Uses a simple fixed window approach.
        Returns True if allowed, False if exceeded.
        """
        key = f"rate_limit:chat:{user_id}"
        
        # Increment the counter
        current = self.redis.incr(key)
        
        # If it's the first request in the window, set the expiration
        if current == 1:
            self.redis.expire(key, window_seconds)
            
        return current <= max_requests
