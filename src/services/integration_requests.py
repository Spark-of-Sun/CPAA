"""Requests for integrations that can't be connected yet (tables in the `integrations` schema).

Each tool is stored once, however many users ask for it. Setting it to "added" lets everyone connect it.

    python -m src.services.integration_requests list [status]
    python -m src.services.integration_requests show <id>
    python -m src.services.integration_requests set <id> <new|reviewing|planned|added|declined> ["answer for users"]
"""
import asyncio
import getpass
import sys
from typing import Dict, List, Optional, Set

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from src.clock import stamp
from src.database import async_session, read_session
from src.models.db_models import IntegrationRequest, RequestedTool, ToolStatusHistory
from src.services import app_catalog
from src.services.redis_client import redis_client

STATUSES = ("new", "reviewing", "planned", "added", "declined")
IMPORTANCE = ("useful", "important", "essential")
FREQUENCY = ("daily", "weekly", "monthly", "rarely")
MAX_OPEN = 20
ADDED_KEY = "integrations:added"


class RequestError(ValueError):
    pass


def _dict(r: IntegrationRequest, t: RequestedTool) -> Dict:
    """What the user who asked may see: their own details, and the tool's status and answer"""
    return {"id": r.id, "name": t.name, "slug": t.slug, "category": t.category, "status": t.status, "answer": t.answer,
            "decided_at": stamp(t.decided_at),
            "reason": r.reason, "website": r.website, "docs_url": r.docs_url, "importance": r.importance,
            "frequency": r.frequency, "people": r.people, "source": r.source, "created_at": stamp(r.created_at)}


def _url(value: Optional[str]) -> Optional[str]:
    value = (value or "").strip()[:300]
    if not value:
        return None
    if "://" not in value:
        value = "https://" + value
    if not value.lower().startswith(("https://", "http://")) or " " in value:
        raise RequestError("Please check the web address.")
    return value


async def create(user_id: str, name: str, *, reason: Optional[str] = None, website: Optional[str] = None,
                 docs_url: Optional[str] = None, importance: Optional[str] = None, frequency: Optional[str] = None,
                 people: Optional[int] = None, source: str = "dashboard") -> Dict:
    """Asking again for the same tool updates the user's earlier request."""
    name = " ".join((name or "").split())[:100]
    key = app_catalog.plain(name)
    if len(name) < 2 or not key:
        raise RequestError("Which integration would you like?")
    if (importance and importance not in IMPORTANCE) or (frequency and frequency not in FREQUENCY) \
            or (people is not None and not 1 <= people <= 100_000):
        raise RequestError("Please check the details of your request.")
    details = {"reason": (reason or "").strip()[:2000] or None, "website": _url(website), "docs_url": _url(docs_url),
               "importance": importance, "frequency": frequency or None, "people": people}
    listed = next((a for a in await app_catalog.load(None) if key in (app_catalog.plain(a["name"]), app_catalog.plain(a["slug"]))), None)
    tool = {"name": name, "name_key": key}
    if listed:
        tool = {"name": listed["name"][:100], "name_key": app_catalog.plain(listed["name"])[:100], "slug": listed["slug"],
                "category": (listed["categories"] or [None])[0], "how": listed["how"]}

    async with async_session() as s:
        await s.execute(insert(RequestedTool).values(**tool).on_conflict_do_nothing())
        t = (await s.execute(select(RequestedTool).where(RequestedTool.name_key == tool["name_key"]))).scalars().first() \
            or (await s.execute(select(RequestedTool).where(RequestedTool.slug == tool.get("slug")))).scalars().one()
        mine = select(IntegrationRequest).where(IntegrationRequest.user_id == user_id)
        if not (await s.execute(mine.where(IntegrationRequest.tool_id == t.id))).scalars().first():
            still_open = select(func.count()).select_from(IntegrationRequest).join(RequestedTool).where(
                IntegrationRequest.user_id == user_id, RequestedTool.status.in_(("new", "reviewing", "planned")))
            if (await s.execute(still_open)).scalar_one() >= MAX_OPEN:
                raise RequestError(f"You already have {MAX_OPEN} open requests.")
        # Asking again: anything left blank keeps the earlier answer, and a short request in chat changes nothing else
        change = {k: func.coalesce(details[k], getattr(IntegrationRequest, k)) for k in details}
        details = {**details, "importance": importance or "useful", "people": people or 1}
        r_id = (await s.execute(insert(IntegrationRequest).values(tool_id=t.id, user_id=user_id, source=source, **details)
                                .on_conflict_do_update(constraint="uq_requests_tool_user", set_=change)
                                .returning(IntegrationRequest.id))).scalar_one()
        await s.commit()
        r = await s.get(IntegrationRequest, r_id, populate_existing=True)
        await s.refresh(t)
        return _dict(r, t)


