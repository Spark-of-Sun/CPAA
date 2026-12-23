"""Connection management routes"""
from fastapi import APIRouter, Depends, HTTPException
from src.services.composio_service import composio_service
from src.routers.auth import get_current_user_dep
from src.services import audit

router = APIRouter()


@router.get("")
async def list_connections(user: dict = Depends(get_current_user_dep)):
    """List all user's connected accounts"""
    user_id = user.get("sub")
    connections = await composio_service.list_connections(user_id)
    return {"connections": connections}


@router.get("/{connection_id}")
async def get_connection(
    connection_id: str,
    user: dict = Depends(get_current_user_dep)
):
    """Get details of a specific connection"""
    user_id = user.get("sub")
    connection = await composio_service.get_connection(user_id, connection_id)
    
    if not connection:
        raise HTTPException(status_code=404, detail="Connection not found")
    
    return connection


@router.delete("/{connection_id}")
async def delete_connection(
    connection_id: str,
    user: dict = Depends(get_current_user_dep)
):
    """Delete a connection"""
    user_id = user.get("sub")
    success = await composio_service.delete_connection(user_id, connection_id)
    
    if not success:
        raise HTTPException(status_code=404, detail="Connection not found")
    
    await audit.record(user_id, "tool.disconnect", connection_id)
    return {"status": "deleted"}


@router.post("/{connection_id}/refresh")
async def refresh_connection(
    connection_id: str,
    user: dict = Depends(get_current_user_dep)
):
    """Refresh connection credentials"""
    user_id = user.get("sub")
    result = await composio_service.refresh_connection(user_id, connection_id)
    
    if not result:
        raise HTTPException(status_code=400, detail="Failed to refresh connection")
    
    return {"status": "refreshed", "connection": result}


