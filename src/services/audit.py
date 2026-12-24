"""Audit log: one row per significant action. Failures never break the action itself."""
from datetime import timedelta
from typing import Dict, List, Optional

from sqlalchemy import delete, select

from src.clock import utcnow
from src.config import settings
from src.database import async_session, read_session
from src.models.db_models import AuditLog


async def record(user_id: Optional[str], action: str, target: Optional[str] = None, outcome: str = "success"):
    """Don't pass message bodies, tokens or codes: only names and ids belong here."""
    if not user_id:
        return
    try:
        async with async_session() as s:
            s.add(AuditLog(user_id=user_id, action=action[:100], target=(target or None) and target[:255],
                           outcome=outcome[:20], created_at=utcnow()))
            await s.commit()
    except Exception as e:
        print(f"WARNING: Audit log write failed ({action}): {type(e).__name__}")


async def list_for(user_id: str, limit: int = 50, before_id: Optional[int] = None) -> List[Dict]:
    q = select(AuditLog).where(AuditLog.user_id == user_id)
    if before_id:
        q = q.where(AuditLog.id < before_id)
    async with read_session() as s:
        rows = (await s.execute(q.order_by(AuditLog.id.desc()).limit(limit))).scalars().all()
    return [{"id": r.id, "action": r.action, "target": r.target, "outcome": r.outcome,
             "created_at": r.created_at.isoformat() + "Z"} for r in rows]


async def purge_old():
    """Delete rows older than AUDIT_RETENTION_DAYS (called daily by the task scheduler)."""
    cutoff = utcnow() - timedelta(days=max(366, settings.audit_retention_days))
    async with async_session() as s:
        await s.execute(delete(AuditLog).where(AuditLog.created_at < cutoff))
        await s.commit()
