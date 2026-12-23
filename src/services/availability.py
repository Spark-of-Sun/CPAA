"""Calendar clash check, done in code so it doesn't depend on the model remembering to.

Uses Google Calendar's free/busy tool for the user and every attendee. Calendars that
can't be seen (most people outside the user's organisation) are reported as unknown."""
import json
import re
from datetime import datetime, time, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

TOOL = "GOOGLECALENDAR_FIND_FREE_SLOTS"
WORK_START, WORK_END = time(9), time(18)
STEP = timedelta(minutes=30)
Slot = Tuple[datetime, datetime]


def _dt(value: Any, tz: ZoneInfo) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d.replace(tzinfo=tz) if d.tzinfo is None else d).astimezone(tz)


def _zone(name: Any, default: ZoneInfo) -> ZoneInfo:
    try:
        return ZoneInfo(str(name)) if name else default
    except Exception:
        return default


def event_slot(args: Dict, tz: ZoneInfo) -> Optional[Slot]:
    """Start and end of a create-event call, or None if it has no readable start time."""
    start = _dt(args.get("start_datetime") or args.get("start_time"), _zone(args.get("timezone"), tz))
    if not start:
        return None
    end = _dt(args.get("end_datetime") or args.get("end_time"), _zone(args.get("timezone"), tz))
    if not end or end <= start:
        try:
            length = timedelta(hours=float(args.get("event_duration_hour") or 0), minutes=float(args.get("event_duration_minutes") or 0))
        except (TypeError, ValueError):
            length = timedelta()
        end = start + (length or timedelta(minutes=30))
    return start.astimezone(tz), end.astimezone(tz)


def people(args: Dict) -> List[str]:
    out = []
    for a in args.get("attendees") or []:
        email = a.get("email") if isinstance(a, dict) else a
        if email and "@" in str(email):
            out.append(str(email).strip().lower())
    return out


def _calendars(value: Any) -> Optional[Dict]:
    """Find the {"calendars": {id: {"busy": [...]}}} part, however deeply it is wrapped."""
    if isinstance(value, dict):
        if isinstance(value.get("calendars"), dict):
            return value["calendars"]
        value = list(value.values())
    if isinstance(value, list):
        for v in value:
            found = _calendars(v)
            if found is not None:
                return found
    return None


def check(call: Callable[[Dict], str], slot: Slot, attendees: List[str], tz: ZoneInfo) -> Dict:
    """{"checked", "busy": [who], "unknown": [who], "alternatives": [start, ...]}"""
    start, end = slot
    ids = ["primary"] + [a for a in dict.fromkeys(attendees)]
    day = datetime.combine(start.date(), time.min, tz)
    unknown = {"checked": False, "busy": [], "unknown": ids, "alternatives": []}
    try:
        text = call({"items": ids, "time_min": day.isoformat(), "time_max": (day + timedelta(days=3)).isoformat(), "timezone": tz.key})
        cals = _calendars(json.loads(re.search(r"\{.*\}", text, re.S).group(0)))
    except Exception as e:
        print(f"WARNING: Availability check failed: {type(e).__name__}")
        return unknown
    if not cals:
        return unknown
    found = {str(k).lower(): v for k, v in cals.items() if isinstance(v, dict) and not v.get("errors") and "busy" in v}
    others = [k for k in found if k not in attendees]
    if "primary" not in found and len(others) == 1:  # Google may answer with the real address
        found["primary"] = found[others[0]]
    busy: Dict[str, List[Slot]] = {}
    for who in ids:
        if who in found:
            spans = [(_dt(b.get("start"), tz), _dt(b.get("end"), tz)) for b in found[who]["busy"] or [] if isinstance(b, dict)]
            busy[who] = [(a, b) for a, b in spans if a and b]

    def clash(a: datetime, b: datetime) -> List[str]:
        return [w for w, spans in busy.items() if any(s < b and e > a for s, e in spans)]

    result = {"checked": bool(busy), "busy": clash(start, end), "unknown": [i for i in ids if i not in busy], "alternatives": []}
    if result["busy"]:
        now, options = datetime.now(tz), []
        for n in range(3):
            d = start.date() + timedelta(days=n)
            if n and d.weekday() > 4:
                continue
            t = datetime.combine(d, WORK_START, tz)
            while t + (end - start) <= datetime.combine(d, WORK_END, tz):
                if t > now and not clash(t, t + (end - start)):
                    options.append(t)
                t += STEP
        picked: List[datetime] = []
        for t in sorted(options, key=lambda t: abs(t - start)):
            if all(abs(t - p) >= end - start for p in picked):
                picked.append(t)
            if len(picked) == 3:
                break
        result["alternatives"] = sorted(picked)
    return result


def names(who: List[str]) -> str:
    return ", ".join("the user" if w == "primary" else w for w in who)


def describe(result: Dict, slot: Slot) -> str:
    when = slot[0].strftime("%A %d %B, %I:%M %p")
    if not result["checked"]:
        return "The calendars could not be checked."
    out = [f"{names(result['busy'])}: BUSY at {when}." if result["busy"] else f"Everyone whose calendar is visible is free at {when}."]
    if result["alternatives"]:
        out.append("Free for them instead: " + "; ".join(t.strftime("%A %d %B %I:%M %p") for t in result["alternatives"]) + ".")
    if result["unknown"]:
        out.append(f"Calendar not visible, so not checked: {names(result['unknown'])}.")
    return " ".join(out)


def for_user(result: Dict, slot: Slot) -> str:
    """The same finding, worded for the chat"""
    who = "You're" if result["busy"] == ["primary"] else f"{names(result['busy']).replace('the user', 'you')} {'is' if len(result['busy']) == 1 else 'are'}"
    text = f"📅 I haven't booked that: {who} busy on {slot[0].strftime('%A %d %B at %I:%M %p')}."
    if result["alternatives"]:
        text += "\nFree instead:\n" + "\n".join(f"• {t.strftime('%A %d %B, %I:%M %p')}" for t in result["alternatives"]) + "\nWhich one works?"
    return text
