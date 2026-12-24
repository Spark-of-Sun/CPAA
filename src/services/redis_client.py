"""Redis client for session and cache management"""
import asyncio
import json
from contextlib import asynccontextmanager
from typing import Optional, Any
import redis.asyncio as redis
from src.config import settings


_DEFAULT_TTL = object()  # "no ttl given"; an explicit ttl=None means "never expires"


class RedisClient:
    def __init__(self):
        self.client: Optional[redis.Redis] = None
    
    async def connect(self):
        self.client = redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True
        )
        await self.client.ping()
        print("Redis connected")

    async def _ensure_connected(self):
        if self.client is None:
            await self.connect()
    
    async def disconnect(self):
        if self.client:
            await self.client.aclose()
            self.client = None
    
    async def set(self, key: str, value: Any, ttl: Any = _DEFAULT_TTL) -> bool:
        """ttl in seconds. Omitted: SESSION_CACHE_TTL. None: keep until deleted."""
        await self._ensure_connected()
        if not self.client:
            return False
        if isinstance(value, (dict, list)):
            value = json.dumps(value)
        if ttl is _DEFAULT_TTL:
            ttl = settings.session_cache_ttl
        return await self.client.set(key, value, ex=ttl)
    
    async def get(self, key: str) -> Optional[Any]:
        await self._ensure_connected()
        if not self.client:
            return None
        value = await self.client.get(key)
        if value:
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
        return None
    
    @asynccontextmanager
    async def shared_lock(self, name: str, wait: int = 300):
        """A lock across all servers. Held for 60 s at a time and renewed while in use, so a crashed
        server frees it quickly. If Redis is down, work continues without it."""
        lock = keeper = None
        try:
            await self._ensure_connected()
            lock = self.client.lock(f"lock:{name}", timeout=60, blocking_timeout=wait)
            if not await lock.acquire():
                lock = None
                print(f"WARNING: Lock {name.split(':')[0]} not free after {wait}s; continuing")
        except Exception as e:
            lock = None
            print(f"WARNING: Shared lock skipped: {type(e).__name__}")

        async def renew():
            while True:
                await asyncio.sleep(20)
                try:
                    await lock.reacquire()
                except Exception:
                    return

        if lock:
            keeper = asyncio.create_task(renew())
        try:
            yield
        finally:
            if keeper:
                keeper.cancel()
                try:
                    await lock.release()
                except Exception:
                    pass

    async def delete(self, *keys: str) -> bool:
        await self._ensure_connected()
        if not self.client:
            return False
        return await self.client.delete(*keys) > 0
    
    async def exists(self, key: str) -> bool:
        await self._ensure_connected()
        if not self.client:
            return False
        return await self.client.exists(key) > 0
    
    async def hset(self, name: str, key: str, value: Any):
        await self._ensure_connected()
        if not self.client:
            return None
        if isinstance(value, (dict, list)):
            value = json.dumps(value)
        return await self.client.hset(name, key, value)
    
    async def hget(self, name: str, key: str) -> Optional[Any]:
        await self._ensure_connected()
        if not self.client:
            return None
        value = await self.client.hget(name, key)
        if value:
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
        return None
    
    async def hgetall(self, name: str) -> dict:
        await self._ensure_connected()
        if not self.client:
            return {}
        data = await self.client.hgetall(name)
        result = {}
        for k, v in data.items():
            try:
                result[k] = json.loads(v)
            except json.JSONDecodeError:
                result[k] = v
        return result


redis_client = RedisClient()
