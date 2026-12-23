"""Turn any Composio trigger payload into one common item.

Item shape (everything later in the pipeline uses only this):
    {id, toolkit, trigger, kind, ts, actor, title, text, url, meta}
text is capped at TEXT_LIMIT characters. The caller must pop "full" (a longer copy, for
rating only) before storing the item; nothing else from the payload is kept.
"""
import hashlib
import json
import re
import time
from typing import Any, Dict, Optional

from src.services.token_saver import clean_text, essential_text
from src.services.triggers.config import kind_of

TEXT_LIMIT = 300
FULL_LIMIT = 800  # "full" is only sent to the rater model; it is never stored
TITLE_LIMIT = 120

_TEXT_KEYS = ["message_text", "preview", "text", "body", "content", "description", "snippet", "summary", "comment", "message"]
_TITLE_KEYS = ["subject", "title", "name", "summary", "event_type", "action"]
_ACTOR_KEYS = ["sender", "from", "author", "user", "creator_email", "organizer", "reporter", "username", "login", "email"]
_URL_KEYS = ["html_link", "htmlLink", "url", "html_url", "link", "permalink", "webViewLink", "web_url"]
_ID_KEYS = ["message_id", "id", "event_id", "ts", "issue_id", "key", "uuid"]

_SLACK_EMOJI = re.compile(r":[a-z0-9_+\-]+:")


_CHANGE = re.compile(r"UPDATED|CHANGED|EDITED|MODIFIED|MOVED", re.I)


def _clip(s: Any, n: int) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _flat_str(v: Any) -> str:
    """Pick something readable out of nested values (dicts like {name, email})."""
    if isinstance(v, dict):
        for k in ("name", "displayName", "display_name", "email", "login", "title", "text", "id"):
            if v.get(k):
                return str(v[k])
        return ""
    if isinstance(v, list):
        return ", ".join(filter(None, (_flat_str(x) for x in v[:3])))
    return "" if v is None else str(v)


def _first(d: Dict, keys, depth: int = 3) -> str:
    """First non-empty value for any of `keys`, searching up to `depth` levels into
    nested dicts (e.g. Jira's {"issue": {"fields": {"summary": ...}}})."""
    for k in keys:
        if k in d and d[k] not in (None, "", [], {}):
            s = _flat_str(d[k])
            if s:
                return s
    if depth > 1:
        for v in d.values():
            if isinstance(v, dict):
                s = _first(v, keys, depth - 1)
                if s:
                    return s
    return ""


def _ts(payload: Dict, event: Dict) -> float:
    for k in ("message_timestamp", "timestamp", "ts", "created_at", "createdAt", "time", "updated"):
        v = payload.get(k)
        if v in (None, ""):
            continue
        try:
            f = float(v)
            return f / 1000 if f > 1e12 else f
        except (TypeError, ValueError):
            pass
        try:
            from datetime import datetime
            return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    return time.time()


def _item_id(toolkit: str, trigger: str, payload: Dict) -> str:
    everything = json.dumps(payload, sort_keys=True, default=str)
    raw = _first(payload, _ID_KEYS, depth=1) or everything[:500]
    if _CHANGE.search(trigger):  # the same thing can change more than once; each change is news
        raw = f"{raw}:{hashlib.sha1(everything.encode()).hexdigest()}"
    elif payload.get("start_time") or payload.get("start"):
        raw = f"{raw}:{json.dumps(payload.get('start_time') or payload.get('start'), sort_keys=True, default=str)}"
    return hashlib.sha1(f"{toolkit}:{trigger}:{raw}".encode()).hexdigest()[:16]


# ── toolkit-specific mappings ───────────────────────────────────────────────

def _gmail(p: Dict) -> Dict:
    labels = p.get("label_ids") or p.get("labelIds") or []
    return {
        "actor": p.get("sender") or "",
        "title": p.get("subject") or "(no subject)",
        "text": p.get("preview") or p.get("message_text") or "",
        "full": p.get("message_text") or p.get("preview") or "",
        "url": f"https://mail.google.com/mail/u/0/#inbox/{p.get('thread_id') or p.get('message_id', '')}",
        "meta": {"to": p.get("to", ""), "labels": labels[:10], "thread_id": p.get("thread_id")},
    }


def _slack(p: Dict) -> Optional[Dict]:
    # text + emoji only: drop bots, files-only messages, edits/joins
    if p.get("bot_id") or p.get("subtype") in ("bot_message", "channel_join", "channel_leave", "message_changed", "message_deleted"):
        return None
    text = p.get("text") or ""
    if not text.strip():
        return None
    return {
        "actor": p.get("user") or "",
        "title": f"#{p.get('channel', '')}" if p.get("channel_type") != "im" else "Direct message",
        "text": text,
        "url": "",
        "meta": {"channel": p.get("channel"), "channel_type": p.get("channel_type"), "ts": p.get("ts"),
                 "thread_ts": p.get("thread_ts"), "emoji": _SLACK_EMOJI.findall(text)[:10]},
    }


def _gcal(p: Dict) -> Dict:
    start = p.get("start_time")
    if not start and isinstance(p.get("start"), dict):
        start = p["start"].get("dateTime") or p["start"].get("date")
    mins = p.get("minutes_until_start")
    return {
        "actor": p.get("creator_email") or p.get("organizer_email") or _flat_str(p.get("organizer")),
        "title": p.get("summary") or p.get("title") or "Calendar event",
        "text": " ".join(filter(None, [
            f"starts in {mins} min" if mins is not None else "",
            f"at {start}" if start else "",
            _clip(p.get("description"), 150),
            p.get("location") or "",
        ])),
        "url": p.get("html_link") or p.get("htmlLink") or p.get("hangout_link") or "",
        "meta": {"event_id": p.get("event_id") or p.get("id")},
    }


_MAPPERS = {"gmail": _gmail, "slack": _slack, "googlecalendar": _gcal}


def _generic(p: Dict) -> Dict:
    return {
        "actor": _first(p, _ACTOR_KEYS),
        "title": _first(p, _TITLE_KEYS),
        "text": _first(p, _TEXT_KEYS),
        "url": _first(p, _URL_KEYS),
        "meta": {},
    }


def normalize(event: Dict) -> Optional[Dict]:
    """event = Composio TriggerEvent (from subscribe() or parse()). None = skip it."""
    toolkit = (event.get("toolkit_slug") or (event.get("trigger_slug") or "").split("_")[0]).lower()
    trigger = event.get("trigger_slug") or ""
    payload = event.get("payload") or {}
    if not isinstance(payload, dict) or not toolkit:
        return None

    mapped = _MAPPERS.get(toolkit, _generic)(payload)
    if mapped is None:
        return None
    if not (mapped.get("title") or mapped.get("text")):
        mapped = {**mapped, **{k: v for k, v in _generic(payload).items() if v and not mapped.get(k)}}
    if not (mapped.get("title") or mapped.get("text")):
        mapped["title"] = trigger.replace("_", " ").title()

    return {
        "id": _item_id(toolkit, trigger, payload),
        "toolkit": toolkit,
        "trigger": trigger,
        "kind": kind_of(toolkit),
        "ts": _ts(payload, event),
        "actor": _clip(mapped.get("actor"), 120),
        "title": _clip(mapped.get("title"), TITLE_LIMIT),
        "text": _clip(clean_text(_flat_str(mapped.get("text"))), TEXT_LIMIT),
        "full": essential_text(_flat_str(mapped.get("full") or mapped.get("text")), FULL_LIMIT),
        "url": _clip(mapped.get("url"), 300),
        "meta": mapped.get("meta") or {},
    }
