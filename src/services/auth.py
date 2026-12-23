"""Login (OpenID Connect) for FastAPI: Auth0, with Amazon Cognito as an optional standby"""
import os
import json
from typing import Optional, Dict
from authlib.integrations.starlette_client import OAuth
from starlette.config import Config
from src.config import settings
from src.services.redis_client import redis_client


class AuthlibCacheAdapter:
    """Async cache adapter for Authlib using Redis with in-memory fallback.
    Prevents CSRF state mismatch errors across different hosts/ports/cookies.
    """
    def __init__(self):
        self._memory = {}

    async def get(self, key: str) -> Optional[str]:
        # 1. Try Redis
        try:
            await redis_client._ensure_connected()
            if redis_client.client:
                val = await redis_client.client.get(key)
                if val is not None:
                    return val
        except Exception:
            pass
        # 2. Fallback to memory
        return self._memory.get(key)

    async def set(self, key: str, value: str, expires_in: int = 300):
        # Store in memory
        self._memory[key] = value
        # Store in Redis
        try:
            await redis_client._ensure_connected()
            if redis_client.client:
                await redis_client.client.set(key, value, ex=expires_in)
        except Exception:
            pass

    async def delete(self, key: str):
        self._memory.pop(key, None)
        try:
            await redis_client._ensure_connected()
            if redis_client.client:
                await redis_client.client.delete(key)
        except Exception:
            pass


authlib_cache = AuthlibCacheAdapter()
oauth = OAuth(cache=authlib_cache)

# Login provider: auth0 (default), or cognito as a standby if Auth0 is unavailable (deploy/aws-standby)
PROVIDER = os.getenv("AUTH_PROVIDER", "auth0").strip().lower()

if PROVIDER == "cognito":
    _region = os.getenv("COGNITO_REGION") or os.getenv("AWS_REGION", "ap-south-1")
    _domain = os.getenv("COGNITO_DOMAIN", "").removeprefix("https://").strip("/")
    _client_id = os.getenv("COGNITO_CLIENT_ID", "")
    _client_secret = os.getenv("COGNITO_CLIENT_SECRET", "")
    _metadata = f"https://cognito-idp.{_region}.amazonaws.com/{os.getenv('COGNITO_USER_POOL_ID', '')}/.well-known/openid-configuration"
else:
    PROVIDER = "auth0"
    _domain = (os.getenv("AUTH0_DOMAIN") or settings.auth0_domain or "").removeprefix("https://").strip("/")
    _client_id = os.getenv("AUTH0_CLIENT_ID") or settings.auth0_client_id
    _client_secret = os.getenv("AUTH0_CLIENT_SECRET") or settings.auth0_client_secret
    _metadata = f"https://{_domain}/.well-known/openid-configuration"

oauth.register(
    name="login",
    client_id=_client_id,
    client_secret=_client_secret,
    client_kwargs={"scope": "openid profile email", "timeout": 10},
    server_metadata_url=_metadata,
)


def get_logout_url(return_to: str) -> str:
    """The provider's logout page, which then sends the user back to return_to"""
    from urllib.parse import urlencode
    if PROVIDER == "cognito":
        return f"https://{_domain}/logout?" + urlencode({"client_id": _client_id, "logout_uri": return_to})
    return f"https://{_domain}/v2/logout?" + urlencode({"client_id": _client_id, "returnTo": return_to})
