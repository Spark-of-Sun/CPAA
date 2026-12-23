"""Task API for the dashboard."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from src.routers.auth import get_current_user_dep
from src.services import task_service

router = APIRouter()


class TaskCreate(BaseModel):
    title: str
    due: Optional[str] = None        # "2026-01-31" or "2026-01-31T15:00", user's local time
    remind_at: Optional[str] = None
    priority: str = "medium"
    details: Optional[str] = None
    assignee: Optional[str] = None


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    due: Optional[str] = None        # "" clears it
    remind_at: Optional[str] = None
    priority: Optional[str] = None
    details: Optional[str] = None
    assignee: Optional[str] = None
    status: Optional[str] = None     # open | done | dismissed


@router.get("")
async def list_tasks(status: str = "open", when: str = "all", user: dict = Depends(get_current_user_dep)):
    try:
        return {"tasks": await task_service.list_tasks(user["sub"], status=status, when=when)}
    except task_service.TaskError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("", status_code=201)
async def create_task(body: TaskCreate, user: dict = Depends(get_current_user_dep)):
    try:
        return await task_service.create(user["sub"], source="dashboard", **body.model_dump())
    except task_service.TaskError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/{task_id}")
async def update_task(task_id: str, body: TaskUpdate, user: dict = Depends(get_current_user_dep)):
    try:
        task = await task_service.update_task(user["sub"], task_id, body.model_dump(exclude_unset=True))
    except task_service.TaskError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.delete("/{task_id}")
async def delete_task(task_id: str, user: dict = Depends(get_current_user_dep)):
    if not await task_service.delete_task(user["sub"], task_id):
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "deleted"}
