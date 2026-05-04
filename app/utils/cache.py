"""
Redis Cache Utility

Simple Redis cache wrapper.
"""

import json
from typing import Optional, Any
import redis.asyncio as redis

from app.core.config import settings


class RedisCache:
    """Redis cache wrapper"""
    
    def __init__(self):
        self.redis: Optional[redis.Redis] = None
    
    async def _get_redis(self) -> redis.Redis:
        """Get Redis connection"""
        if not self.redis:
            self.redis = await redis.from_url(settings.REDIS_URL)
        return self.redis
    
    async def get(self, key: str) -> Optional[Any]:
        """Get value from cache"""
        try:
            r = await self._get_redis()
            value = await r.get(key)
            
            if value:
                return json.loads(value)
            return None
        except Exception as e:
            print(f"Cache get error: {e}")
            return None
    
    async def set(
        self,
        key: str,
        value: Any,
        ttl: int = 300
    ) -> bool:
        """Set value in cache with TTL"""
        try:
            r = await self._get_redis()
            serialized = json.dumps(value)
            await r.setex(key, ttl, serialized)
            return True
        except Exception as e:
            print(f"Cache set error: {e}")
            return False
    
    async def delete(self, key: str) -> bool:
        """Delete key from cache"""
        try:
            r = await self._get_redis()
            await r.delete(key)
            return True
        except Exception:
            return False
    
    async def exists(self, key: str) -> bool:
        """Check if key exists"""
        try:
            r = await self._get_redis()
            return await r.exists(key) > 0
        except Exception:
            return False
    
    async def clear_pattern(self, pattern: str) -> int:
        """Clear all keys matching pattern"""
        try:
            r = await self._get_redis()
            keys = []
            async for key in r.scan_iter(match=pattern):
                keys.append(key)
            if keys:
                return await r.delete(*keys)
            return 0
        except Exception:
            return 0
