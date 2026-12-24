"""Per-user trigger settings.

Stored in Postgres (user_trigger_settings), cached encrypted in Redis. If the
database is unreachable the Redis copy is used and kept, so local dev keeps working.

Settings document (JSON):
  survey:      {answers: {question_id: choice}, toolkits: {toolkit: choice}, completed_at}
  exceptions:  {emails: [{value, priority, toolkit?}], phrases: [{value, priority, toolkit?}]}
  rules_text:  free-text instructions for the rater
  toolkits:    {toolkit: {enabled: bool, trigger_ids: [...]}}
  summary_time "HH:MM" (default 20:0X, X = last digit of the WhatsApp number)
  timezone     IANA name (default Asia/Kolkata)
  quiet_hours  [{start: "HH:MM", end: "HH:MM"}]  -- no medium/summary messages then
  storage, batch, slack_channels -- Pro only

Set a tier (admin):  python -m src.services.triggers.settings set-tier <user_id> pro
"""
import asyncio
import copy
import re
import sys
from datetime import datetime
from typing import Dict, Optional, Tuple
from zoneinfo import ZoneInfo

from src.clock import utcnow
from src.services.triggers import crypto, store
from src.services.triggers.config import (
    CHOICE_TO_PRIORITY, FREE_DEFAULTS, PRO_LIMITS, SURVEY_CHOICES, SURVEY_IDS, TIERS,
)
from src.services.triggers.log import tlog

CACHE_KEY = "trg:{uid}:settings"
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DEFAULT_TZ = "Asia/Kolkata"

PRO_ONLY_FIELDS = {"storage", "batch", "slack_channels"}


class SettingsError(ValueError):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def default_settings(phone: Optional[str] = None) -> Dict:
    digit = next((c for c in reversed(phone or "") if c.isdigit()), "0")
    return {
        "survey": {"answers": {}, "toolkits": {}, "completed_at": None},
        "exceptions": {"emails": [], "phrases": []},
        "rules_text": "",
        "toolkits": {},
        "summary_time": f"20:0{digit}",
        "timezone": DEFAULT_TZ,
        "quiet_hours": [],
        "storage": copy.deepcopy(FREE_DEFAULTS["storage"]),
        "batch": copy.deepcopy(FREE_DEFAULTS["batch"]),
        "slack_channels": [],
    }


# ── load / save ─────────────────────────────────────────────────────────────

async def _db_load(uid: str) -> Optional[Tuple[str, Dict]]:
    from sqlalchemy import select
    from src.database import async_session
    from src.models.db_models import UserTriggerSettings
    async with async_session() as s:
        row = (await s.execute(select(UserTriggerSettings).where(UserTriggerSettings.user_id == uid))).scalar_one_or_none()
        return (row.tier, row.settings or {}) if row else None


async def enabled_users() -> list:
    """Users with alerts on for at least one app, from the database"""
    from sqlalchemy import select
    from src.database import async_session
    from src.models.db_models import UserTriggerSettings
    async with async_session() as s:
        rows = (await s.execute(select(UserTriggerSettings.user_id, UserTriggerSettings.settings))).all()
    return [u for u, doc in rows if any(t.get("enabled") for t in ((doc or {}).get("toolkits") or {}).values())]


async def _db_save(uid: str, tier: Optional[str], doc: Dict):
    from sqlalchemy import select
    from src.database import async_session
    from src.models.db_models import UserTriggerSettings
    async with async_session() as s:
        row = (await s.execute(select(UserTriggerSettings).where(UserTriggerSettings.user_id == uid))).scalar_one_or_none()
        if row is None:
            row = UserTriggerSettings(user_id=uid, tier=tier or "free", settings=doc)
            s.add(row)
        else:
            row.settings = doc
            if tier:
                row.tier = tier
            row.updated_at = utcnow()
        await s.commit()


def editing(uid: str):
    """Hold this from load() to save(): the whole document is saved, so two changes at once would lose one."""
    from src.services.redis_client import redis_client
    return redis_client.shared_lock(f"trgset:{uid}", wait=60)


