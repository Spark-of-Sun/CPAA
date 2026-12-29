"""User management routes"""
from fastapi import APIRouter, Request, Depends, HTTPException
import json
from typing import Optional
from src.services import audit, conversations
from src.services.agent_manager import agent_manager
from src.services.composio_service import composio_service
from src.services.user_service import user_service
from src.routers.auth import get_current_user_dep

from pydantic import BaseModel, Field
 
 
class AddMemoryRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000, pattern=r"\S")


def _memory_unavailable(action: str) -> HTTPException:
    return HTTPException(status_code=502, detail=f"Memory isn't responding, so {action}. Please try again.")
    
router = APIRouter()


@router.get("/me")
async def get_my_profile(user: dict = Depends(get_current_user_dep)):
    """Get current user's profile"""
    user_id = user.get("sub")
    return await user_service.get_user(user_id) or await user_service.ensure_user(
        user_id, name=user.get("name"), email=user.get("email"))


@router.get("/me/connections")
async def get_my_connections(user: dict = Depends(get_current_user_dep)):
    """Get user's connected tools/platforms"""
    user_id = user.get("sub")
    connections = await composio_service.get_user_connections(user_id)
    return {"connections": connections}


@router.get("/me/sessions")
async def get_my_sessions(user: dict = Depends(get_current_user_dep)):
    """Get user's agent sessions"""
    user_id = user.get("sub")
    sessions = await user_service.get_user_sessions(user_id)
    return {"sessions": sessions}


@router.delete("/me/sessions/{session_id}")
async def delete_session(session_id: str, user: dict = Depends(get_current_user_dep)):
    """Delete a specific agent session"""
    user_id = user.get("sub")
    success = await user_service.delete_session(user_id, session_id)
    if not success:
        raise HTTPException(status_code=404, detail="Session not found")
    await agent_manager.clear_session(user_id)
    return {"status": "deleted"}


@router.put("/me/preferences")
async def update_preferences(
    preferences: dict,
    user: dict = Depends(get_current_user_dep)
):
    """Update user preferences"""
    user_id = user.get("sub")
    if len(json.dumps(preferences)) > 10_000:
        raise HTTPException(status_code=400, detail="Preferences are too large")
    updated = await user_service.update_preferences(user_id, preferences)
    return {"preferences": updated}


@router.get("/me/audit")
async def get_my_audit_log(limit: int = 50, before_id: Optional[int] = None, user: dict = Depends(get_current_user_dep)):
    """Significant actions taken by or for the current user, newest first"""
    return {"entries": await audit.list_for(user["sub"], limit=max(1, min(limit, 200)), before_id=before_id)}


@router.get("/me/conversations")
async def get_my_conversations(limit: int = 50, before_id: Optional[int] = None, user: dict = Depends(get_current_user_dep)):
    """Saved chat messages, newest first"""
    return {"messages": await conversations.list_messages(user["sub"], limit=max(1, min(limit, 200)), before_id=before_id)}


@router.delete("/me/conversations")
async def delete_my_conversations(user: dict = Depends(get_current_user_dep)):
    """Delete all saved chat messages and start a fresh conversation"""
    await agent_manager.clear_session(user["sub"])  # first: waits for a reply that would still be saved
    count = await conversations.delete_all(user["sub"])
    await audit.record(user["sub"], "history.delete")
    return {"status": "deleted", "count": count}


# ============ Memory Endpoints ============
 
@router.get("/me/memories")
async def get_my_memories(user: dict = Depends(get_current_user_dep)):
    """Get all memories for current user"""
    from src.services.memory_service import memory_service
    
    user_id = user.get("sub")
    try:
        memories = await memory_service.get_all_memories(user_id)
    except Exception:
        raise _memory_unavailable("your memories couldn't be loaded")
    return {"memories": memories, "count": len(memories)}
 
 
@router.get("/me/memories/search")
async def search_my_memories(
    query: str,
    limit: int = 5,
    user: dict = Depends(get_current_user_dep)
):
    """Search memories for current user"""
    from src.services.memory_service import memory_service
    
    user_id = user.get("sub")
    try:
        memories = await memory_service.search_memories(user_id, query, limit, strict=True)
    except Exception:
        raise _memory_unavailable("the search didn't run")
    return {"query": query, "memories": memories}
 
 
@router.post("/me/memories")
async def add_memory(
    request: AddMemoryRequest,
    user: dict = Depends(get_current_user_dep)
):
    """Manually add a memory"""
    from src.services.memory_service import memory_service
    
    user_id = user.get("sub")
    result = await memory_service.store_memory(
        user_id=user_id,
        content=request.content,
        metadata={"type": "manual", "source": "dashboard"}
    )
    if result is None:
        raise _memory_unavailable("nothing was saved")
    return {"status": "stored", "result": result}
 
 
@router.delete("/me/memories/{memory_id}")
async def delete_memory(
    memory_id: str,
    user: dict = Depends(get_current_user_dep)
):
    """Delete a specific memory"""
    from src.services.memory_service import memory_service
    
    user_id = user.get("sub")
    try:
        success = await memory_service.delete_memory(memory_id, user_id=user_id)
    except Exception:
        raise _memory_unavailable("nothing was deleted")
    if not success:
        raise HTTPException(status_code=404, detail="Memory not found")
    await audit.record(user_id, "memory.delete", memory_id)
    return {"status": "deleted"}
 
 
@router.delete("/me/memories")
async def delete_all_memories(user: dict = Depends(get_current_user_dep)):
    """Delete all memories for current user"""
    from src.services.memory_service import memory_service
    
    user_id = user.get("sub")
    success = await memory_service.delete_all_memories(user_id)
    await audit.record(user_id, "memory.delete_all", outcome="success" if success else "failed")
    if not success:
        raise _memory_unavailable("nothing was deleted")
    return {"status": "deleted"}
 