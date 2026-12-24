"""Chats on the website. Same Kai as on WhatsApp (memory, tasks, integrations), but every chat has its own
history and approvals, and nothing here is sent to WhatsApp. Titles and messages are encrypted.

A reply can take longer than a web request may last, so send() returns at once, the reply is written in the
background, and the page asks for new messages until `replying` is false."""
import asyncio
import re
import time
import uuid
from datetime import timedelta
from typing import Dict, List, Optional

from sqlalchemy import delete, or_, select, update

from src.clock import utcnow
from src.config import settings
from src.database import async_session
from src.models.db_models import WebChat, WebChatMessage
from src.services import action_guard
from src.services.conversations import SEARCH_LAST, best_matches
from src.services.triggers.crypto import seal, unseal

PAGE = 100
GIVE_UP = timedelta(minutes=6)  # a reply this old was lost, e.g. the server restarted
_running: set = set()           # keeps background tasks from being garbage collected


class ChatError(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status = status


def _background(coro):
    task = asyncio.create_task(coro)
    _running.add(task)
    task.add_done_callback(_running.discard)


def _title(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= 60 else line[:60].rsplit(" ", 1)[0] + "…"


_ASK = "✋ Please confirm:\n\n"


def _for_web(reply: str) -> str:
    """The approval and result texts are written for WhatsApp: drop their emoji and use Markdown bold.
    What is to be approved stays exactly as it is; the page shows it as plain text, with buttons."""
    talk, ask, details = reply.partition(_ASK)
    talk = re.sub(r"^(✅|⚠️) ", "", talk, flags=re.M)
    talk = re.sub(r"(?<![*\w])\*(?![*\s])([^*\n]+?)(?<!\s)\*(?![*\w])", r"**\1**", talk)
    return talk + ("Please confirm:\n\n" + details.rsplit("\n\nReply *yes*", 1)[0] if ask else "")


def _replying(chat: WebChat) -> bool:
    return bool(chat.replying_since and chat.replying_since > utcnow() - GIVE_UP)


def _chat(chat: WebChat) -> Dict:
    return {"id": chat.id, "title": unseal(chat.title) or "Untitled chat", "updated_at": chat.updated_at.isoformat() + "Z"}


def _message(m: WebChatMessage) -> Dict:
    return {"id": m.id, "role": m.role, "content": unseal(m.content) or "(could not be decrypted)",
            "created_at": m.created_at.isoformat() + "Z"}


async def _own(s, user_id: str, chat_id: str) -> WebChat:
    chat = (await s.execute(select(WebChat).where(WebChat.id == chat_id, WebChat.user_id == user_id))).scalar_one_or_none()
    if not chat:
        raise ChatError(404, "This chat doesn't exist any more.")
    return chat


async def list_chats(user_id: str) -> List[Dict]:
    """Latest first."""
    async with async_session() as s:
        rows = (await s.execute(select(WebChat).where(WebChat.user_id == user_id)
                                .order_by(WebChat.updated_at.desc()).limit(200))).scalars().all()
    return [_chat(c) for c in rows]


async def get(user_id: str, chat_id: str, after: int = 0, before: Optional[int] = None) -> Dict:
    """The chat with its latest messages, oldest first. after: only newer ones. before: the page of older ones."""
    from src.services.agent_manager import web_conv
    async with async_session() as s:
        chat = await _own(s, user_id, chat_id)
        q = select(WebChatMessage).where(WebChatMessage.chat_id == chat_id, WebChatMessage.id > after)
        if before:
            q = q.where(WebChatMessage.id < before)
        rows = (await s.execute(q.order_by(WebChatMessage.id.desc()).limit(PAGE + 1))).scalars().all()
    replying, awaiting = _replying(chat), False
    if not replying:
        try:
            awaiting = await action_guard.has_pending(web_conv(user_id, chat_id))
        except Exception as e:
            print(f"WARNING: Held actions not checked: {type(e).__name__}")
    return {**_chat(chat), "messages": [_message(m) for m in reversed(rows[:PAGE])], "more": len(rows) > PAGE,
            "replying": replying, "awaiting_approval": awaiting}


async def send(user_id: str, text: str, chat_id: Optional[str] = None) -> Dict:
    """Save the user's message, in a new chat if none is given, and start on the reply."""
    now = utcnow()
    async with async_session() as s:
        if chat_id:
            await _own(s, user_id, chat_id)
            # One statement, so two quick sends can't both start a reply
            claimed = await s.execute(update(WebChat).where(
                WebChat.id == chat_id, or_(WebChat.replying_since.is_(None), WebChat.replying_since < now - GIVE_UP)
            ).values(replying_since=now, updated_at=now))
            if not claimed.rowcount:
                raise ChatError(409, "Kai is still replying. Please wait a moment.")
        else:
            chat_id = uuid.uuid4().hex
            s.add(WebChat(id=chat_id, user_id=user_id, title=seal(_title(text)), created_at=now, updated_at=now, replying_since=now))
            await s.flush()
        message = WebChatMessage(chat_id=chat_id, role="user", content=seal(text), created_at=now)
        s.add(message)
        await s.commit()
        saved, chat = _message(message), _chat(await _own(s, user_id, chat_id))
    _background(_reply(user_id, chat_id, text, time.time()))
    return {**chat, "message": saved}


async def _reply(user_id: str, chat_id: str, text: str, received_at: float):
    from src.services.agent_manager import agent_manager
    try:
        reply = await agent_manager.process_message(user_id, text, received_at, chat_id=chat_id)
    except Exception as e:
        print(f"ERROR: Web chat reply failed: {type(e).__name__} {str(e)[:200]}")
        reply = "Sorry, I encountered an error. Please try again."
    try:
        async with async_session() as s:
            now = utcnow()
            chat = await s.execute(update(WebChat).where(WebChat.id == chat_id).values(replying_since=None, updated_at=now))
            if chat.rowcount:  # not deleted in the meantime
                s.add(WebChatMessage(chat_id=chat_id, role="assistant", content=seal(_for_web(reply)), created_at=now))
            await s.commit()
    except Exception as e:
        print(f"ERROR: Web chat reply not saved: {type(e).__name__}")


async def rename(user_id: str, chat_id: str, title: str) -> Dict:
    async with async_session() as s:
        chat = await _own(s, user_id, chat_id)
        chat.title = seal(" ".join(title.split()))
        await s.commit()
        return _chat(chat)


async def remove(user_id: str, chat_id: str):
    from src.services.agent_manager import agent_manager
    async with async_session() as s:
        await _own(s, user_id, chat_id)
        await s.execute(delete(WebChat).where(WebChat.id == chat_id))  # the messages go with it
        await s.commit()
    _background(agent_manager.forget_web_chat(user_id, chat_id))  # may have to wait for a reply in progress


async def search(user_id: str, chat_id: str, query: str) -> List[Dict]:
    """In this chat only."""
    async with async_session() as s:
        await _own(s, user_id, chat_id)
        rows = (await s.execute(select(WebChatMessage).where(WebChatMessage.chat_id == chat_id)
                                .order_by(WebChatMessage.id.desc()).limit(SEARCH_LAST))).scalars().all()
    return best_matches([_message(m) for m in rows], query)


async def purge_old():
    from src.services.agent_manager import agent_manager
    cutoff = utcnow() - timedelta(days=settings.conversation_retention_days)
    async with async_session() as s:
        gone = (await s.execute(delete(WebChat).where(WebChat.updated_at < cutoff).returning(WebChat.user_id, WebChat.id))).all()
        await s.execute(delete(WebChatMessage).where(WebChatMessage.created_at < cutoff))
        await s.commit()
    for user_id, chat_id in gone:
        await agent_manager.forget_web_chat(user_id, chat_id)