async def load(uid: str, phone: Optional[str] = None, strict: bool = False) -> Tuple[str, Dict]:
    """(tier, settings) with defaults filled in. Use strict=True before saving: it raises when the stored
    settings can't be read, instead of giving defaults that would then overwrite them."""
    if phone is None:  # needed for the default summary time (20:0X)
        try:
            from src.services.whatsapp_linking import whatsapp_linking
            phone = uid if uid.isdigit() else (await whatsapp_linking.get_status(uid)).get("phone_number")
        except Exception:
            phone = None
    raw = await store.get_str(CACHE_KEY.format(uid=uid))
    cached = crypto.decrypt(raw) if raw else None
    if cached:
        tier, doc = cached["tier"], cached["settings"]
    else:
        tier, doc = "free", {}
        try:
            found = await _db_load(uid)
            if found:
                tier, doc = found
        except Exception as e:
            tlog.warning(f"settings DB load failed for {uid}: {type(e).__name__} {str(e)[:100]}")
            if strict:
                raise SettingsError("Your alert settings can't be reached right now. Please try again.", 503)
        else:  # never remember a failed read as "no settings"
            await store.set_str(CACHE_KEY.format(uid=uid), crypto.encrypt({"tier": tier, "settings": doc}))
    merged = default_settings(phone)
    for k, v in (doc or {}).items():
        merged[k] = v
    if tier != "pro":  # free tier always uses the fixed values
        merged["storage"] = copy.deepcopy(FREE_DEFAULTS["storage"])
        merged["batch"] = copy.deepcopy(FREE_DEFAULTS["batch"])
        merged["slack_channels"] = []
    return tier, merged


async def save(uid: str, doc: Dict, tier: Optional[str] = None):
    current_tier = tier
    if current_tier is None:
        raw = await store.get_str(CACHE_KEY.format(uid=uid))
        cached = crypto.decrypt(raw) if raw else None
        current_tier = cached["tier"] if cached else "free"
    await store.set_str(CACHE_KEY.format(uid=uid), crypto.encrypt({"tier": current_tier, "settings": doc}))
    try:
        await _db_save(uid, tier, doc)
    except Exception as e:
        tlog.warning(f"settings DB save failed for {uid} (kept in Redis): {type(e).__name__} {str(e)[:100]}")


# ── validation ──────────────────────────────────────────────────────────────

def _check_choice(v, where: str):
    if v not in SURVEY_CHOICES:
        raise SettingsError(f"{where}: must be one of {SURVEY_CHOICES}")


def _bounded(v, lo_hi, where: str) -> int:
    try:
        v = int(v)
    except (TypeError, ValueError):
        raise SettingsError(f"{where}: must be a number")
    lo, hi = lo_hi
    if not lo <= v <= hi:
        raise SettingsError(f"{where}: must be between {lo} and {hi}")
    return v


def validate_survey(answers: Dict, toolkits: Dict) -> None:
    missing = [q for q in SURVEY_IDS if q not in (answers or {})]
    if missing:
        raise SettingsError(f"survey incomplete: missing {missing}")
    for q, v in answers.items():
        if q not in SURVEY_IDS:
            raise SettingsError(f"unknown survey question {q}")
        _check_choice(v, f"survey.{q}")
    for t, v in (toolkits or {}).items():
        _check_choice(v, f"survey.toolkits.{t}")


