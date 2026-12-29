"""Web chat: talk to Kai on the website. Sending needs a verified WhatsApp number; reading and deleting your own chats doesn't."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from src.config import settings
from src.routers.auth import get_current_user_dep
from src.services import audit, web_chats
from src.services.rate_limit import hit
from src.services.whatsapp_linking import whatsapp_linking

router = APIRouter()


class SendRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000, pattern=r"\S")


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100, pattern=r"\S")


async def _run(coro):
    try:
        return await coro
    except web_chats.ChatError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


async def _send(user_id: str, text: str, chat_id: Optional[str] = None):
    # As on WhatsApp, Kai only answers people with a verified number (a number is saved once its code is confirmed)
    if not (await whatsapp_linking.get_status(user_id))["linked"]:
        raise HTTPException(status_code=403, detail="Verify your WhatsApp number to chat with Kai.")
    if not await hit(f"web:{user_id}", settings.web_chat_rate_limit_per_minute):
        raise HTTPException(status_code=429, detail="That's a lot of messages at once. Please wait a minute.")
    return await _run(web_chats.send(user_id, text.strip(), chat_id))


@router.get("")
async def list_chats(user: dict = Depends(get_current_user_dep)):
    return {"chats": await web_chats.list_chats(user["sub"])}


@router.post("", status_code=202)
async def start_chat(body: SendRequest, user: dict = Depends(get_current_user_dep)):
    """Start a chat with its first message. The reply follows in GET /chats/{id}."""
    return await _send(user["sub"], body.text)


@router.get("/{chat_id}")
async def get_chat(chat_id: str, after: int = 0, before: Optional[int] = None, user: dict = Depends(get_current_user_dep)):
    return await _run(web_chats.get(user["sub"], chat_id, after, before))


@router.post("/{chat_id}/messages", status_code=202)
async def send_message(chat_id: str, body: SendRequest, user: dict = Depends(get_current_user_dep)):
    return await _send(user["sub"], body.text, chat_id)


@router.post("/{chat_id}/stop")
async def stop_reply(chat_id: str, user: dict = Depends(get_current_user_dep)):
    """Stop the reply being written. Answers with the chat once it has stopped."""
    return await _run(web_chats.stop(user["sub"], chat_id))


@router.patch("/{chat_id}")
async def rename_chat(chat_id: str, body: RenameRequest, user: dict = Depends(get_current_user_dep)):
    return await _run(web_chats.rename(user["sub"], chat_id, body.title))


@router.delete("/{chat_id}")
async def delete_chat(chat_id: str, user: dict = Depends(get_current_user_dep)):
    await _run(web_chats.remove(user["sub"], chat_id))
    await audit.record(user["sub"], "chat.delete")
    return {"status": "deleted"}
