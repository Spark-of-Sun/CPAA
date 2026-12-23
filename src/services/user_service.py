"""User profiles, preferences and agent sessions (PostgreSQL)."""
from datetime import datetime
from typing import Dict, List, Optional

from sqlalchemy import delete, func, select

from src.database import async_session
from src.models.db_models import AgentSession, ToolConnection, User


def session_id_for(user_id: str) -> str:
    """Must match AgentManager's session naming: one running conversation per user."""
    return f"user-{user_id.replace('|', '_').replace(':', '_')}"


async def free_email(session, user_id: str, email: Optional[str]) -> Optional[str]:
    """The address, unless another account already has it. The same person signing in another way
    (Google, then a password) gets a second id, and addresses are unique."""
    if email and (await session.execute(select(User.id).where(
            func.lower(User.email) == email.lower(), User.id != user_id))).scalars().first():
        return None
    return email


class UserService:
    async def get_user(self, user_id: str) -> Optional[Dict]:
        async with async_session() as s:
            u = await s.get(User, user_id)
            if not u:
                return None
            tools = (await s.execute(select(ToolConnection.toolkit).where(
                ToolConnection.user_id == user_id, ToolConnection.status == "active"))).scalars().all()
        return {
            "user_id": u.id,
            "phone_number": u.whatsapp_number or "",
            "name": u.name,
            "email": u.email,
            "picture": u.picture,
            "preferences": u.preferences or {},
            "connected_tools": sorted(set(tools)),
            "created_at": u.created_at.isoformat() if u.created_at else None,
            "updated_at": u.updated_at.isoformat() if u.updated_at else None,
        }

    async def ensure_user(self, user_id: str, name: Optional[str] = None, email: Optional[str] = None) -> Dict:
        async with async_session() as s:
            if not await s.get(User, user_id):
                s.add(User(id=user_id, name=name, email=await free_email(s, user_id, email), preferences={}))
                await s.commit()
        return await self.get_user(user_id)

    async def update_preferences(self, user_id: str, preferences: Dict) -> Dict:
        await self.ensure_user(user_id)
        async with async_session() as s:
            u = await s.get(User, user_id)
            u.preferences = {**(u.preferences or {}), **preferences}  # new dict, so SQLAlchemy sees the change
            await s.commit()
            return u.preferences

    async def record_activity(self, user_id: str) -> Optional[str]:
        """Count one chat message and return the user's name. Best effort: never blocks a reply."""
        try:
            sid, now = session_id_for(user_id), datetime.utcnow()
            async with async_session() as s:
                u = await s.get(User, user_id)
                if not u:
                    return None
                name = u.name
                u.last_active_at = now
                row = await s.get(AgentSession, sid)
                if row:
                    row.message_count = (row.message_count or 0) + 1
                    row.last_activity_at = now
                else:
                    s.add(AgentSession(id=sid, user_id=user_id, session_type="whatsapp", message_count=1,
                                       created_at=now, last_activity_at=now))
                await s.commit()
            return name
        except Exception as e:
            print(f"WARNING: Session activity not recorded: {type(e).__name__}")
            return None

    async def get_user_sessions(self, user_id: str) -> List[Dict]:
        async with async_session() as s:
            rows = (await s.execute(select(AgentSession).where(AgentSession.user_id == user_id))).scalars().all()
        return [{
            "session_id": r.id,
            "session_type": r.session_type,
            "message_count": r.message_count or 0,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "last_activity_at": r.last_activity_at.isoformat() if r.last_activity_at else None,
        } for r in rows]

    async def delete_session(self, user_id: str, session_id: str) -> bool:
        async with async_session() as s:
            res = await s.execute(delete(AgentSession).where(
                AgentSession.id == session_id, AgentSession.user_id == user_id))
            await s.commit()
        return res.rowcount > 0


user_service = UserService()
