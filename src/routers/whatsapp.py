"""Agent status and session for the logged-in user's linked WhatsApp number.

Tools are connected through /tools/connect/{toolkit}. The old /whatsapp/{phone}/...
routes took any phone number without a login, so they were removed.
"""
from fastapi import APIRouter, Depends

from src.routers.auth import get_current_user_dep
from src.services.agent_manager import agent_manager
from src.services.composio_service import composio_service
from src.services.whatsapp_linking import whatsapp_linking

router = APIRouter()


@router.get("/status")
async def get_status(user: dict = Depends(get_current_user_dep)):
    """Linking state and connected tools"""
    link = await whatsapp_linking.get_status(user["sub"])
    active = [c for c in await composio_service.get_user_connections(user["sub"]) if c["status"] == "active"]
    return {**link, "connected_tools": [c["toolkit"] for c in active], "connection_count": len(active)}


@router.delete("/session")
async def clear_session(user: dict = Depends(get_current_user_dep)):
    """Forget the current conversation (long-term memories and tasks are kept)"""
    await agent_manager.clear_session(user["sub"])
    return {"status": "cleared"}
