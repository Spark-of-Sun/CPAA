"""Knowledge base API for the dashboard."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from src.routers.auth import get_current_user_dep
from src.services import audit, knowledge

router = APIRouter()


class NoteCreate(BaseModel):
    space: str
    title: str
    text: str


@router.get("")
async def list_notes(user: dict = Depends(get_current_user_dep)):
    return {"notes": await knowledge.list_notes(user["sub"])}


@router.get("/search")
async def search(q: str, space: str = "all", user: dict = Depends(get_current_user_dep)):
    try:
        return {"results": await knowledge.search(user["sub"], q[:300], space, limit=10)}
    except knowledge.KnowledgeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("", status_code=201)
async def add_note(body: NoteCreate, user: dict = Depends(get_current_user_dep)):
    try:
        note = await knowledge.add_note(user["sub"], body.space, body.title, body.text)
    except knowledge.KnowledgeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit.record(user["sub"], "knowledge.add", body.space)
    return note


@router.delete("/{note_id}")
async def delete_note(note_id: str, user: dict = Depends(get_current_user_dep)):
    if not await knowledge.delete_note(user["sub"], note_id):
        raise HTTPException(status_code=404, detail="Note not found")
    await audit.record(user["sub"], "knowledge.delete")
    return {"status": "deleted"}