async def list_for(user_id: str) -> List[Dict]:
    async with read_session() as s:
        rows = (await s.execute(select(IntegrationRequest, RequestedTool).join(RequestedTool)
                                .where(IntegrationRequest.user_id == user_id)
                                .order_by(IntegrationRequest.id.desc()).limit(100))).all()
    return [_dict(r, t) for r, t in rows]


async def withdraw(user_id: str, request_id: int) -> Optional[str]:
    """Deletes the user's own request. Returns the tool's name, or None if it isn't theirs."""
    async with async_session() as s:
        found = (await s.execute(select(IntegrationRequest, RequestedTool).join(RequestedTool)
                                 .where(IntegrationRequest.id == request_id, IntegrationRequest.user_id == user_id))).first()
        if not found:
            return None
        await s.delete(found[0])
        await s.commit()
        return found[1].name


async def added_names() -> Set[str]:
    """Tools that were added for everyone, by name and by slug"""
    cached = await redis_client.get(ADDED_KEY)
    if cached is not None:
        return set(cached)
    try:
        async with read_session() as s:
            rows = (await s.execute(select(RequestedTool.name, RequestedTool.slug).where(RequestedTool.status == "added"))).all()
        names = [n for row in rows for n in row if n]
    except Exception as e:
        print(f"WARNING: Added integrations not loaded: {type(e).__name__}")
        names = []
    await redis_client.set(ADDED_KEY, names, ttl=60)
    return set(names)


async def set_status(tool_id: int, status: str, answer: Optional[str] = None, by: str = "admin") -> Optional[str]:
    """Applies to everyone who asked. Returns the tool's name."""
    if status not in STATUSES:
        raise RequestError(f"Status must be one of {', '.join(STATUSES)}")
    async with async_session() as s:
        t = await s.get(RequestedTool, tool_id)
        if not t:
            return None
        t.status, t.decided_by = status, by
        if answer is not None:
            t.answer = answer.strip()[:1000] or None
        await s.commit()
        name = t.name
    await redis_client.delete(ADDED_KEY)
    return name


async def _cli(args: List[str]):
    if args[:1] == ["list"] and len(args) <= 2:
        async with read_session() as s:
            rows = (await s.execute(text("SELECT * FROM integrations.demand WHERE CAST(:s AS text) IS NULL OR status = :s"),
                                    {"s": args[1] if len(args) == 2 else None})).mappings().all()
        print(f"{'ID':>5}  {'STATUS':<10} {'REQUESTS':>8} {'PEOPLE':>7} {'ESSENTIAL':>9}  TOOL")
        for r in rows:
            print(f"{r['id']:>5}  {r['status']:<10} {r['requests']:>8} {r['people']:>7} {r['essential']:>9}  {r['name']}"
                  + ("" if r["slug"] else "  (not on Composio)"))
        print(f"{len(rows)} tool(s)")
    elif len(args) == 2 and args[0] == "show" and args[1].isdigit():
        async with read_session() as s:
            t = await s.get(RequestedTool, int(args[1]))
            if not t:
                return print("No tool with that id")
            print(f"{t.name}: {t.status}   Composio: {t.slug or 'not listed'}   connects with: {t.how or 'unknown'}\nAnswer: {t.answer or '-'}\n\nRequests")
            for r in (await s.execute(select(IntegrationRequest).where(IntegrationRequest.tool_id == t.id).order_by(IntegrationRequest.id))).scalars():
                print(f"  {r.created_at:%d %b %Y}  {r.importance}, {r.frequency or 'use not given'}, {r.people} people, {r.source}"
                      f"\n      {r.reason or 'No reason given'}" + "".join(f"\n      {u}" for u in (r.website, r.docs_url) if u))
            print("\nHistory")
            for h in (await s.execute(select(ToolStatusHistory).where(ToolStatusHistory.tool_id == t.id).order_by(ToolStatusHistory.id))).scalars():
                print(f"  {h.created_at:%d %b %Y %H:%M}  {h.old_status or 'start'} > {h.new_status}  by {h.changed_by}" + (f"  “{h.answer}”" if h.answer else ""))
    elif len(args) in (3, 4) and args[0] == "set" and args[1].isdigit() and args[2] in STATUSES:
        name = await set_status(int(args[1]), args[2], args[3] if len(args) == 4 else None, by=getpass.getuser())
        print(f"{name}: {args[2]}" if name else "No tool with that id")
        if name and args[2] == "added":
            async with read_session() as s:
                t = await s.get(RequestedTool, int(args[1]))
            if not t.slug or t.how == "setup":
                print("Note: users can connect it only once its sign-in is set up in the Composio dashboard.")
    else:
        print(__doc__)


if __name__ == "__main__":
    asyncio.run(_cli(sys.argv[1:]))
