"""Trigger API: survey, settings, per-toolkit on/off, recent items, Composio webhook."""
import asyncio
import os
from typing import Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel

from src.routers.auth import get_current_user_dep
from src.services.trigger_service import MODE, trigger_service
from src.services.triggers import settings as tsettings
from src.services.triggers.config import FREE_DEFAULTS, PRO_LIMITS, SURVEY_CHOICES, SURVEY_QUESTIONS, TOOLKIT_DEFAULTS
from src.services.triggers.log import tlog

router = APIRouter()        # mounted at /triggers
webhook_router = APIRouter()  # mounted at /webhook


def _http(e: Exception) -> HTTPException:
    if isinstance(e, tsettings.SettingsError):
        return HTTPException(status_code=e.status, detail=str(e))
    tlog.exception(f"trigger API error: {e}")
    return HTTPException(status_code=500, detail="Trigger request failed")


async def _connected_toolkits(uid: str) -> List[str]:
    """Toolkits the user has connected (Composio lookup takes ~4s, so cached 30 s)."""
    from src.services.triggers import store
    import json as _json
    key = f"trg:{uid}:connected"
    cached = await store.get_str(key)
    if cached:
        return _json.loads(cached)
    try:
        from src.services.composio_service import composio_service
        conns = await composio_service.get_user_connections(uid)
        result = sorted({(c.get("toolkit") or "").lower() for c in conns if c.get("toolkit") and c.get("status") == "active"})
    except Exception:
        return []
    if result:
        await store.set_str(key, _json.dumps(result), ttl=30)
    return result


async def _alert_toolkits(connected: List[str]) -> List[str]:
    """Only those that offer alerts"""
    able = await asyncio.gather(*(trigger_service.can_alert(t) for t in connected))
    return [t for t, ok in zip(connected, able) if ok]


class SurveyAnswers(BaseModel):
    answers: Dict[str, str]
    toolkits: Dict[str, str] = {}


class EnableRequest(BaseModel):
    toolkit_answer: Optional[str] = None  # ignore/low/medium/high for this toolkit, if not answered yet


@router.get("/survey")
async def get_survey(user: dict = Depends(get_current_user_dep)):
    uid = user.get("sub")
    _, cfg = await tsettings.load(uid)
    return {
        "choices": SURVEY_CHOICES,
        "questions": SURVEY_QUESTIONS,
        "toolkits": await _alert_toolkits(await _connected_toolkits(uid)),
        "current": cfg.get("survey"),
        "toolkit_defaults": TOOLKIT_DEFAULTS,
    }


@router.post("/survey")
async def submit_survey(body: SurveyAnswers, user: dict = Depends(get_current_user_dep)):
    uid = user.get("sub")
    try:
        tsettings.validate_survey(body.answers, body.toolkits)
        from datetime import datetime, timezone
        async with tsettings.editing(uid):
            _, cfg = await tsettings.load(uid, strict=True)
            cfg["survey"] = {
                "answers": body.answers,
                "toolkits": {**(cfg.get("survey") or {}).get("toolkits", {}), **body.toolkits},
                "completed_at": datetime.now(timezone.utc).isoformat(),
            }
            await tsettings.save(uid, cfg)
        return {"status": "saved", "survey": cfg["survey"]}
    except Exception as e:
        raise _http(e)


@router.get("/settings")
async def get_settings(user: dict = Depends(get_current_user_dep)):
    uid = user.get("sub")
    tier, cfg = await tsettings.load(uid, await trigger_service._phone(uid))
    connected = await _connected_toolkits(uid)
    return {
        "tier": tier,
        "settings": cfg,
        "limits": {"free": FREE_DEFAULTS, "pro": PRO_LIMITS},
        "pro_only": sorted(tsettings.PRO_ONLY_FIELDS),
        "connected_toolkits": await _alert_toolkits(connected),  # those that offer alerts
        "any_connected": bool(connected),
        "mode": MODE,
    }


@router.put("/settings")
async def update_settings(patch: Dict, user: dict = Depends(get_current_user_dep)):
    uid = user.get("sub")
    try:
        async with tsettings.editing(uid):
            tier, cfg = await tsettings.load(uid, await trigger_service._phone(uid), strict=True)
            new = tsettings.apply_patch(tier, cfg, patch)
            await tsettings.save(uid, new)
        return {"status": "saved", "settings": new}
    except Exception as e:
        raise _http(e)


@router.post("/toolkits/{toolkit}/enable")
async def enable(toolkit: str, body: EnableRequest = EnableRequest(), user: dict = Depends(get_current_user_dep)):
    try:
        return await trigger_service.enable_toolkit(user.get("sub"), toolkit, body.toolkit_answer)
    except Exception as e:
        raise _http(e)


@router.post("/toolkits/{toolkit}/disable")
async def disable(toolkit: str, user: dict = Depends(get_current_user_dep)):
    try:
        return await trigger_service.disable_toolkit(user.get("sub"), toolkit)
    except Exception as e:
        raise _http(e)


@router.get("/recent")
async def recent(user: dict = Depends(get_current_user_dep)):
    return await trigger_service.overview(user.get("sub"))


# ── Composio webhook (production; also works with `composio dev triggers listen --forward`) ──

@webhook_router.post("/composio")
async def composio_webhook(request: Request, background_tasks: BackgroundTasks):
    body = await request.body()
    secret = os.getenv("COMPOSIO_WEBHOOK_SECRET", "").strip()
    if MODE == "production" and not secret:
        tlog.error("COMPOSIO_WEBHOOK_SECRET missing in production; rejecting webhook")
        raise HTTPException(status_code=503, detail="webhook not configured")
    try:
        kwargs = {"verify_secret": secret} if secret else {}
        result = trigger_service._composio.triggers.parse(body=body, headers=dict(request.headers), **kwargs)
    except Exception as e:
        tlog.warning(f"rejected webhook: {type(e).__name__} {str(e)[:160]}")
        raise HTTPException(status_code=401, detail="invalid webhook")
    if (result.get("raw_payload") or {}).get("type", "composio.trigger.message") != "composio.trigger.message":
        tlog.info(f"ignored non-trigger webhook {(result.get('raw_payload') or {}).get('type')}")
        return {"status": "ignored"}
    background_tasks.add_task(trigger_service.handle_event, dict(result["payload"]))
    return {"status": "ok"}
