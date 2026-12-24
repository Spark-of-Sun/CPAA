"""Tasks: storage, agent tools, extraction from trigger items, and reminders."""
import asyncio
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import case, select, update
from sqlalchemy.exc import IntegrityError
from strands import tool

from src.clock import utcnow
from src.database import async_session, read_session
from src.models.db_models import ActionItem
from src.services import audit, conversations, knowledge, web_chats
from src.services.triggers import store
from src.services.triggers.log import tlog

DEFAULT_TZ = "Asia/Kolkata"
PRIORITIES = ("low", "medium", "high")
STATUSES = ("open", "done", "dismissed")
WHEN = ("all", "overdue", "today", "tomorrow", "week", "no_date")
REMIND_BEFORE = timedelta(hours=1)
DAY_REMINDER_HOUR = 9       # tasks due on a day without a time: remind at 09:00
EVENING_REMINDER_HOUR = 18  # or at 18:00 when 09:00 has already passed
SCHEDULER_TICK = 60
MAX_LATE = timedelta(hours=24)  # after downtime, skip reminders older than this


class TaskError(ValueError):
    pass


# ── time helpers (stored naive UTC, shown in the user's timezone) ───────────

async def user_tz(user_id: str) -> ZoneInfo:
    try:
        from src.services.triggers import settings as tsettings
        _, cfg = await tsettings.load(user_id)
        return ZoneInfo(cfg.get("timezone") or DEFAULT_TZ)
    except Exception:
        return ZoneInfo(DEFAULT_TZ)


def _utc(dt: datetime, tz: ZoneInfo) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _local(dt: datetime, tz: ZoneInfo) -> datetime:
    return dt.replace(tzinfo=timezone.utc).astimezone(tz)


def parse_when(value: Optional[str], tz: ZoneInfo) -> tuple:
    """'2026-01-31' or '2026-01-31T15:00' -> (naive UTC, has_time). Empty -> (None, False)."""
    v = (value or "").strip()
    if not v:
        return None, False
    try:
        if len(v) == 10:
            return _utc(datetime.combine(date.fromisoformat(v), time(23, 59)), tz), False
        return _utc(datetime.fromisoformat(v.replace("Z", "+00:00")), tz), True
    except ValueError:
        raise TaskError("Dates must look like 2026-01-31 or 2026-01-31T15:00")


def _default_reminder(due: Optional[datetime], has_time: bool, tz: ZoneInfo) -> Optional[datetime]:
    if not due:
        return None
    now = utcnow()
    if has_time:
        at = due - REMIND_BEFORE
        if at <= now:
            at = due
    else:
        day = _local(due, tz).date()
        at = _utc(datetime.combine(day, time(DAY_REMINDER_HOUR)), tz)
        if at <= now:  # added later on the day itself
            at = _utc(datetime.combine(day, time(EVENING_REMINDER_HOUR)), tz)
    return at if at > now else None


def _day_start(d: date, tz: ZoneInfo) -> datetime:
    return _utc(datetime.combine(d, time.min), tz)


def due_label(t: Dict, tz: ZoneInfo) -> str:
    if not t.get("due_at"):
        return ""
    d = _local(datetime.fromisoformat(t["due_at"].rstrip("Z")), tz)
    days = (d.date() - datetime.now(tz).date()).days
    day = {0: "today", 1: "tomorrow", -1: "yesterday"}.get(days) or d.strftime("%a %d %b")
    return f"{day}, {d.strftime('%I:%M %p').lstrip('0')}" if t["due_has_time"] else day


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat(timespec="seconds") + "Z" if dt else None


def to_dict(r: ActionItem, tz: Optional[ZoneInfo] = None) -> Dict:
    return {
        "id": r.id, "title": r.title, "details": r.details, "assignee": r.assignee,
        "priority": r.priority, "status": r.status,
        "due_at": _iso(r.due_at), "due_has_time": bool(r.due_has_time), "remind_at": _iso(r.remind_at),
        "due_day": _local(r.due_at, tz).date().isoformat() if r.due_at and tz else None,  # the calendar day in the user's timezone
        "source": r.source, "source_url": r.source_url,
        "created_at": _iso(r.created_at), "completed_at": _iso(r.completed_at),
    }


