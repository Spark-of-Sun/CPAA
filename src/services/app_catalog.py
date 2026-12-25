"""Every app Composio offers: the open ones first, best first, then the others as Composio sorts them.

`access` says who can connect it (see open_or_request):
  open      anyone, right away: the apps in open_apps.txt (the first APP_CATALOG_LIMIT, 500 by default) and those added since
  request   on request: all the others

`how` says what connecting takes:
  sign_in   the app's own sign-in page; set up automatically
  key       the user pastes an API key or login on Composio's page
  none      nothing: ready to use
  setup     the app needs developer credentials first (an auth config in the Composio dashboard)
"""
import asyncio
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Set

from src.services.redis_client import redis_client

LIMIT = int(os.getenv("APP_CATALOG_LIMIT") or 500)
CACHE_KEY = "app_catalog:v3"
CACHE_TTL = 24 * 3600
PAGE = 1000
OPEN_APPS = [slug for line in (Path(__file__).parent / "open_apps.txt").read_text(encoding="utf-8").splitlines()
             if not line.startswith("#") for slug in line.split()]
KEY_SCHEMES = ("API_KEY", "BEARER_TOKEN", "BASIC", "BASIC_WITH_JWT")

_FILLER = {"a", "an", "the", "any", "some", "app", "apps", "tool", "tools", "service", "services", "integration", "for"}

_memory: Dict[str, List[Dict]] = {}
_lock = asyncio.Lock()
_retry_at = 0.0  # after a failure, wait a minute before asking Composio again


def how_to_connect(schemes: List[str], managed: List[str]) -> str:
    schemes = [s.upper() for s in schemes or []]
    if managed or "DCR_OAUTH" in schemes:  # Composio's own sign-in app, or one registered on the spot
        return "sign_in"
    if "NO_AUTH" in schemes:
        return "none"
    if any(s in schemes for s in KEY_SCHEMES):
        return "key"
    return "setup"


def key_scheme(schemes: List[str]) -> Optional[str]:
    return next((s for s in KEY_SCHEMES if s in schemes), None)


def _entry(t) -> Dict:
    meta = t.meta
    schemes = [s.upper() for s in t.auth_schemes or []]
    return {
        "slug": t.slug.lower(),
        "name": t.name,
        "description": " ".join((meta.description or "").split())[:160],
        "logo": meta.logo if str(meta.logo or "").startswith("https://") else "",
        "categories": [c.name for c in meta.categories or []][:3],
        "tools": int(meta.tools_count or 0),
        "how": how_to_connect(schemes, t.composio_managed_auth_schemes or []),
        "schemes": schemes,
        "managed": bool(t.composio_managed_auth_schemes),
    }


def _fetch(client) -> List[Dict]:
    items, cursor = [], None
    while True:
        page = client.toolkits.list(limit=PAGE, sort_by="usage", managed_by="all", cursor=cursor)
        items += [_entry(t) for t in page.items if (t.meta.tools_count or 0) > 0]
        cursor = page.next_cursor
        if not cursor or not page.items:
            return items


async def load(client) -> List[Dict]:
    """The apps, most used first. Cached for a day; empty when Composio can't be reached."""
    global _retry_at
    cached = await redis_client.get(CACHE_KEY)
    if cached:
        _memory["apps"] = cached
        return cached
    if not client or time.time() < _retry_at:
        return _memory.get("apps", [])
    async with _lock:
        cached = await redis_client.get(CACHE_KEY)
        if cached:
            return cached
        if time.time() < _retry_at:
            return _memory.get("apps", [])
        try:
            apps = await asyncio.to_thread(_fetch, client)
        except Exception as e:
            _retry_at = time.time() + 60
            print(f"WARNING: App catalogue not loaded: {type(e).__name__} {str(e)[:120]}")
            return _memory.get("apps", [])
        _memory["apps"] = apps
        await redis_client.set(CACHE_KEY, apps, ttl=CACHE_TTL)
        print(f"App catalogue: {len(apps)} apps")
        return apps


def plain(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


def open_or_request(apps: List[Dict], ready: Set[str], added: Set[str]) -> List[Dict]:
    """Sets `access`. ready: slugs with sign-in set up in Composio. added: names of requested apps that were added."""
    added = {plain(n) for n in added}
    place = {slug: n for n, slug in enumerate(OPEN_APPS)}
    out, base = [], 0  # base: the first LIMIT chosen apps that work without setup; ready and added ones come on top
    for a in sorted(apps, key=lambda a: place.get(a["slug"], len(place))):
        how = "sign_in" if a["how"] == "setup" and a["slug"] in ready else a["how"]
        in_base = a["slug"] in place and a["how"] != "setup" and base < LIMIT
        base += in_base
        listed = in_base or a["slug"] in ready or plain(a["name"]) in added or plain(a["slug"]) in added
        out.append({**a, "how": how, "access": "open" if listed and how != "setup" else "request"})
    return out


def same_name(app: Dict, name: str) -> bool:
    """'Zillow' is also 'Zillow MCP', and 'OpenWeather' 'OpenWeather API'"""
    names = {plain(app["name"]), plain(app["slug"])}
    return plain(name) in names | {n.removesuffix("mcp").removesuffix("api") for n in names}


def by_need(text: str) -> str:
    """'a weather app' -> 'weather'"""
    return " ".join(w for w in re.findall(r"\w+", text) if w.lower() not in _FILLER) or text


def search(apps: List[Dict], query: str = "", category: str = "") -> List[Dict]:
    """Name matches first, then descriptions, then categories; otherwise in the order given."""
    if category:
        apps = [a for a in apps if category in a["categories"]]
    q = plain(query)
    if not q:
        return apps
    ranked = []
    for n, a in enumerate(apps):
        name, slug = plain(a["name"]), plain(a["slug"])
        if q in (name, slug):
            rank = 0
        elif name.startswith(q) or slug.startswith(q):
            rank = 1
        elif q in name or q in slug:
            rank = 2
        elif query.lower().strip() in a["description"].lower():
            rank = 3
        elif query.lower().strip() in " ".join(a["categories"]).lower():
            rank = 4  # a category may name more than the app does: Google Maps is in one with "weather"
        else:
            continue
        ranked.append((rank, n, a))
    return [a for _, _, a in sorted(ranked, key=lambda r: r[:2])]


def categories(apps: List[Dict], limit: int = 24) -> List[str]:
    """The biggest categories"""
    count: Dict[str, int] = {}
    for a in apps:
        for c in a["categories"]:
            count[c] = count.get(c, 0) + 1
    return sorted(sorted(count, key=lambda c: -count[c])[:limit])
