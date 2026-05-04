"""
Rate Limiter Utility

Redis-based rate limiting for API requests.
"""

import time
from typing import Optional
import redis.asyncio as redis

from app.core.config import settings
from app.models.user import SubscriptionPlan


class RateLimiter:
    """Rate limiter using Redis"""
    
    def __init__(self):
        self.redis: Optional[redis.Redis] = None
        self.limits = {
            SubscriptionPlan.FREE: 100,
            SubscriptionPlan.BASIC: 10000,
            SubscriptionPlan.PRO: 100000,
            SubscriptionPlan.ENTERPRISE: -1  # Unlimited
        }
    
    async def _get_redis(self) -> redis.Redis:
        """Get Redis connection"""
        if not self.redis:
            self.redis = await redis.from_url(settings.REDIS_URL)
        return self.redis
    
    async def check_rate_limit(
        self,
        user_id: str,
        endpoint: str,
        plan: SubscriptionPlan
    ) -> bool:
        """Check if request is within rate limit"""
        
        # Get limit for plan
        limit = self.limits.get(plan, 100)
        
        # Unlimited for enterprise
        if limit == -1:
            return True
        
        # Get current time
        now = time.time()
        today_start = int(now - (now % 86400))  # Start of today
        
        # Create key
        key = f"rate_limit:{user_id}:{today_start}"
        
        try:
            r = await self._get_redis()
            
            # Increment counter
            count = await r.incr(key)
            
            # Set expiry if first request
            if count == 1:
                await r.expire(key, 86400)  # 24 hours
            
            # Check limit
            return count <= limit
            
        except Exception as e:
            # If Redis fails, allow request
            print(f"Rate limiter error: {e}")
            return True
    
    async def get_remaining_requests(
        self,
        user_id: str,
        plan: SubscriptionPlan
    ) -> int:
        """Get remaining requests for today"""
        
        limit = self.limits.get(plan, 100)
        
        if limit == -1:
            return -1  # Unlimited
        
        now = time.time()
        today_start = int(now - (now % 86400))
        
        key = f"rate_limit:{user_id}:{today_start}"
        
        try:
            r = await self._get_redis()
            count = await r.get(key)
            
            if count is None:
                return limit
            
            return max(0, limit - int(count))
            
        except Exception:
            return limit
    
    async def reset_limit(self, user_id: str) -> bool:
        """Reset rate limit for user (admin function)"""
        
        now = time.time()
        today_start = int(now - (now % 86400))
        
        key = f"rate_limit:{user_id}:{today_start}"
        
        try:
            r = await self._get_redis()
            await r.delete(key)
            return True
        except Exception:
            return False