def _choice(v: str, allowed: tuple, what: str) -> str:
    v = (v or "").strip().lower()
    if v not in allowed:
        raise TaskError(f"{what} must be one of: {', '.join(allowed)}")
    return v


# ── CRUD ────────────────────────────────────────────────────────────────────

async def create(user_id: str, title: str, *, due: Optional[str] = None, remind_at: Optional[str] = None,
                 priority: str = "medium", details: Optional[str] = None, assignee: Optional[str] = None,
                 source: str = "chat", source_ref: Optional[str] = None, source_url: Optional[str] = None) -> Optional[Dict]:
    """Returns None when this source item already has a task."""
    title = " ".join((title or "").split())[:300]
    if not title:
        raise TaskError("A task needs a title")
    tz = await user_tz(user_id)
    due_at, has_time = parse_when(due, tz)
    remind, remind_has_time = parse_when(remind_at, tz)
    if remind and not remind_has_time:
        remind = _utc(datetime.combine(_local(remind, tz).date(), time(DAY_REMINDER_HOUR)), tz)
    now = utcnow()
    if remind and remind < now - timedelta(minutes=5):
        raise TaskError("That reminder time has already passed")
    row = ActionItem(
        id=uuid.uuid4().hex[:12], user_id=user_id, title=title, details=(details or None) and details[:4000],
        assignee=(assignee or None) and assignee[:120], priority=_choice(priority, PRIORITIES, "priority"),
        status="open", due_at=due_at, due_has_time=has_time, remind_at=remind or _default_reminder(due_at, has_time, tz),
        source=source[:50], source_ref=source_ref, source_url=source_url or None, created_at=now, updated_at=now)
    async with async_session() as s:
        s.add(row)
        try:
            await s.commit()
        except IntegrityError:
            return None
    return to_dict(row, tz)


async def list_tasks(user_id: str, status: str = "open", when: str = "all", limit: int = 200) -> List[Dict]:
    status = _choice(status, STATUSES + ("all",), "status")
    when = _choice(when, WHEN, "when")
    q = select(ActionItem).where(ActionItem.user_id == user_id)
    if status != "all":
        q = q.where(ActionItem.status == status)
    tz = await user_tz(user_id)
    if when != "all":
        today = datetime.now(tz).date()
        start, tomorrow = _day_start(today, tz), _day_start(today + timedelta(days=1), tz)
        due = ActionItem.due_at
        if when == "no_date":
            q = q.where(due.is_(None))
        elif when == "overdue":
            q = q.where(due < utcnow())
        elif when == "today":
            q = q.where(due >= start, due < tomorrow)
        elif when == "tomorrow":
            q = q.where(due >= tomorrow, due < _day_start(today + timedelta(days=2), tz))
        else:  # week: the next 7 days
            q = q.where(due >= start, due < _day_start(today + timedelta(days=7), tz))
    rank = case((ActionItem.priority == "high", 0), (ActionItem.priority == "medium", 1), else_=2)
    q = q.order_by(ActionItem.due_at.asc().nulls_last(), rank, ActionItem.created_at.desc()).limit(limit)
    async with read_session() as s:
        return [to_dict(r, tz) for r in (await s.execute(q)).scalars().all()]


async def update_task(user_id: str, task_id: str, changes: Dict[str, Any]) -> Optional[Dict]:
    """Only keys present in `changes` are touched. An empty due/remind_at clears it."""
    tz = await user_tz(user_id)
    async with async_session() as s:
        row = (await s.execute(select(ActionItem).where(
            ActionItem.id == task_id, ActionItem.user_id == user_id))).scalar_one_or_none()
        if not row:
            return None
        if "title" in changes:
            title = " ".join((changes["title"] or "").split())[:300]
            if not title:
                raise TaskError("A task needs a title")
            row.title = title
        if "details" in changes:
            row.details = (changes["details"] or "")[:4000] or None
        if "assignee" in changes:
            row.assignee = (changes["assignee"] or "")[:120] or None
        if "priority" in changes:
            row.priority = _choice(changes["priority"], PRIORITIES, "priority")
        if "due" in changes:
            row.due_at, row.due_has_time = parse_when(changes["due"], tz)
            row.remind_at, row.reminded_at = _default_reminder(row.due_at, row.due_has_time, tz), None
        if "remind_at" in changes:
            at, has_time = parse_when(changes["remind_at"], tz)
            if at and not has_time:
                at = _utc(datetime.combine(_local(at, tz).date(), time(DAY_REMINDER_HOUR)), tz)
            if at != row.remind_at:
                if at and at < utcnow() - timedelta(minutes=5):
                    raise TaskError("That reminder time has already passed")
                row.remind_at, row.reminded_at = at, None
        if "status" in changes:
            row.status = _choice(changes["status"], STATUSES, "status")
            row.completed_at = utcnow() if row.status == "done" else None
        row.updated_at = utcnow()
        await s.commit()
        return to_dict(row, tz)


