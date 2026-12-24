"""Knowledge base, searched by meaning (report Fig. 5.1).

  company   notes the user adds about their organisation: policies, people, how things work
  project   notes the user adds about their projects
  activity  emails and messages received through triggers, added automatically, kept 30 days

Text is encrypted in PostgreSQL. Search compares embeddings; if no embedding model is
reachable it falls back to matching words, so it always works.
"""
import asyncio
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy import delete, func, select

from src.clock import utcnow
from src.database import async_session, read_session
from src.models.db_models import KnowledgeItem
from src.services.triggers.crypto import seal, unseal
from src.services.triggers.log import tlog

SPACES = ("company", "project", "activity")
CHUNK = 1500                 # characters per searchable piece
MAX_NOTE = 50_000
MAX_NOTES = 200              # notes per user
ACTIVITY_KEEP = 500          # newest messages per user
ACTIVITY_DAYS = 30
DIMS = 256
# Lowest similarity that counts as a match; each model has its own scale. Gemini: measured on
# 12 sample questions (right answers >= 0.736, unrelated <= 0.701). Titan: an estimate, not measured.
MIN_SIMILARITY = {"gemini-embedding-001": 0.71, "amazon.titan-embed-text-v2:0": 0.3}
DEFAULT_MIN_SIMILARITY = 0.55
NEAR_BEST = 0.06  # also drop results this far below the best one
_gemini = _bedrock = None


class KnowledgeError(ValueError):
    pass


# ── embeddings ──────────────────────────────────────────────────────────────

