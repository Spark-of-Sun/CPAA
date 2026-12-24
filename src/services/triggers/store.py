"""Redis storage for trigger items. Every stored value is Fernet-encrypted.

Keys (per user, all under trg:{uid}:):
  items:{toolkit}   ZSET  item id -> timestamp        (retention window)
  data              HASH  item id -> encrypted item   (bodies for the ZSETs)
  batch:{toolkit}   ZSET  item id -> timestamp        (items waiting for the next ranking)
  full              HASH  item id -> encrypted text   (longer text, only until it is ranked)
  medium            HASH  item id -> encrypted item   (shown at the next conversation)
  digest            HASH  item id -> encrypted item   (goes into the daily summary)
  sent              SET   item ids already sent to WhatsApp (never repeat)
  held              LIST  encrypted outgoing texts held while the WhatsApp window is closed
  slack_uid         STR   the user's Slack member ID (for DM/@mention filtering)

Retention: an item is kept if it is among the newest `count` items OR newer than
`minutes` minutes, so whichever rule keeps more wins.
"""
import time
from typing import Dict, List, Optional

from src.services.redis_client import redis_client
from src.services.triggers import crypto
from src.services.triggers.log import tlog

QUEUE_TTL = 48 * 3600        # medium / digest / held
SENT_TTL = 3 * 24 * 3600
SAFETY_TTL = 24 * 3600       # items/data keys expire if a user goes quiet


def _k(uid: str, name: str) -> str:
    return f"trg:{uid}:{name}"


async def _r():
    await redis_client._ensure_connected()
    if not redis_client.client:
        raise RuntimeError("Redis not available")
    return redis_client.client


# ── retention store ─────────────────────────────────────────────────────────

async def add_item(uid: str, item: Dict, count: int, minutes: int) -> bool:
    """Store an item. Returns False if it was already stored (duplicate event)."""
    r = await _r()
    zkey = _k(uid, f"items:{item['toolkit']}")
    await r.hset(_k(uid, "data"), item["id"], crypto.encrypt(item))  # first, so a listed item always has a body
    if not await r.zadd(zkey, {item["id"]: item["ts"]}, nx=True):  # atomic: two servers can't both add it
        return False
    await r.expire(zkey, SAFETY_TTL)
    await r.expire(_k(uid, "data"), SAFETY_TTL)
    await prune(uid, item["toolkit"], count, minutes, keep=item["id"])  # a late one still has to be ranked
    return True


async def prune(uid: str, toolkit: str, count: int, minutes: int, keep: str = "") -> int:
    r = await _r()
    zkey = _k(uid, f"items:{toolkit}")
    nth = await r.zrevrange(zkey, count - 1, count - 1, withscores=True)
    if not nth:  # fewer than `count` items: keep everything
        return 0
    cutoff = min(time.time() - minutes * 60, nth[0][1])
    old = [i for i in await r.zrangebyscore(zkey, "-inf", f"({cutoff}") if i != keep]
    if old:
        await r.zrem(zkey, *old)
        # keep bodies still referenced by a pending batch
        pending = set(await r.zrange(_k(uid, f"batch:{toolkit}"), 0, -1))
        drop = [i for i in old if i not in pending]
        if drop:
            await r.hdel(_k(uid, "data"), *drop)
        tlog.debug(f"pruned {len(old)} {toolkit} items for {uid}")
    return len(old)


async def get_items(uid: str, ids: List[str]) -> List[Dict]:
    if not ids:
        return []
    r = await _r()
    raw = await r.hmget(_k(uid, "data"), ids)
    return [x for x in (crypto.decrypt(v) for v in raw if v) if x]


async def save_ratings(uid: str, rated: List[Dict]):
    """Put the priority on the stored items, for the Alerts page. Items pruned in the meantime stay gone."""
    for item in await get_items(uid, [i["id"] for i in rated]):
        rating = next(i for i in rated if i["id"] == item["id"])
        r = await _r()
        await r.hset(_k(uid, "data"), item["id"], crypto.encrypt({**item, "priority": rating["priority"], "reason": rating.get("reason", "")}))


async def recent(uid: str, toolkits: Optional[List[str]] = None, limit: int = 30) -> List[Dict]:
    """Newest stored items across toolkits (decrypted)."""
    r = await _r()
    if toolkits is None:
        toolkits = [k.rpartition(":items:")[2] async for k in r.scan_iter(_k(uid, "items:*"))]
    pairs = []
    for t in toolkits:
        pairs += await r.zrevrange(_k(uid, f"items:{t}"), 0, limit - 1, withscores=True)
    ids = [i for i, _ in sorted(pairs, key=lambda p: -p[1])[:limit]]
    return await get_items(uid, ids)


# ── chat batches ────────────────────────────────────────────────────────────

async def batch_add(uid: str, toolkit: str, item: Dict, full: str = "") -> int:
    """Queue an item for the next ranking. Returns how many are waiting for this toolkit."""
    r = await _r()
    if full and full != item.get("text"):
        await r.hset(_k(uid, "full"), item["id"], crypto.encrypt(full))
        await r.expire(_k(uid, "full"), SAFETY_TTL)
    key = _k(uid, f"batch:{toolkit}")
    await r.zadd(key, {item["id"]: time.time()})
    await r.expire(key, SAFETY_TTL)
    return await r.zcard(key)