def apply_patch(tier: str, doc: Dict, patch: Dict) -> Dict:
    """Validate a settings PATCH and return the new document. Raises SettingsError."""
    blocked = PRO_ONLY_FIELDS & set(patch)
    if blocked and tier != "pro":
        raise SettingsError(f"{sorted(blocked)} need the Pro plan", status=403)
    new = copy.deepcopy(doc)

    for key in patch:
        if key not in {"exceptions", "rules_text", "summary_time", "timezone", "quiet_hours", *PRO_ONLY_FIELDS}:
            raise SettingsError(f"'{key}' can't be changed here")

    if "exceptions" in patch:
        exc = patch["exceptions"] or {}
        clean = {"emails": [], "phrases": []}
        for kind in ("emails", "phrases"):
            for e in (exc.get(kind) or [])[:100]:
                value = str((e or {}).get("value", "")).strip()[:200]
                if not value:
                    continue
                prio = (e.get("priority") or "high").lower()
                _check_choice(prio, f"exceptions.{kind}.priority")
                clean[kind].append({"value": value, "priority": prio, "toolkit": (e.get("toolkit") or None)})
        new["exceptions"] = clean
    if "rules_text" in patch:
        new["rules_text"] = str(patch["rules_text"] or "")[:1000]
    if "summary_time" in patch:
        if not _TIME.match(str(patch["summary_time"])):
            raise SettingsError("summary_time must be HH:MM (24h)")
        new["summary_time"] = patch["summary_time"]
    if "timezone" in patch:
        try:
            ZoneInfo(str(patch["timezone"]))
        except Exception:
            raise SettingsError("timezone must be an IANA name like Asia/Kolkata")
        new["timezone"] = patch["timezone"]
    if "quiet_hours" in patch:
        qh = []
        for w in (patch["quiet_hours"] or [])[:5]:
            if not (_TIME.match(str(w.get("start", ""))) and _TIME.match(str(w.get("end", "")))):
                raise SettingsError("quiet_hours entries need start and end as HH:MM")
            qh.append({"start": w["start"], "end": w["end"]})
        new["quiet_hours"] = qh
    if "storage" in patch:
        st = copy.deepcopy(new.get("storage") or FREE_DEFAULTS["storage"])
        for kind in ("item", "chat"):
            for f in ("count", "minutes"):
                v = ((patch["storage"] or {}).get(kind) or {}).get(f)
                if v is not None:
                    st[kind][f] = _bounded(v, PRO_LIMITS["storage"][kind][f], f"storage.{kind}.{f}")
        new["storage"] = st
    if "batch" in patch:
        b = copy.deepcopy(new.get("batch") or FREE_DEFAULTS["batch"])
        for f in ("size", "minutes"):
            v = (patch["batch"] or {}).get(f)
            if v is not None:
                b[f] = _bounded(v, PRO_LIMITS["batch"][f], f"batch.{f}")
        new["batch"] = b
    if "slack_channels" in patch:
        new["slack_channels"] = [str(c).strip().lstrip("#")[:80] for c in (patch["slack_channels"] or [])[:50] if str(c).strip()]
    return new


def survey_complete_for(doc: Dict, toolkit: str) -> bool:
    s = doc.get("survey") or {}
    return all(q in (s.get("answers") or {}) for q in SURVEY_IDS) and toolkit in (s.get("toolkits") or {})


def in_quiet_hours(doc: Dict, now: Optional[datetime] = None) -> bool:
    now = now or datetime.now(ZoneInfo(doc.get("timezone") or DEFAULT_TZ))
    hm = now.strftime("%H:%M")
    for w in doc.get("quiet_hours") or []:
        s, e = w["start"], w["end"]
        if (s <= hm < e) if s <= e else (hm >= s or hm < e):
            return True
    return False


# ── admin CLI ───────────────────────────────────────────────────────────────

async def set_tier(uid: str, tier: str):
    if tier not in TIERS:
        raise SettingsError(f"tier must be one of {TIERS}")
    async with editing(uid):
        _, doc = await load(uid, strict=True)
        await save(uid, doc, tier=tier)


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(".env")
    if len(sys.argv) == 4 and sys.argv[1] == "set-tier":
        asyncio.run(set_tier(sys.argv[2], sys.argv[3]))
        print(f"tier for {sys.argv[2]} set to {sys.argv[3]}")
    else:
        print("usage: python -m src.services.triggers.settings set-tier <user_id> <free|pro>")