async def delete_task(user_id: str, task_id: str) -> bool:
    async with async_session() as s:
        row = (await s.execute(select(ActionItem).where(
            ActionItem.id == task_id, ActionItem.user_id == user_id))).scalar_one_or_none()
        if not row:
            return False
        await s.delete(row)
        await s.commit()
    return True


# ── extraction (the rater model fills item["task"], see triggers/rater.py) ──

async def save_extracted(user_id: str, item: Dict) -> bool:
    """Store the task found in a rated trigger item. True if a new task was created."""
    t = item.get("task")
    if not t or item.get("priority") == "insignificant":
        return False
    base = dict(priority=item["priority"], assignee=t.get("assignee"), source=item["toolkit"],
                source_ref=item["id"], source_url=item.get("url"),
                details=f"From {item['actor']}: {item['title']}" if item.get("actor") else item.get("title"))
    try:
        try:
            created = await create(user_id, t["title"], due=t.get("due"), **base)
        except TaskError:  # the model returned a date we can't read: keep the task without it
            created = await create(user_id, t["title"], **base)
    except Exception as e:
        tlog.warning(f"task from {item['toolkit']} {item['id']} not saved: {type(e).__name__} {str(e)[:120]}")
        return False
    if created:
        tlog.info(f"task {created['id']} created from {item['toolkit']} {item['id']} for {user_id}")
    return bool(created)


async def summary_block(user_id: str) -> str:
    """'Due soon' section for the daily summary."""
    try:
        tz = await user_tz(user_id)
        overdue = await list_tasks(user_id, when="overdue", limit=5)
        seen = {t["id"] for t in overdue}
        soon = [t for w in ("today", "tomorrow") for t in await list_tasks(user_id, when=w, limit=10) if t["id"] not in seen]
    except Exception as e:
        tlog.warning(f"summary tasks failed for {user_id}: {type(e).__name__} {str(e)[:120]}")
        return ""
    lines = [f"⚠️ {t['title']} (was due {due_label(t, tz)})" for t in overdue]
    lines += [f"• {t['title']} ({due_label(t, tz)})" for t in soon]
    return "\n\n📝 *Your tasks*\n" + "\n".join(lines) if lines else ""


# ── agent tools ─────────────────────────────────────────────────────────────

