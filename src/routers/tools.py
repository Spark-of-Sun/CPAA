"""Tool connection routes - Composio integration"""
import os
from typing import Optional

from pydantic import BaseModel
from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse
from src.services.composio_service import composio_service
from src.services.agent_manager import agent_manager
from src.routers.auth import get_current_user_dep
from src.services import app_catalog, audit, integration_requests

router = APIRouter()


def connect_callback_url() -> str:
    """Where the app's sign-in page returns to. Behind nginx, browsers must come back through /api."""
    frontend = os.getenv("FRONTEND_URL", "").rstrip("/")
    return f"{frontend}/api/tools/callback" if frontend else "http://localhost:8000/tools/callback"


@router.get("/available")
async def list_available_toolkits():
    """List all available toolkits"""
    toolkits = await composio_service.get_available_toolkits()
    return {"toolkits": toolkits}


@router.get("/catalog")
async def search_catalog(q: str = "", category: str = "", access: str = "", offset: int = 0, limit: int = 48):
    """Every app, most used first. access: open (connect right away) or request; empty for both"""
    apps = await composio_service.catalog_page()
    found = [a for a in app_catalog.search(apps, q[:80], category[:80]) if access in ("", a["access"])]
    offset, limit = max(0, offset), max(1, min(limit, 1000))
    page = [{k: v for k, v in a.items() if k not in ("schemes", "managed")} for a in found[offset:offset + limit]]
    return {"apps": page, "matches": len(found), "total": len(apps), "categories": app_catalog.categories(apps)}


class IntegrationRequestBody(BaseModel):
    name: str
    reason: Optional[str] = None
    website: Optional[str] = None
    docs_url: Optional[str] = None
    importance: Optional[str] = None  # useful, important, essential
    frequency: Optional[str] = None  # daily, weekly, monthly, rarely
    people: Optional[int] = None


@router.get("/requests")
async def list_integration_requests(user: dict = Depends(get_current_user_dep)):
    """Integrations the user asked for, newest first, with the answer to each"""
    return {"requests": await integration_requests.list_for(user["sub"])}


@router.post("/requests", status_code=201)
async def request_integration(body: IntegrationRequestBody, user: dict = Depends(get_current_user_dep)):
    """Ask for an integration that can't be connected yet. Asking again updates the earlier request."""
    try:
        row = await integration_requests.create(user["sub"], **body.model_dump())
    except integration_requests.RequestError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit.record(user["sub"], "app.request", row["name"])
    return row


@router.delete("/requests/{request_id}")
async def withdraw_integration_request(request_id: int, user: dict = Depends(get_current_user_dep)):
    """Take back one of your own requests"""
    name = await integration_requests.withdraw(user["sub"], request_id)
    if not name:
        raise HTTPException(status_code=404, detail="Request not found")
    await audit.record(user["sub"], "app.request_withdrawn", name)
    return {"withdrawn": True}


@router.get("/upcoming")
async def list_upcoming_toolkits():
    """Apps listed in .env without an auth config ID. They can be connected too: sign-in is set up on first use."""
    upcoming = composio_service._get_env_upcoming_toolkits()
    return {"upcoming": upcoming}


@router.get("/connected")
async def get_connected_tools(user: dict = Depends(get_current_user_dep)):
    """Get user's connected tools"""
    user_id = user.get("sub")
    tools = await composio_service.get_user_connections(user_id)
    return {"tools": tools}


@router.post("/connect/{toolkit}")
async def connect_tool(
    toolkit: str,
    request: Request,
    user: dict = Depends(get_current_user_dep)
):
    """Initiate connection to a toolkit"""
    user_id = user.get("sub")
    callback_url = connect_callback_url()
    
    result = await composio_service.initiate_connection(
        user_id=user_id,
        toolkit=toolkit,
        callback_url=callback_url
    )
    
    if "error" in result:
        await audit.record(user_id, "tool.connect", toolkit, "failed")
        raise HTTPException(status_code=400, detail=result["error"])
    await audit.record(user_id, "tool.connect", toolkit)
    
    return result


