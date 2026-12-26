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

from sqlalchemy import delete, insert, literal, or_, select, true, update

from src.clock import utcnow
from src.config import settings
from src.database import async_session, read_session
from src.models.db_models import WebChat, WebChatMessage
from src.services import action_guard
from src.services.conversations import SEARCH_LAST, best_matches
from src.services.redis_client import redis_client
from src.services.triggers.crypto import seal, unseal

PAGE = 100
GIVE_UP = timedelta(minutes=6)  # a reply this old was lost, e.g. the server restarted
STOP_WAIT = 8                   # seconds a stopped reply gets to finish properly
_stops: Dict[str, tuple] = {}   # chat id -> (its Stop, the task writing the reply)
_running: set = set()           # keeps background tasks from being garbage collected


class ChatError(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status = status


def _background(coro):
    task = asyncio.create_task(coro)
    _running.add(task)
    task.add_done_callback(_running.discard)
    return task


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
    async with read_session() as s:
        rows = (await s.execute(select(WebChat).where(WebChat.user_id == user_id)
                                .order_by(WebChat.updated_at.desc()).limit(200))).scalars().all()
    return [_chat(c) for c in rows]


async def get(user_id: str, chat_id: str, after: int = 0, before: Optional[int] = None) -> Dict:
    """The chat with its latest messages, oldest first. after: only newer ones. before: the page of older ones."""
    from src.services.agent_manager import web_conv
    async with read_session() as s:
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
    # The chat and the message are saved in one statement: a single trip to the database, and both or neither.
    # It also means two quick sends can't both start a reply.
    if chat_id:
        chat = update(WebChat).where(
            WebChat.id == chat_id, WebChat.user_id == user_id,
            or_(WebChat.replying_since.is_(None), WebChat.replying_since < now - GIVE_UP)
        ).values(replying_since=now, updated_at=now)
    else:
        chat = insert(WebChat).values(id=uuid.uuid4().hex, user_id=user_id, title=seal(_title(text)),
                                      created_at=now, updated_at=now, replying_since=now)
    chat = chat.returning(WebChat.id, WebChat.title).cte("chat")
    sealed = seal(text)
    message = insert(WebChatMessage).from_select(
        ["chat_id", "role", "content", "created_at"],
        select(chat.c.id, literal("user"), literal(sealed, WebChatMessage.content.type), literal(now, WebChatMessage.created_at.type)),
    ).returning(WebChatMessage.id).cte("message")
    async with read_session() as s:  # one statement needs no transaction around it
        row = (await s.execute(select(chat.c.id, chat.c.title, message.c.id.label("message_id")).select_from(chat.join(message, true())))).first()
        if not row:
            await _own(s, user_id, chat_id)
            raise ChatError(409, "Kai is still replying. Please wait a moment.")
    chat_id = row.id
    chat = _chat(WebChat(id=row.id, title=row.title, updated_at=now))
    saved = _message(WebChatMessage(id=row.message_id, role="user", content=sealed, created_at=now))
    button = action_guard.Stop()
    task = _background(_reply(user_id, chat_id, text, time.time(), button))
    _stops[chat_id] = (button, task)
    task.add_done_callback(lambda t: _stops.pop(chat_id, None) if _stops.get(chat_id, (None, None))[1] is t else None)
    return {**chat, "message": saved}


async def finish(seconds: float = 90):
    """The server is stopping: let the replies being written be finished and saved."""
    if _running:
        print(f"Finishing {len(_stops)} web chat replies before stopping")
        await asyncio.wait(set(_running), timeout=seconds)


async def stop(user_id: str, chat_id: str) -> Dict:
    """Stop the reply being written. Returns the chat as it is afterwards."""
    async with read_session() as s:
        replying = (await _own(s, user_id, chat_id)).replying_since
    button, task = _stops.get(chat_id, (None, None))
    if button:
        button.press()
        await asyncio.wait({task}, timeout=STOP_WAIT + 4)
    elif replying:
        await redis_client.set(f"webstop:{chat_id}", 1, ttl=60)  # another server may be writing it
        for _ in range(STOP_WAIT * 2):
            await asyncio.sleep(0.5)
            if not await redis_client.get(f"webstop:{chat_id}"):
                break
        else:  # nobody is: that reply was lost, e.g. in a restart
            async with async_session() as s:
                lost = await s.execute(update(WebChat).where(WebChat.id == chat_id, WebChat.replying_since == replying).values(replying_since=None))
                if lost.rowcount:
                    s.add(WebChatMessage(chat_id=chat_id, role="assistant", created_at=utcnow(), content=seal(
                        "Stopped. This reply was interrupted earlier, so please check whether anything was done.")))
                await s.commit()
    return await get(user_id, chat_id)


async def _until_stopped(chat_id: str, button: action_guard.Stop):
    while not button.pressed.is_set():
        try:
            await asyncio.wait_for(button.now.wait(), timeout=2)
        except TimeoutError:
            try:
                if await redis_client.get(f"webstop:{chat_id}"):  # pressed through another server
                    await redis_client.delete(f"webstop:{chat_id}")
                    button.press()
            except Exception:  # Redis is away; the button still works on this server
                pass


async def _answer(user_id: str, chat_id: str, text: str, received_at: float, button: action_guard.Stop) -> str:
    from src.services.agent_manager import agent_manager
    work = _background(agent_manager.process_message(user_id, text, received_at, chat_id=chat_id, stop=button))
    watch = asyncio.create_task(_until_stopped(chat_id, button))
    try:
        await asyncio.wait({work, watch}, return_when=asyncio.FIRST_COMPLETED)
        if not work.done():
            if not button.started:  # still queued behind another message
                work.cancel()
                return button.text()
            await asyncio.wait({work}, timeout=STOP_WAIT)
            if not work.done():  # the model isn't answering. No tool can run any more, so don't wait for it
                work.add_done_callback(lambda t: t.cancelled() or t.exception())
                return button.text()
        return work.result()
    finally:
        watch.cancel()


async def _reply(user_id: str, chat_id: str, text: str, received_at: float, button: action_guard.Stop):
    try:
        reply = await _answer(user_id, chat_id, text, received_at, button)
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
        print(f"COMPLETE  web chat answered in {time.time() - received_at:.1f}s, from message received to reply saved")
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
    async with read_session() as s:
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