def _embed_sync(texts: List[str], query: bool) -> Tuple[str, List[List[float]]]:
    global _gemini, _bedrock
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    choice = os.getenv("EMBEDDING_PROVIDER", "auto").strip().lower()
    if choice == "gemini" or (choice == "auto" and key):
        from google import genai
        from google.genai import types
        _gemini = _gemini or genai.Client(api_key=key)
        model = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")
        res = _gemini.models.embed_content(model=model, contents=texts, config=types.EmbedContentConfig(
            output_dimensionality=DIMS, task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT"))
        return model, [e.values for e in res.embeddings]
    import boto3
    from botocore.config import Config
    _bedrock = _bedrock or boto3.client("bedrock-runtime", region_name=os.getenv("AWS_REGION", "ap-south-1"),
                                        config=Config(retries={"max_attempts": 1}, read_timeout=10, connect_timeout=5))
    model = os.getenv("EMBEDDING_MODEL", "amazon.titan-embed-text-v2:0")
    return model, [json.loads(_bedrock.invoke_model(modelId=model, body=json.dumps(
        {"inputText": t, "dimensions": DIMS, "normalize": True}))["body"].read())["embedding"] for t in texts]


async def _embed(texts: List[str], query: bool = False) -> Tuple[Optional[str], List[Optional[List[float]]]]:
    if os.getenv("EMBEDDING_PROVIDER", "auto").strip().lower() == "off" or not texts:
        return None, [None] * len(texts)
    try:
        return await asyncio.wait_for(asyncio.to_thread(_embed_sync, texts, query), timeout=20)
    except Exception as e:
        tlog.warning(f"embedding failed, using word search: {type(e).__name__} {str(e)[:120]}")
        return None, [None] * len(texts)


# ── writing ─────────────────────────────────────────────────────────────────

def _chunks(text: str) -> List[str]:
    from src.routers.webhook import split_text
    return split_text(text.strip(), CHUNK)


async def add_note(user_id: str, space: str, title: str, text: str) -> Dict:
    title, text = " ".join((title or "").split())[:200], (text or "").strip()
    if space not in ("company", "project"):
        raise KnowledgeError("space must be company or project")
    if not title or not text:
        raise KnowledgeError("A note needs a title and some text")
    if len(text) > MAX_NOTE:
        raise KnowledgeError(f"Notes can have at most {MAX_NOTE:,} characters")
    async with read_session() as s:
        count = (await s.execute(select(func.count(func.distinct(KnowledgeItem.doc_id))).where(
            KnowledgeItem.user_id == user_id, KnowledgeItem.space != "activity"))).scalar()
    if count >= MAX_NOTES:
        raise KnowledgeError(f"You can keep at most {MAX_NOTES} notes. Delete one first.")
    parts = _chunks(text)
    model, vectors = await _embed([f"{title}\n{p}" for p in parts])
    doc_id, now = uuid.uuid4().hex[:16], utcnow()
    async with async_session() as s:
        s.add_all([KnowledgeItem(user_id=user_id, space=space, doc_id=doc_id, part=n, created_at=now, model=model,
                                 embedding=v, data=seal(json.dumps({"title": title, "text": p})))
                   for n, (p, v) in enumerate(zip(parts, vectors))])
        await s.commit()
    return {"id": doc_id, "space": space, "title": title, "text": text, "created_at": now.isoformat() + "Z"}


async def index_messages(user_id: str, items: List[Dict]):
    """Add rated trigger items to the activity space. Never raises."""
    items = [i for i in items if i["priority"] != "insignificant"]
    if not items:
        return
    try:
        model, vectors = await _embed([f"{i['title']}\nFrom {i['actor']}\n{i.get('full') or i['text']}" for i in items])
        async with async_session() as s:
            known = set((await s.execute(select(KnowledgeItem.doc_id).where(
                KnowledgeItem.user_id == user_id, KnowledgeItem.doc_id.in_([i["id"] for i in items])))).scalars())
            s.add_all([KnowledgeItem(
                user_id=user_id, space="activity", doc_id=i["id"], part=0, model=model, embedding=v,
                created_at=datetime.fromtimestamp(i["ts"], timezone.utc).replace(tzinfo=None),
                data=seal(json.dumps({"title": i["title"], "text": i.get("full") or i["text"], "actor": i["actor"],
                                      "app": i["toolkit"], "url": i.get("url") or ""})))
                for i, v in zip(items, vectors) if i["id"] not in known])
            await s.flush()
            oldest_kept = (await s.execute(select(KnowledgeItem.created_at).where(
                KnowledgeItem.user_id == user_id, KnowledgeItem.space == "activity")
                .order_by(KnowledgeItem.created_at.desc()).offset(ACTIVITY_KEEP - 1).limit(1))).scalar()
            if oldest_kept:
                await s.execute(delete(KnowledgeItem).where(
                    KnowledgeItem.user_id == user_id, KnowledgeItem.space == "activity",
                    KnowledgeItem.created_at < oldest_kept))
            await s.commit()
    except Exception as e:
        tlog.warning(f"activity not indexed for {user_id}: {type(e).__name__} {str(e)[:160]}")


async def delete_note(user_id: str, doc_id: str) -> bool:
    async with async_session() as s:
        res = await s.execute(delete(KnowledgeItem).where(KnowledgeItem.user_id == user_id, KnowledgeItem.doc_id == doc_id))
        await s.commit()
    return res.rowcount > 0


async def purge_old():
    async with async_session() as s:
        await s.execute(delete(KnowledgeItem).where(
            KnowledgeItem.space == "activity",
            KnowledgeItem.created_at < utcnow() - timedelta(days=ACTIVITY_DAYS)))
        await s.commit()


# ── reading ─────────────────────────────────────────────────────────────────

async def list_notes(user_id: str) -> List[Dict]:
    """Company and project notes, newest first, with their pieces joined again."""
    async with read_session() as s:
        rows = (await s.execute(select(KnowledgeItem).where(
            KnowledgeItem.user_id == user_id, KnowledgeItem.space != "activity")
            .order_by(KnowledgeItem.created_at.desc(), KnowledgeItem.doc_id, KnowledgeItem.part))).scalars().all()
    notes: Dict[str, Dict] = {}
    for r in rows:
        d = json.loads(unseal(r.data) or '{"title": "(could not be decrypted)", "text": ""}')
        if r.doc_id in notes:
            notes[r.doc_id]["text"] += "\n" + d["text"]
        else:
            notes[r.doc_id] = {"id": r.doc_id, "space": r.space, **d, "created_at": r.created_at.isoformat() + "Z"}
    return list(notes.values())


async def search(user_id: str, query: str, space: str = "all", limit: int = 5) -> List[Dict]:
    if space != "all" and space not in SPACES:
        raise KnowledgeError(f"space must be all, {', '.join(SPACES)}")
    q = select(KnowledgeItem).where(KnowledgeItem.user_id == user_id)
    if space != "all":
        q = q.where(KnowledgeItem.space == space)
    async with read_session() as s:
        rows = (await s.execute(q)).scalars().all()
    if not rows:
        return []
    model, (vec,) = await _embed([query], query=True)
    v = np.array(vec) / (np.linalg.norm(vec) or 1) if vec else None
    words = {w for w in re.findall(r"\w+", query.lower()) if len(w) > 2}
    hits = []
    for r in rows:
        raw = unseal(r.data)
        if not raw:
            continue
        d = json.loads(raw)
        text = f"{d['title']} {d.get('actor', '')} {d['text']}".lower()
        matched = sum(1 for w in words if w in text) / len(words) if words else 0
        similar = 0.0
        if v is not None and r.embedding and r.model == model:
            e = np.array(r.embedding)
            similar = float(e @ v / (np.linalg.norm(e) or 1))
        if similar >= MIN_SIMILARITY.get(model or "", DEFAULT_MIN_SIMILARITY) or matched >= 0.5:
            hits.append((similar, matched, {"space": r.space, **d, "date": r.created_at.isoformat() + "Z"}))
    best = max((s for s, _, _ in hits), default=0)
    hits = [h for h in hits if h[0] >= best - NEAR_BEST or h[1] >= 0.5]
    return [h for _, _, h in sorted(hits, key=lambda x: -(x[0] + 0.3 * x[1]))[:limit]]