async def batch_age(uid: str, toolkit: str) -> Optional[float]:
    r = await _r()
    first = await r.zrange(_k(uid, f"batch:{toolkit}"), 0, 0, withscores=True)
    return time.time() - first[0][1] if first else None


async def batch_peek(uid: str, toolkits: List[str]) -> List[Dict]:
    """Everything waiting, with full text. Items stay queued until batch_done, so a crash loses nothing."""
    r = await _r()
    items = []
    for t in toolkits:
        ids = await r.zrange(_k(uid, f"batch:{t}"), 0, -1)
        got = await get_items(uid, ids)
        missing = set(ids) - {i["id"] for i in got}
        if missing:  # expired or unreadable: nothing left to rank
            await r.zrem(_k(uid, f"batch:{t}"), *missing)
        items += got
    if items:
        for it, raw in zip(items, await r.hmget(_k(uid, "full"), [i["id"] for i in items])):
            it["full"] = (crypto.decrypt(raw) if raw else None) or it.get("text") or ""
    return items


async def batch_done(uid: str, items: List[Dict]):
    r = await _r()
    for it in items:
        await r.zrem(_k(uid, f"batch:{it['toolkit']}"), it["id"])
    if items:
        await r.hdel(_k(uid, "full"), *[i["id"] for i in items])


async def batch_keys() -> List[tuple]:
    """(uid, toolkit) for every non-empty batch."""
    r = await _r()
    out = []
    async for k in r.scan_iter("trg:*:batch:*"):
        _, rest = k.split(":", 1)
        uid, _, toolkit = rest.rpartition(":batch:")
        out.append((uid, toolkit))
    return out


# ── queues: medium / digest / sent / held ───────────────────────────────────

async def queue_put(uid: str, name: str, item: Dict):
    r = await _r()
    await r.hset(_k(uid, name), item["id"], crypto.encrypt(item))
    await r.expire(_k(uid, name), QUEUE_TTL)


async def queue_take(uid: str, name: str, ids: Optional[List[str]] = None) -> List[Dict]:
    """Remove and return items (all, or just `ids`)."""
    r = await _r()
    key = _k(uid, name)
    data = await r.hgetall(key)
    if ids is not None:
        data = {k: v for k, v in data.items() if k in set(ids)}
    if data:
        await r.hdel(key, *data.keys())
    items = [x for x in (crypto.decrypt(v) for v in data.values()) if x]
    return sorted(items, key=lambda i: i.get("ts", 0))


async def queue_peek(uid: str, name: str) -> List[Dict]:
    r = await _r()
    items = [x for x in (crypto.decrypt(v) for v in (await r.hvals(_k(uid, name)))) if x]
    return sorted(items, key=lambda i: i.get("ts", 0))


async def mark_sent(uid: str, ids: List[str]):
    if not ids:
        return
    r = await _r()
    await r.sadd(_k(uid, "sent"), *ids)
    await r.expire(_k(uid, "sent"), SENT_TTL)


async def claim_send(uid: str, item_id: str) -> bool:
    """True for whoever gets to send this item; False if it was sent, or is being sent elsewhere"""
    r = await _r()
    first = bool(await r.sadd(_k(uid, "sent"), item_id))
    await r.expire(_k(uid, "sent"), SENT_TTL)
    return first


async def unclaim(uid: str, ids: List[str]):
    if ids:
        await (await _r()).srem(_k(uid, "sent"), *ids)


async def was_sent(uid: str, item_id: str) -> bool:
    r = await _r()
    return bool(await r.sismember(_k(uid, "sent"), item_id))


async def hold(uid: str, text: str):
    r = await _r()
    await r.rpush(_k(uid, "held"), crypto.encrypt({"text": text, "ts": time.time()}))
    await r.expire(_k(uid, "held"), QUEUE_TTL)


async def take_held(uid: str) -> List[str]:
    r = await _r()
    key = _k(uid, "held")
    raw = await r.lrange(key, 0, -1)
    await r.delete(key)
    return [x["text"] for x in (crypto.decrypt(v) for v in raw) if x]


async def count_held(uid: str) -> int:
    r = await _r()
    return await r.llen(_k(uid, "held"))


# ── small key/value helpers ─────────────────────────────────────────────────

async def get_str(key: str) -> Optional[str]:
    return await (await _r()).get(key)


async def set_str(key: str, value: str, ttl: Optional[int] = None):
    await (await _r()).set(key, value, ex=ttl)


async def set_once(key: str, ttl: int) -> bool:
    """True the first time for this key (within ttl)."""
    return bool(await (await _r()).set(key, "1", nx=True, ex=ttl))


async def clear_toolkit(uid: str, toolkit: str):
    r = await _r()
    zkey = _k(uid, f"items:{toolkit}")
    ids = await r.zrange(zkey, 0, -1)
    if ids:
        await r.hdel(_k(uid, "data"), *ids)
        await r.hdel(_k(uid, "full"), *ids)
    await r.delete(zkey, _k(uid, f"batch:{toolkit}"))
    for name in ("medium", "digest"):
        await queue_take(uid, name, ids=[i["id"] for i in await queue_peek(uid, name) if i.get("toolkit") == toolkit])


async def incr(key: str, ttl: int) -> int:
    r = await _r()
    n = await r.incr(key)
    await r.expire(key, ttl)
    return n


async def drop(*keys: str):
    await (await _r()).delete(*keys)
