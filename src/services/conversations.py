"""Chat history in PostgreSQL (encrypted). The agent's working context is only the last
10 messages; this is the long record behind it, searchable with search_chat_history."""
import re
from datetime import timedelta
from typing import Dict, List, Optional

from sqlalchemy import delete, select

from src.clock import utcnow
from src.config import settings
from src.database import async_session, read_session
from src.models.db_models import ConversationMessage
from src.services.triggers.crypto import seal, unseal

SEARCH_LAST = 1000


async def record(user_id: str, user_text: str, reply: str):
    """Best effort: a storage problem never blocks the reply."""
    try:
        now = utcnow()
        async with async_session() as s:
            s.add(ConversationMessage(user_id=user_id, role="user", content=seal(user_text), created_at=now))
            await s.flush()  # keeps question before answer
            s.add(ConversationMessage(user_id=user_id, role="assistant", content=seal(reply), created_at=now))
            await s.commit()
    except Exception as e:
        print(f"WARNING: Conversation not saved: {type(e).__name__}")


async def list_messages(user_id: str, limit: int = 50, before_id: Optional[int] = None) -> List[Dict]:
    """Newest first."""
    q = select(ConversationMessage).where(ConversationMessage.user_id == user_id)
    if before_id:
        q = q.where(ConversationMessage.id < before_id)
    async with read_session() as s:
        rows = (await s.execute(q.order_by(ConversationMessage.id.desc()).limit(limit))).scalars().all()
    return [{"id": r.id, "role": r.role, "content": unseal(r.content) or "(could not be decrypted)",
             "created_at": r.created_at.isoformat() + "Z"} for r in rows]


async def search(user_id: str, query: str, limit: int = 8) -> List[Dict]:
    return best_matches(await list_messages(user_id, SEARCH_LAST), query, limit)


def best_matches(messages: List[Dict], query: str, limit: int = 8) -> List[Dict]:
    words = {w for w in re.findall(r"\w+", query.lower()) if len(w) > 2}
    scored = []
    for m in messages:
        found = sum(1 for w in words if w in m["content"].lower())
        if found:
            scored.append((found, m["id"], m))
    return [m for _, _, m in sorted(scored, key=lambda x: (-x[0], -x[1]))[:limit]]


async def delete_all(user_id: str) -> int:
    async with async_session() as s:
        res = await s.execute(delete(ConversationMessage).where(ConversationMessage.user_id == user_id))
        await s.commit()
    return res.rowcount


async def purge_old():
    cutoff = utcnow() - timedelta(days=settings.conversation_retention_days)
    async with async_session() as s:
        await s.execute(delete(ConversationMessage).where(ConversationMessage.created_at < cutoff))
        await s.commit()