def make_task_tools(user_id: str, loop: asyncio.AbstractEventLoop) -> list:
    """Task tools bound to one user. The agent runs in a worker thread, while the
    database pool belongs to the main event loop, so calls are handed over to it."""

    def call(coro):
        return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout=30)

    def show(t: Dict, tz: ZoneInfo) -> str:
        bits = [f"[{t['id']}] {t['title']}", f"priority {t['priority']}"]
        if t["due_at"]:
            bits.append(f"due {due_label(t, tz)}")
        if t["assignee"]:
            bits.append(f"for {t['assignee']}")
        if t["status"] != "open":
            bits.append(t["status"])
        if t["source"] not in ("chat", "dashboard"):
            bits.append(f"from {t['source']}")
        return " | ".join(bits)

    @tool
    def add_task(title: str, due: str = "", remind_at: str = "", priority: str = "medium",
                 details: str = "", assignee: str = "") -> str:
        """Save a to-do or reminder. A reminder is sent 1 hour before the due time, or at 9 AM (6 PM if it is already later) if only a date is given.

        Args:
            title: What to do.
            due: Local "2026-01-31" or "2026-01-31T15:00".
            remind_at: Only if a reminder time was asked for, same format.
            priority: low, medium or high.
            details: Extra context.
            assignee: If not the user.
        """
        try:
            t = call(create(user_id, title, due=due, remind_at=remind_at, priority=priority,
                            details=details, assignee=assignee))
            return "Saved: " + show(t, call(user_tz(user_id)))
        except TaskError as e:
            return f"Not saved: {e}"

    @tool(name="list_tasks")
    def list_tasks_tool(when: str = "all", status: str = "open") -> str:
        """List tasks, including ones found in emails and messages.

        Args:
            when: all, overdue, today, tomorrow, week or no_date.
            status: open, done, dismissed or all.
        """
        try:
            rows = call(list_tasks(user_id, status=status, when=when, limit=30))
            tz = call(user_tz(user_id))
            return "\n".join(show(t, tz) for t in rows) or "No matching tasks."
        except TaskError as e:
            return str(e)

    @tool(name="update_task")
    def update_task_tool(task_id: str, status: str = "", title: str = "", due: str = "",
                         remind_at: str = "", priority: str = "") -> str:
        """Change or finish a task.

        Args:
            task_id: From list_tasks.
            status: done, dismissed or open.
            title: New title.
            due: New date or time, or "none".
            remind_at: New time, or "none".
            priority: low, medium or high.
        """
        changes: Dict[str, Any] = {k: v for k, v in dict(
            status=status, title=title, due=due, remind_at=remind_at, priority=priority).items() if v}
        for k in ("due", "remind_at"):
            if changes.get(k, "").lower() == "none":
                changes[k] = ""
        if not changes:
            return "Nothing to change."
        try:
            t = call(update_task(user_id, task_id, changes))
            return "Updated: " + show(t, call(user_tz(user_id))) if t else "No task with that id."
        except TaskError as e:
            return f"Not changed: {e}"

    return [add_task, list_tasks_tool, update_task_tool]


# ── reminders ───────────────────────────────────────────────────────────────

class TaskScheduler:
    """Sends due reminders and purges old audit rows. Safe to run in several workers:
    each reminder is claimed in the database before it is sent."""

    def __init__(self):
        self._job: Optional[asyncio.Task] = None
        self._last_purge: Optional[date] = None

    def start(self):
        self._job = asyncio.create_task(self._run())

    def stop(self):
        if self._job:
            self._job.cancel()

    async def _run(self):
        while True:
            try:
                await self._tick()
            except Exception as e:
                tlog.warning(f"task scheduler: {type(e).__name__} {str(e)[:200]}")
            await asyncio.sleep(SCHEDULER_TICK)

    async def _tick(self):
        now = utcnow()
        async with read_session() as s:
            due = (await s.execute(select(ActionItem).where(
                ActionItem.status == "open", ActionItem.reminded_at.is_(None),
                ActionItem.remind_at <= now, ActionItem.remind_at > now - MAX_LATE).limit(100))).scalars().all()
        for row in due:
            await self._remind(row)
        if self._last_purge != now.date():
            await audit.purge_old()
            await conversations.purge_old()
            await web_chats.purge_old()
            await knowledge.purge_old()
            self._last_purge = now.date()

    async def _remind(self, row: ActionItem):
        from src.services.trigger_service import trigger_service
        from src.services.triggers import settings as tsettings
        try:
            _, cfg = await tsettings.load(row.user_id)
            if tsettings.in_quiet_hours(cfg):
                return  # sent once quiet hours end
        except Exception:
            pass
        async with async_session() as s:
            claimed = await s.execute(update(ActionItem).where(
                ActionItem.id == row.id, ActionItem.reminded_at.is_(None)).values(reminded_at=utcnow()))
            await s.commit()
        if not claimed.rowcount:
            return
        t = to_dict(row)
        when = due_label(t, await user_tz(row.user_id))
        try:
            text = f"⏰ *Reminder:* {row.title}" + (f"\nDue {when}" if when else "")
            status = await trigger_service.send(row.user_id, text)
            if status == "no phone":
                await store.hold(row.user_id, text)  # delivered once they link a number
            tlog.info(f"task reminder {row.id}: {status}")
        except Exception as e:
            tlog.warning(f"task reminder {row.id} failed, trying again: {type(e).__name__} {str(e)[:120]}")
            async with async_session() as s:
                await s.execute(update(ActionItem).where(ActionItem.id == row.id).values(reminded_at=None))
                await s.commit()


task_scheduler = TaskScheduler()
