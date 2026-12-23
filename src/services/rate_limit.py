"""Per-minute rate limits counted in Redis. If Redis is down, requests are allowed."""
import time

from starlette.responses import JSONResponse

from src.config import settings
from src.services.redis_client import redis_client

# Webhooks come from Meta/Composio servers for many users; they are signature-checked,
# and WhatsApp messages are limited per phone number in the webhook itself.
_EXEMPT = ("/webhook", "/health", "/metrics")


async def hit(key: str, limit: int, window: int = 60) -> bool:
    """Count one hit. False when the key is over its limit for the current window."""
    try:
        await redis_client._ensure_connected()
        k = f"rl:{key}:{int(time.time() // window)}"
        async with redis_client.client.pipeline(transaction=True) as p:
            p.incr(k)
            p.expire(k, window * 2)
            count, _ = await p.execute()
        return count <= limit
    except Exception as e:
        print(f"WARNING: Rate limit check skipped: {type(e).__name__}")
        return True


def client_ip(scope) -> str:
    """nginx (default) sets CF-Connecting-IP / X-Real-IP. An AWS load balancer appends the real
    address to X-Forwarded-For, and everything before the last entry can be faked."""
    headers = dict(scope["headers"])
    if settings.behind_alb:
        ip = headers.get(b"x-forwarded-for", b"").split(b",")[-1].strip()
    else:
        ip = headers.get(b"cf-connecting-ip") or headers.get(b"x-real-ip")
    return ip.decode("latin-1") if ip else (scope.get("client") or ["?"])[0]


class RateLimitMiddleware:
    """Must be added before SessionMiddleware in main.py, so the session is already loaded here."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith(_EXEMPT):
            return await self.app(scope, receive, send)
        user = (scope.get("session") or {}).get("user") or {}
        uid = (user.get("userinfo") or {}).get("sub")
        if uid:
            key = f"user:{uid}"
        else:
            key = f"ip:{client_ip(scope)}"
        if not await hit(key, settings.rate_limit_per_minute):
            resp = JSONResponse({"detail": "Too many requests. Try again in a minute."}, 429, {"Retry-After": "60"})
            return await resp(scope, receive, send)
        await self.app(scope, receive, send)
