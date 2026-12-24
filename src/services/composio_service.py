"""Composio integration service - Tool connections via Connect Link"""
import asyncio
import hashlib
import json
import os
import time
import httpx
from datetime import datetime, timezone
from typing import List, Optional, Dict
from composio import Composio
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from src.clock import utcnow
from src.services import app_catalog, integration_requests
from src.services.redis_client import redis_client
from src.database import async_session
from src.models.db_models import ToolConnection, User


class ComposioService:
    """Service for Composio tool connections using Connect Link"""
    
    def __init__(self):
        self.api_key = os.getenv("COMPOSIO_API_KEY", "")
        self.base_url = "https://backend.composio.dev/api/v3"
        self.client: Optional[Composio] = None
        if self.api_key:
            self.client = Composio(api_key=self.api_key)
        self._shown: tuple = ([], 0.0)  # the catalogue as last shown, and when it was read
        self._renewing: Optional[asyncio.Task] = None
    
    async def fetch_auth_configs(self, strict: bool = False) -> List[Dict]:
        """
        strict: raise when Composio can't answer, instead of returning nothing.
        Fetch all auth configs from Composio API.
        These are the toolkits configured in your Composio dashboard.
        """
        if not self.api_key:
            return []
        
        # Check cache first (5 min TTL)
        cached = await redis_client.get("composio_auth_configs")
        if cached:
            return cached
        
        try:
            async with httpx.AsyncClient() as client:
                items, cursor = [], None
                while True:  # one page at a time
                    response = await client.get(
                        f"{self.base_url}/auth_configs",
                        params={"limit": 100, **({"cursor": cursor} if cursor else {})},
                        headers={"x-api-key": self.api_key},
                        timeout=10.0
                    )
                    if response.status_code != 200:
                        raise ConnectionError(f"HTTP {response.status_code}")
                    data = response.json()
                    items += data.get("items") or []
                    cursor = data.get("next_cursor")
                    if not cursor or not data.get("items"):
                        break

                # Transform to simpler format
                configs = []
                for item in items:
                    toolkit = item.get("toolkit", {})
                    toolkit_slug = toolkit.get("slug", "").lower()
                    
                    configs.append({
                        "id": item.get("id"),
                        "name": item.get("name"),
                        "toolkit": toolkit_slug,
                        "toolkit_logo": toolkit.get("logo"),
                        "auth_scheme": item.get("auth_scheme"),
                        "status": item.get("status"),
                        "is_composio_managed": item.get("is_composio_managed", False),
                        "connections_count": item.get("no_of_connections", 0),
                    })
                
                # Cache for 5 minutes
                await redis_client.set("composio_auth_configs", configs, ttl=300)
                
                return configs
                
        except Exception as e:
            print(f"WARNING: Sign-in setups not loaded: {type(e).__name__} {str(e)[:100]}")
            if strict:
                raise
            return []


    def _get_env_enabled_toolkits(self) -> Dict[str, str]:
        """
        Scan all COMPOSIO_AUTH_* env vars with a non-empty value.
        Returns {toolkit_name: auth_config_id}, fully dynamic.
        """
        enabled = {}
        for key, value in os.environ.items():
            if key.startswith("COMPOSIO_AUTH_") and value.strip():
                toolkit_key = key.removeprefix("COMPOSIO_AUTH_").lower()
                enabled[toolkit_key] = value.strip()
        return enabled

    def _get_env_upcoming_toolkits(self) -> List[str]:
        """
        Scan all COMPOSIO_AUTH_* env vars with an empty value.
        Returns list of upcoming toolkit names (coming soon).
        """
        upcoming = []
        for key, value in os.environ.items():
            if key.startswith("COMPOSIO_AUTH_") and not value.strip():
                toolkit_key = key.removeprefix("COMPOSIO_AUTH_").lower()
                upcoming.append(toolkit_key)
        return upcoming

    
    async def get_available_toolkits(self) -> List[Dict]:
        """Get list of available toolkits from auth configs"""
        configs = await self.fetch_auth_configs()
        env_toolkits = self._get_env_enabled_toolkits()

        # Only return configs that are ENABLED on Composio AND have a key in .env
        return [
            {
                "name": c.get("toolkit"),
                "label": c.get("name") or c.get("toolkit", "").replace("_", " ").title(),
                "logo": c.get("toolkit_logo"),
                "auth_config_id": c.get("id"),
                "auth_scheme": c.get("auth_scheme"),
                "status": c.get("status"),
            }
            for c in configs
            if c.get("status") == "ENABLED" and c.get("id") in env_toolkits.values()
        ]
        
    async def get_auth_config_id(self, toolkit: str) -> Optional[str]:
        """Sign-in setup for an app: the one named in .env first, then any other enabled one"""
        slug = toolkit.lower()
        mine = [c for c in await self.fetch_auth_configs() if c.get("toolkit") == slug and c.get("status") == "ENABLED"]
        preferred = set(self._get_env_enabled_toolkits().values())
        mine.sort(key=lambda c: c.get("id") not in preferred)
        return mine[0]["id"] if mine else None

    async def find_app(self, toolkit: str) -> Optional[Dict]:
        slug = toolkit.lower()
        return next((a for a in await self.catalog() if a["slug"] == slug), None)

    async def catalog(self) -> List[Dict]:
        """Every app, with how to connect it and whether it is open to all or on request"""
        apps = await app_catalog.load(self.client)
        ready = {c["toolkit"] for c in await self.fetch_auth_configs() if c.get("status") == "ENABLED"}
        return app_catalog.open_or_request(apps, ready, await integration_requests.added_names())

    async def catalog_page(self) -> List[Dict]:
        """The catalogue for showing: answered from memory and renewed in the background, so nobody waits for Composio."""
        apps, at = self._shown
        if not apps:
            return await self._renew_catalog()
        if time.time() - at > 300 and (self._renewing is None or self._renewing.done()):
            self._renewing = asyncio.create_task(self._renew_catalog())
        return apps

    async def _renew_catalog(self) -> List[Dict]:
        try:
            apps = await self.catalog()
        except Exception as e:
            if not self._shown[0]:
                raise
            print(f"WARNING: Integration list not renewed: {type(e).__name__}")
            apps = []
        self._shown = (apps or self._shown[0], time.time())
        return self._shown[0]

    async def _create_auth_config(self, app: Dict) -> Optional[str]:
        """First time anyone picks this app: set up its sign-in. No user's credentials are stored in it."""
        if app["how"] == "setup":
            return None
        async with redis_client.shared_lock(f"auth_config:{app['slug']}", wait=30):
            await redis_client.delete("composio_auth_configs")
            await self.fetch_auth_configs(strict=True)  # "couldn't look" must not be taken for "none exists"
            existing = await self.get_auth_config_id(app["slug"])
            if existing:
                return existing
            if app["how"] == "key":
                options = {"type": "use_custom_auth", "auth_scheme": app_catalog.key_scheme(app["schemes"]), "credentials": {}}
            else:
                options = {"type": "use_composio_managed_auth"} if app["managed"] else \
                    {"type": "use_custom_auth", "auth_scheme": "DCR_OAUTH", "credentials": {}}
            created = await asyncio.to_thread(self.client.auth_configs.create, app["slug"], options)
            await redis_client.delete("composio_auth_configs")
            print(f"Sign-in set up for {app['slug']}")
            return created.id

    async def initiate_connection(
        self,
        user_id: str,
        toolkit: str,
        callback_url: str
    ) -> Dict:
        """
        Initiate tool connection using Composio Connect Link.
        Returns redirect URL for user to complete OAuth.
        """
        if not self.client:
            return {"error": "Composio not configured. Set COMPOSIO_API_KEY."}
        
        toolkit = toolkit.lower()
        app = await self.find_app(toolkit)
        name = app["name"] if app else toolkit
        try:
            auth_config_id = await self.get_auth_config_id(toolkit)
            if not auth_config_id and not app:
                return {"error": f"There is no integration called {toolkit}."}
            if not auth_config_id and app["access"] == "request":
                return {"error": f"{name} is available on request. Request it on the Integrations page."}
            if not auth_config_id and app["how"] == "none":
                await self._save_connection_to_db(self._no_auth_id(user_id, toolkit), user_id, toolkit, "", "active")
                return {"connected": True, "toolkit": toolkit}
            auth_config_id = auth_config_id or await self._create_auth_config(app)
            if not auth_config_id:
                return {"error": f"{name} is available on request. Request it on the Integrations page."}
            # Use Connect Link for hosted authentication
            connection_request = await asyncio.to_thread(
                self.client.connected_accounts.link,
                user_id=user_id,
                auth_config_id=auth_config_id,
                callback_url=callback_url
            )
            
            # Store pending connection in database
            await self._save_connection_to_db(
                connection_id=connection_request.id,
                user_id=user_id,
                toolkit=toolkit,
                auth_config_id=auth_config_id,
                status="pending"
            )
            
            return {
                "redirect_url": connection_request.redirect_url,
                "connection_id": connection_request.id,
                "toolkit": toolkit
            }
            
        except Exception as e:
            print(f"ERROR: Could not start connecting {toolkit}: {type(e).__name__} {str(e)[:200]}")
            return {"error": f"{name} couldn't be connected just now. Please try again."}
    
    async def _save_connection_to_db(
        self,
        connection_id: str,
        user_id: str,
        toolkit: str,
        auth_config_id: str,
        status: str = "active"
    ):
        """Save or update tool connection in database"""
        # Clean toolkit name - extract slug if it's an object representation
        toolkit_clean = toolkit.lower()
        if "slug='" in toolkit_clean:
            # Extract slug from "itemtoolkit(slug='gmail')" format
            import re
            match = re.search(r"slug='([^']+)'", toolkit_clean)
            if match:
                toolkit_clean = match.group(1)
        
        try:
            async with async_session() as session:
                # Check if connection exists
                # One save at a time per user and app: a double click must not leave two rows
                await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"{user_id}:{toolkit_clean}"))))
                rows = (await session.execute(
                    select(ToolConnection).where(
                        ToolConnection.user_id == user_id,
                        ToolConnection.toolkit == toolkit_clean
                    ).order_by(ToolConnection.connected_at.desc())
                )).scalars().all()
                existing = next((r for r in rows if r.id == connection_id), rows[0] if rows else None)
                for extra in rows:
                    if extra is not existing:
                        await session.delete(extra)
                await session.flush()
                
                # Use naive datetime for DB (no timezone)
                now = utcnow()
                
                if existing:
                    # Update existing
                    if existing.id != connection_id or existing.status != status:
                        existing.connected_at = now
                    existing.id = connection_id
                    existing.auth_config_id = auth_config_id or existing.auth_config_id
                    existing.status = status
                else:
                    # Create new
                    connection = ToolConnection(
                        id=connection_id,
                        user_id=user_id,
                        toolkit=toolkit_clean,
                        auth_config_id=auth_config_id,
                        status=status,
                        connected_at=now
                    )
                    session.add(connection)
                
                await session.commit()
        except Exception as e:
            print(f"Error saving connection to DB: {e}")
    
    async def get_user_connections(self, user_id: str) -> List[Dict]:
        """Get user's active connections from DB and sync with Composio"""
        # First get from database
        db_connections = await self._get_connections_from_db(user_id)
        
        # Then sync with Composio to update statuses
        if self.client:
            try:
                accounts, cursor = [], None
                while True:  # one page at a time
                    page = await asyncio.to_thread(
                        self.client.connected_accounts.list,
                        user_ids=[user_id],
                        statuses=["ACTIVE"],
                        **({"cursor": cursor} if cursor else {})
                    )
                    accounts += page.items
                    cursor = getattr(page, "next_cursor", None)
                    if not isinstance(cursor, str) or not cursor or not page.items:
                        break
                live = set()

                # Update DB with Composio status
                for c in accounts:
                    # Try to extract toolkit name
                    toolkit = None
                    
                    # Try toolkit.slug first (nested object)
                    if hasattr(c, 'toolkit') and c.toolkit:
                        if hasattr(c.toolkit, 'slug'):
                            toolkit = c.toolkit.slug
                        elif isinstance(c.toolkit, dict):
                            toolkit = c.toolkit.get('slug')
                        elif isinstance(c.toolkit, str):
                            toolkit = c.toolkit
                    
                    # Try other attribute names
                    if not toolkit:
                        for attr in ['app_name', 'appName', 'app']:
                            if hasattr(c, attr):
                                val = getattr(c, attr)
                                if val:
                                    if hasattr(val, 'slug'):
                                        toolkit = val.slug
                                    elif isinstance(val, str):
                                        toolkit = val
                                    break
                    
                    if not toolkit:
                        toolkit = "unknown"
                    
                    toolkit = toolkit.lower() if isinstance(toolkit, str) else str(toolkit).lower()
                    conn_id = c.id if hasattr(c, 'id') else str(c)
                    if toolkit in live:
                        continue  # a second account for the same app
                    live.add(toolkit)
                    
                    await self._save_connection_to_db(
                        connection_id=conn_id,
                        user_id=user_id,
                        toolkit=toolkit,
                        auth_config_id=getattr(getattr(c, "auth_config", None), "id", "") or "",
                        status="active"
                    )
                
                # Revoked or expired since: the dashboard should offer to connect it again
                for row in db_connections:
                    if row["status"] == "active" and row["toolkit"] not in live and row["id"] != self._no_auth_id(user_id, row["toolkit"]):
                        await self._mark_expired(user_id, row["id"])

                # Return fresh data
                db_connections = await self._get_connections_from_db(user_id)
                
            except Exception as e:
                print(f"Error syncing with Composio: {e}")
                import traceback
                traceback.print_exc()
        
        return db_connections
    
    async def _mark_expired(self, user_id: str, connection_id: str):
        async with async_session() as session:
            await session.execute(update(ToolConnection).where(
                ToolConnection.id == connection_id, ToolConnection.user_id == user_id,
                ToolConnection.status == "active").values(status="expired"))
            await session.commit()

    async def _get_connections_from_db(self, user_id: str) -> List[Dict]:
        """Get connections from database"""
        try:
            async with async_session() as session:
                result = await session.execute(
                    select(ToolConnection).where(
                        ToolConnection.user_id == user_id
                    )
                )
                connections = result.scalars().all()
                
                return [
                    {
                        "id": c.id,
                        "toolkit": c.toolkit,
                        "status": c.status,
                        "auth_config_id": c.auth_config_id or "",
                        "connected_at": c.connected_at.isoformat() if c.connected_at else None,
                        "last_used_at": c.last_used_at.isoformat() if c.last_used_at else None
                    }
                    for c in connections
                ]
        except Exception as e:
            print(f"Error getting connections from DB: {e}")
            return []
    
    async def disconnect(self, user_id: str, toolkit: str) -> bool:
        """Disconnect a toolkit - revoke on Composio AND remove from DB. False if it is still connected."""
        # 1. Find the connection_id for this user+toolkit
        try:
            async with async_session() as session:
                result = await session.execute(
                    select(ToolConnection).where(
                        ToolConnection.user_id == user_id,
                        ToolConnection.toolkit == toolkit.lower()
                    )
                )
                rows = result.scalars().all()
        except Exception as e:
            print(f"Error looking up connection: {e}")
            return False
    
        # 2. Revoke it on Composio's side too. If that fails the app would still be connected
        # (and come back at the next sync), so nothing is removed here either
        for connection in rows:
            if not self.client or connection.id == self._no_auth_id(user_id, toolkit.lower()):
                continue
            try:
                await asyncio.to_thread(self.client.connected_accounts.delete, connection.id)
                print(f"Revoked Composio connection {connection.id} for {toolkit}")
            except Exception as e:
                if getattr(e, "status_code", None) != 404:  # 404: already gone
                    print(f"WARNING: Could not revoke Composio connection {connection.id}: {type(e).__name__} {str(e)[:120]}")
                    return False

        # 3. Remove the local DB row
        try:
            async with async_session() as session:
                await session.execute(
                    delete(ToolConnection).where(
                        ToolConnection.user_id == user_id,
                        ToolConnection.toolkit == toolkit.lower()
                    )
                )
                await session.commit()
                return True
        except Exception as e:
            print(f"Error disconnecting: {e}")
            return False
    
    # ── single connections (always checked against the owner) ────────────────

    async def list_connections(self, user_id: str) -> List[Dict]:
        return await self.get_user_connections(user_id)

    async def _owned(self, user_id: str, connection_id: str) -> Optional[Dict]:
        rows = await self._get_connections_from_db(user_id)
        return next((c for c in rows if c["id"] == connection_id), None)

    async def get_connection(self, user_id: str, connection_id: str) -> Optional[Dict]:
        return await self._owned(user_id, connection_id)

    async def delete_connection(self, user_id: str, connection_id: str) -> bool:
        conn = await self._owned(user_id, connection_id)
        return await self.disconnect(user_id, conn["toolkit"]) if conn else False

    async def refresh_connection(self, user_id: str, connection_id: str) -> Optional[Dict]:
        """Ask Composio to renew the credentials. redirect_url is set when the user must sign in again."""
        conn = await self._owned(user_id, connection_id)
        if not conn or not self.client:
            return None
        try:
            res = await asyncio.to_thread(self.client.connected_accounts.refresh, connection_id)
        except Exception as e:
            print(f"Error refreshing connection: {e}")
            return None
        return {**conn, "status": str(getattr(res, "status", conn["status"])).lower(),
                "redirect_url": getattr(res, "redirect_url", None)}

    async def get_connection_status(self, user_id: str, toolkit: str) -> str:
        """active, pending, ... or not_connected"""
        rows = [c for c in await self.get_user_connections(user_id) if c["toolkit"] == toolkit.lower()]
        if any(c["status"] == "active" for c in rows):
            return "active"
        return rows[0]["status"] if rows else "not_connected"

    async def connected_apps(self, user_id: str, only_active: bool = False) -> set:
        """Toolkit slugs this user has connected. Empty when unknown: then nothing is filtered."""
        return {c["toolkit"] for c in await self._get_connections_from_db(user_id)
                if c["status"] in (("active",) if only_active else ("active", "pending")) and c["toolkit"] != "unknown"}

    async def update_connection_last_used(self, user_id: str, toolkit: str):
        """Update last_used_at timestamp for a connection"""
        try:
            async with async_session() as session:
                result = await session.execute(
                    select(ToolConnection).where(
                        ToolConnection.user_id == user_id,
                        ToolConnection.toolkit == toolkit.lower()
                    )
                )
                connection = result.scalars().first()
                
                if connection:
                    connection.last_used_at = datetime.now(timezone.utc)
                    await session.commit()
        except Exception as e:
            print(f"Error updating last_used: {e}")
    
    async def refresh_cache(self) -> List[Dict]:
        """Force refresh auth configs cache"""
        await redis_client.delete("composio_auth_configs")
        return await self.fetch_auth_configs()

    # ── one tool server per user ────────────────────────────────────────────

    @staticmethod
    def _no_auth_id(user_id: str, toolkit: str) -> str:
        """Local id for apps that need no sign-in, so Composio holds no connection for them"""
        return "noauth-" + hashlib.sha256(f"{user_id}:{toolkit}".encode()).hexdigest()[:24]

    async def agent_connections(self, user_id: str) -> List[Dict]:
        """The user's working connections: [{"toolkit", "auth_config_id"?}]"""
        rows = await self._get_connections_from_db(user_id)

        def unclear(r):  # sign-in just finished, or saved by an older version
            return r["status"] == "pending" or (not r["auth_config_id"] and not r["id"].startswith("noauth-"))

        if any(unclear(r) for r in rows):
            await redis_client._ensure_connected()
            if await redis_client.client.set(f"connections_synced:{user_id}", "1", nx=True, ex=30):
                rows = await self.get_user_connections(user_id)
        out = {}
        for r in rows:
            if r["status"] == "active" and r["toolkit"] != "unknown" and not unclear(r):
                out[r["toolkit"]] = {"toolkit": r["toolkit"], **({"auth_config_id": r["auth_config_id"]} if r["auth_config_id"] else {})}
        return [out[t] for t in sorted(out)]

    @staticmethod
    def fingerprint(connections: List[Dict]) -> str:
        return hashlib.sha256(json.dumps(connections, sort_keys=True).encode()).hexdigest()[:16]

    async def ensure_user_mcp_server(self, user_id: str, connections: List[Dict]) -> str:
        """The user's own MCP server, holding exactly the apps they connected. Changed only when those change."""
        if not self.client:
            raise Exception("Composio not configured. Set COMPOSIO_API_KEY.")
        key, wanted = f"mcp_server:{user_id}", self.fingerprint(connections)
        cached = await redis_client.get(key)
        if cached and cached.get("fingerprint") == wanted:
            return cached["server_id"]
        name = "cpaa-" + hashlib.sha256(user_id.encode()).hexdigest()[:20]

        def apply() -> str:
            server_id = (cached or {}).get("server_id") or next(
                (i.id for i in self.client.mcp.list(name=name)["items"] if i.name == name), None)
            if server_id:
                try:
                    self.client.mcp.update(server_id, toolkits=connections)
                    return server_id
                except Exception as e:  # deleted in the Composio dashboard, for example
                    print(f"WARNING: Tool server not updated, creating a new one: {type(e).__name__}")
            return self.client.mcp.create(name, toolkits=connections).id

        server_id = await asyncio.to_thread(apply)
        await redis_client.set(key, {"fingerprint": wanted, "server_id": server_id}, ttl=None)
        print(f"Tool server ready with {len(connections)} app(s)")
        return server_id


composio_service = ComposioService()