@router.get("/callback", name="tool_callback")
async def tool_callback(request: Request):
    """Where people land after signing in to an app. Composio adds ?status=success or failed."""
    status = (request.query_params.get("status") or "success").lower()
    failed = "error" in request.query_params or status not in ("success", "active", "connected", "initiated")
    title = "Not connected" if failed else "Connected"
    text = "The sign-in wasn't finished. Close this window and try connecting again." if failed else \
        "You can close this window and go back to CPAA or WhatsApp."
    html = """
    <!DOCTYPE html>
    <html>
    <head><title>__TITLE__</title>
    <style>
        body { font-family: Arial; display: flex; justify-content: center; 
               align-items: center; height: 100vh; margin: 0; background: #f5f5f5; }
        .box { text-align: center; padding: 40px; background: white; 
               border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
        h1 { color: #1c1917; }
    </style>
    </head>
    <body>
        <div class="box">
            <h1>__TITLE__</h1>
            <p>__TEXT__</p>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html.replace("__TITLE__", title).replace("__TEXT__", text))


@router.delete("/disconnect/{toolkit}")
async def disconnect_tool(toolkit: str, user: dict = Depends(get_current_user_dep)):
    """Disconnect a toolkit"""
    user_id = user.get("sub")
    success = await composio_service.disconnect(user_id, toolkit)
    if not success:
        raise HTTPException(status_code=502, detail="It couldn't be disconnected just now. Please try again.")
    await agent_manager.reset_user_client(user_id)
    from src.services.trigger_service import trigger_service
    await trigger_service.app_disconnected(user_id, toolkit)
    await audit.record(user_id, "tool.disconnect", toolkit)
    return {"status": "disconnected", "toolkit": toolkit}


@router.get("/status/{toolkit}")
async def get_tool_status(toolkit: str, user: dict = Depends(get_current_user_dep)):
    """Check connection status for a toolkit"""
    user_id = user.get("sub")
    status = await composio_service.get_connection_status(user_id, toolkit)
    return {"toolkit": toolkit, "status": status}


@router.post("/refresh-configs")
async def refresh_auth_configs(user: dict = Depends(get_current_user_dep)):
    """Refresh auth configs cache"""
    configs = await composio_service.refresh_cache()
    return {"status": "refreshed", "count": len(configs)}


@router.post("/reset-mcp")
async def reset_mcp_config(user: dict = Depends(get_current_user_dep)):
    """Reconnect the current user's agent to their tools"""
    await agent_manager.reset_user_client(user["sub"], drop_url=True)
    return {"status": "reset"}


@router.post("/clear-sessions")
async def clear_my_sessions(user: dict = Depends(get_current_user_dep)):
    """Clear the current user's conversation (fixes a corrupted session)"""
    await agent_manager.clear_session(user["sub"])
    return {"status": "cleared"}



# ============ Triggers (legacy Gmail endpoints, now backed by /triggers) ============

def _trigger_http_error(e):
    from src.services.triggers.settings import SettingsError
    if isinstance(e, SettingsError):
        return HTTPException(status_code=e.status, detail=str(e))
    return HTTPException(status_code=500, detail="Failed to set up trigger")


@router.post("/triggers/gmail")
async def setup_gmail_trigger(user: dict = Depends(get_current_user_dep)):
    """Turn on Gmail triggers (needs the priority survey; see POST /triggers/survey)."""
    from src.services.trigger_service import trigger_service
    try:
        res = await trigger_service.enable_toolkit(user.get("sub"), "gmail")
    except Exception as e:
        raise _trigger_http_error(e)
    return {"status": "active", "trigger_id": (res["trigger_ids"] or [None])[0]}


@router.get("/triggers/emails")
async def get_queued_emails(user: dict = Depends(get_current_user_dep)):
    """Recent emails received through the Gmail trigger."""
    from src.services.triggers import store
    emails = await store.recent(user.get("sub"), toolkits=["gmail"], limit=20)
    summary = "\n".join(f"{i+1}. {e['title']} — {e['actor']}" for i, e in enumerate(emails[:5])) or "No new emails."
    return {"count": len(emails), "summary": summary, "emails": emails}


@router.delete("/triggers/emails")
async def clear_email_queue(user: dict = Depends(get_current_user_dep)):
    """Forget stored Gmail trigger items."""
    from src.services.triggers import store
    await store.clear_toolkit(user.get("sub"), "gmail")
    return {"status": "cleared"}


@router.get("/triggers/status")
async def get_trigger_status(user: dict = Depends(get_current_user_dep)):
    """Whether Gmail triggers are on."""
    from src.services.triggers import settings as tsettings
    _, cfg = await tsettings.load(user.get("sub"))
    gm = (cfg.get("toolkits") or {}).get("gmail") or {}
    return {"configured": bool(gm.get("enabled")), "trigger_id": (gm.get("trigger_ids") or [None])[0]}
