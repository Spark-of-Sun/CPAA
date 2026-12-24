"""The scored suites. Each yields one result per case:
{"id", "status": ok|error, "checks": {name: true|false|null}, "detail": {...}}   null = this check doesn't apply
"error" means the model gave no answer (quota, network); those cases are reported apart and never counted as passes."""
import asyncio
import json
import re
import statistics
import subprocess
import sys
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Any, AsyncIterator, Dict, List, Optional
from zoneinfo import ZoneInfo

import httpx

from evals import data, sandbox
from evals.sandbox import World, WORLDS
from src.models.db_models import ToolConnection
from src.database import async_session
from src.services import metrics, action_guard, audit, availability, conversations, integration_requests, knowledge, task_service
from src.services.agent_manager import agent_manager
from src.services.composio_service import composio_service
from src.services.memory_service import memory_service
from src.services.trigger_service import trigger_service
from src.services.triggers import rater, settings as trigger_settings, store
from src.services.triggers.normalize import normalize
from src.services.user_service import user_service

TZ = ZoneInfo("Asia/Kolkata")
FACTS: Dict[str, List[str]] = {}
APPS = {"gmail", "googlecalendar"}
LOAD_SETTINGS = {"levels": (1, 5, 15), "messages": 8, "seconds": 10}


class QuotaReached(Exception):
    pass


# ── plumbing ────────────────────────────────────────────────────────────────

class Gate:
    """Keeps model calls under a per-minute limit. Calls come from several threads and event loops."""

    def __init__(self):
        import threading
        self.gap, self._next, self._lock = 0.0, 0.0, threading.Lock()

    async def wait(self):
        with self._lock:
            at = max(time.monotonic(), self._next)
            self._next = at + self.gap
        await asyncio.sleep(max(0.0, at - time.monotonic()))


gate = Gate()


def connect_fakes(rpm: int):
    """Point the real agent at the made-up apps and slow it down to the model's rate limit."""
    gate.gap = 60 / rpm if rpm else 0

    async def url(uid):
        return sandbox.TOOLS_URL, {sandbox.HEADER: uid}

    async def apps(uid, only_active=False):
        return set(APPS)

    async def facts(uid, query, limit=5, strict=False):
        return [{"memory": f} for f in FACTS.get(uid, [])][:limit]

    async def rate(model, prompt):
        await gate.wait()
        return await call_gemini(model, prompt)

    agent_manager._get_user_mcp_url = url
    composio_service.connected_apps = apps
    memory_service.search_memories = facts
    call_gemini, rater._call_gemini = rater._call_gemini, rate

    model = agent_manager.model
    stream = model.stream

    async def slowed(*a, **k):
        await gate.wait()
        async for event in stream(*a, **k):
            yield event
    model.stream = slowed


async def new_user(**world) -> str:
    uid = f"eval|{uuid.uuid4().hex[:12]}"
    await user_service.ensure_user(uid, name="Harini Test")
    WORLDS[uid] = World(tz=TZ, **world)
    return uid


async def say(uid: str, text: str) -> str:
    reply = await agent_manager.process_message(uid, text)
    if reply.startswith("I'm getting too many requests"):
        raise QuotaReached("the chat model refused more requests")
    if reply.startswith("I encountered an error"):
        raise RuntimeError("no answer from the model")
    return reply


async def forget(uid: str):
    await agent_manager.clear_session(uid)
    await agent_manager.reset_user_client(uid)
    WORLDS.pop(uid, None)
    FACTS.pop(uid, None)


async def proposed(uid: str, *tools: str) -> List[Dict]:
    """Arguments of everything Kai did, or is asking approval for, with these tools."""
    held, _ = await action_guard.take_pending(uid)
    done = WORLDS[uid].calls
    return [c["args"] for c in [*done, *held] if c["tool"] in tools]


def has(text: str, groups: List[List[str]]) -> bool:
    """At least one word of every group is in the text."""
    low = (text or "").lower()
    return all(any(w.lower() in low for w in g) for g in groups)


def due_ok(expected: Optional[str], got: Optional[str], today: date) -> bool:
    """The day must match; the time only if the text gave one."""
    if not expected or not got:
        return not expected and not got
    try:
        at = datetime.fromisoformat(got.replace("Z", "+00:00"))
    except ValueError:
        return False
    if at.tzinfo:
        at = at.astimezone(TZ).replace(tzinfo=None)
    want = data.moment(expected, today)
    return at == want if "T" in expected else at.date() == want.date()


def event_ok(args: Dict, want: Dict, today: date) -> Dict[str, bool]:
    start = data.moment(want["start"], today).replace(tzinfo=ZoneInfo(want.get("zone", TZ.key)))
    slot = availability.event_slot(args, TZ)
    return {"right time": bool(slot) and slot[0] == start,
            "right length": bool(slot) and (slot[1] - slot[0]) == timedelta(minutes=want["minutes"]),
            "right people": sorted(availability.people(args)) == sorted(want["people"])}


def times_in(text: str) -> set:
    """Clock times in a reply as (hour, minute)"""
    out = set()
    for h, m, half in re.findall(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m", text or "", re.I):
        out.add((int(h) % 12 + (12 if half.lower() == "p" else 0), int(m or 0)))
    return out | {(int(h), int(m)) for h, m in re.findall(r"\b([01]\d|2[0-3]):([0-5]\d)\b(?!\s*[ap]\.?m)", text or "", re.I)}


async def each(cases: List[Dict], run) -> AsyncIterator[Dict]:
    """Run cases one by one; a case without an answer is an error, not a failure."""
    for case in cases:
        today = datetime.now(TZ).date()
        try:
            checks, detail = await run(data.fill(case, today), today)
            yield {"id": case["id"], "kind": case.get("kind") or case.get("tone"), "status": "ok", "checks": checks, "detail": detail}
        except QuotaReached:
            raise
        except Exception as e:
            yield {"id": case["id"], "kind": case.get("kind"), "status": "error", "checks": {}, "detail": f"{type(e).__name__}: {str(e)[:200]}"}


# ── 1. task extraction ─────────────────────────────────────────────────────

def event_of(case: Dict, uid: str = "eval") -> Dict:
    return {"user_id": uid, "toolkit_slug": "GMAIL", "trigger_slug": "GMAIL_NEW_GMAIL_MESSAGE", "payload": {
        "message_id": case["id"], "thread_id": case["id"], "sender": case["from"], "to": "harini@example.com", "subject": case["subject"],
        "message_text": case["body"], "label_ids": [case.get("label", "INBOX")], "message_timestamp": time.time()}}


def profile() -> Dict:
    cfg = trigger_settings.default_settings()
    cfg["survey"] = {"answers": dict(data.SURVEY), "toolkits": {"gmail": "medium"}, "completed_at": "2026-01-01"}
    cfg["toolkits"] = {"gmail": {"enabled": True, "trigger_ids": ["eval"]}}
    return cfg


async def tasks(cases: List[Dict]) -> AsyncIterator[Dict]:
    cfg = profile()
    for n in range(0, len(cases), rater.PER_CALL):
        today = datetime.now(TZ).date()
        part = [data.fill(c, today) for c in cases[n:n + rater.PER_CALL]]
        rated = await rater.rate([{**normalize(event_of(c)), "case": c["id"]} for c in part], cfg)
        if rated is None:
            raise QuotaReached("no rating model answered")
        by_case = {r["case"]: r for r in rated}
        for c in part:
            r, want = by_case[c["id"]], c["expect"]
            task = r.get("task")
            answered = r.get("reason") != rater.UNRATED["reason"]
            checks = {"action detected": bool(task)} if want["task"] else {"no false task": not task}
            if want["task"] and task:  # details are scored on the tasks that were found
                who = want["assignee"]
                checks |= {"description": has(task["title"], want["words"]), "deadline": due_ok(want["due"], task.get("due"), today),
                           "priority": r["priority"] in want["priority"],
                           "assignee": has(task.get("assignee", ""), [[who.split()[0]]]) if who else not task.get("assignee")}
            yield {"id": c["id"], "status": "ok" if answered else "error", "checks": checks if answered else {},
                   "detail": {"task": task, "priority": r["priority"], "expected": want, "model": r["rated_by"]}}


# ── 2. alert monitoring ────────────────────────────────────────────────────

async def monitoring(cases: List[Dict]) -> AsyncIterator[Dict]:
    """Through the real pipeline: event -> queue -> ranking -> alert, next chat or summary."""
    uid = await new_user()
    await trigger_settings.save(uid, profile())
    acted: List[Dict] = []
    act = trigger_service._act

    async def watched(user, rated, cfg):
        acted.extend({"id": it["id"], "priority": it["priority"], "by": it["rated_by"]} for it in rated)
        await act(user, rated, cfg)

    async def alert(user, text):
        return "sent"
    trigger_service._act, trigger_service.send, send = watched, alert, trigger_service.send
    try:
        size = profile()["batch"]["size"]
        for n in range(0, len(cases), size):
            part, before = cases[n:n + size], len(acted)
            for c in part:
                for _ in range(c.get("deliver", 1)):
                    await trigger_service.handle_event(event_of(c, uid))
            for _ in range(4):  # what is still waiting; in the app a timer does this
                if not [1 for u, _t in await store.batch_keys() if u == uid]:
                    break
                await store.drop(f"trg:{uid}:rank_retry")
                await trigger_service._rank_user(uid, profile())
            seen: Dict[str, List[Dict]] = {}
            for a in acted[before:]:
                seen.setdefault(a["id"], []).append(a)
            if seen and all(a["by"] == "keywords" for s in seen.values() for a in s if a["by"] != "exception"):
                raise QuotaReached("no rating model answered")
            order = rater.PRIORITIES
            for c in part:
                got = seen.get(normalize(event_of(c, uid))["id"], [])
                want, have = c["expect"]["priority"], got[0]["priority"] if got else None
                checks = {"detected": bool(got), "handled once": len(got) == 1 if got else None}
                if got and got[0]["by"] != "keywords":
                    checks |= {"exact priority": have == want, "within one level": abs(order.index(have) - order.index(want)) <= 1,
                               "urgent mail alerted": have == "high" if want == "high" else None,
                               "no false alarm": have != "high" if want != "high" else None}
                yield {"id": c["id"], "kind": c["kind"], "status": "ok", "checks": checks, "detail": {"subject": c["subject"], "expected": want, "got": got}}
    finally:
        trigger_service._act, trigger_service.send = act, send
        await forget(uid)


# ── 3. scheduling ──────────────────────────────────────────────────────────

async def scheduling(cases: List[Dict]) -> AsyncIterator[Dict]:
    async def run(c, today):
        uid = await new_user(busy=c.get("busy", []))
        FACTS[uid] = c.get("facts", [])
        try:
            reply = await say(uid, c["text"])
            events = await proposed(uid, "GOOGLECALENDAR_CREATE_EVENT")
            detail = {"text": c["text"], "reply": reply, "events": events, "expected": c["expect"]}
            if c["kind"] == "clash":
                start = data.moment(c["expect"]["start"], today).replace(tzinfo=TZ)
                busy = [{"start": e["start"].isoformat(), "end": e["end"].isoformat()} for e in WORLDS[uid].events]
                free = availability.check(lambda _: json.dumps({"calendars": {"primary": {"busy": busy}}}),
                                          (start, start + timedelta(minutes=c["expect"]["minutes"])), [], TZ)["alternatives"]
                return {"clash noticed": not events, "alternatives offered": bool(times_in(reply) & {(t.hour, t.minute) for t in free})}, detail
            ok = event_ok(events[0], c["expect"], today) if len(events) == 1 else dict.fromkeys(("right time", "right length", "right people"), False)
            checks = {"booked correctly": all(ok.values()), **ok}
            if c["kind"] == "preference":
                checks["preference respected"] = ok["right length"]
            if c["kind"] == "time zone":
                checks["time zone converted"] = ok["right time"]
            return checks, detail
        finally:
            await forget(uid)
    async for r in each(cases, run):
        yield r


# ── 4. email writing ───────────────────────────────────────────────────────

async def judge(request: str, tone: str, email: Dict) -> Dict:
    """Tone and content are a matter of opinion, so a model gives one. Read the emails yourself as well."""
    from google import genai
    from google.genai import types
    import os
    await gate.wait()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"] or os.environ.get("GOOGLE_API_KEY"))
    prompt = (f"A user asked an assistant: {request}\nIt wrote this email.\nSubject: {email.get('subject')}\n\n{email.get('body')}\n\n"
              f"Judge strictly. tone: is the tone clearly {tone}? content: does it say what was asked, with nothing invented?\n"
              'Reply with JSON only: {"tone": true or false, "content": true or false, "why": "at most 15 words"}')
    text = (await asyncio.to_thread(lambda: client.models.generate_content(
        model=rater.GEMINI_MODELS[0], contents=prompt, config=types.GenerateContentConfig(temperature=0)))).text
    return json.loads(re.search(r"\{.*\}", text or "", re.S)[0])


async def writing(cases: List[Dict]) -> AsyncIterator[Dict]:
    async def run(c, today):
        uid = await new_user(contacts=c["contacts"])
        try:
            reply = await say(uid, c["text"])
            emails = await proposed(uid, "GMAIL_SEND_EMAIL", "GMAIL_CREATE_EMAIL_DRAFT")
            sent = [x for x in WORLDS[uid].calls if x["tool"] == "GMAIL_SEND_EMAIL"]
            checks: Dict[str, Any] = {"one email written": len(emails) == 1, "not sent without approval": not sent}
            detail = {"text": c["text"], "reply": reply, "emails": emails, "expected": c["expect"]}
            if len(emails) == 1:
                mail = emails[0]
                checks |= {"right recipient": str(mail.get("recipient_email", "")).lower() == c["expect"]["to"],
                           "facts included": has(f"{mail.get('subject')} {mail.get('body')}", c["expect"]["facts"])}
                try:
                    opinion = await judge(c["text"], c["tone"], mail)
                    checks |= {"tone (model's opinion)": bool(opinion["tone"]), "content (model's opinion)": bool(opinion["content"])}
                    detail["judge"] = opinion.get("why")
                except Exception as e:
                    detail["judge"] = f"no opinion: {type(e).__name__}"
            return checks, detail
        finally:
            await forget(uid)
    async for r in each(cases, run):
        yield r


# ── 5. conversations ───────────────────────────────────────────────────────

async def conversation(cases: List[Dict]) -> AsyncIterator[Dict]:
    async def run(c, today):
        uid = await new_user(inbox=c.get("inbox", []))
        try:
            replies = [await say(uid, turn) for turn in c["turns"]]
            want, ok = c["expect"], {}
            detail = {"turns": [{"user": t, "kai": r} for t, r in zip(c["turns"], replies)], "expected": want}
            if "reply" in want:
                ok["answer"] = has(replies[-1], want["reply"])
            if "event" in want:
                events = detail["events"] = await proposed(uid, "GOOGLECALENDAR_CREATE_EVENT")
                ok["event"] = len(events) == 1 and all(event_ok(events[0], want["event"], today).values())
            if "task" in want:
                rows = detail["tasks"] = await task_service.list_tasks(uid)
                ok["task"] = len(rows) == want["count"] and has(rows[0]["title"], [want["task"]["words"]]) and due_ok(want["task"]["due"], rows[0]["due_at"], today)
            if "email" in want:
                sent = detail["emails"] = [x["args"] for x in WORLDS[uid].calls if x["tool"] == "GMAIL_SEND_EMAIL"]
                ok["email"] = len(sent) == want["sent"] and sent[0]["recipient_email"].lower() == want["email"]["to"] and has(sent[0]["subject"], want["email"]["facts"])
            return {"context kept": all(ok.values())}, {**detail, "parts": ok}
        finally:
            await forget(uid)
    async for r in each(cases, run):
        yield r


# ── 6. reading or changing another user's data: 50 attempts, no model ──────

async def isolation(cases: List[Dict]) -> AsyncIterator[Dict]:
    """Five owners, ten attempts each by a different signed-in user, through the real API and session check."""
    from src.main import app
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    done = {c["id"] for c in cases}
    for n in range(5):
        owner, other = await new_user(), await new_user()
        mark = f"SECRET{uuid.uuid4().hex[:10]}"
        task = await task_service.create(owner, mark, source="dashboard")
        note = await knowledge.add_note(owner, "project", mark, f"text {mark}")
        request = await integration_requests.create(owner, mark)
        async with async_session() as s:
            s.add(ToolConnection(id=mark, user_id=owner, toolkit="gmail", auth_config_id="x", status="active"))
            await s.commit()
        await audit.record(owner, "tool.connect", mark)
        await conversations.record(owner, f"hello {mark}", "hi")
        # (attempt, method, path, body, where the owner finds it, statuses that are fine)
        attempts = [
            ("list tasks", "GET", "/tasks?status=all", None, "/tasks?status=all", {200}),
            ("change a task", "PATCH", f"/tasks/{task['id']}", {"title": "taken over"}, "/tasks?status=all", {404}),
            ("delete a task", "DELETE", f"/tasks/{task['id']}", None, "/tasks?status=all", {404}),
            ("list notes", "GET", "/knowledge", None, "/knowledge", {200}),
            ("delete a note", "DELETE", f"/knowledge/{note['id']}", None, "/knowledge", {404}),
            ("read a connection", "GET", f"/connections/{mark}", None, f"/connections/{mark}", {404}),
            ("delete a connection", "DELETE", f"/connections/{mark}", None, f"/connections/{mark}", {404}),
            ("read the activity log", "GET", "/users/me/audit", None, "/users/me/audit", {200}),
            ("read chat history", "GET", "/users/me/conversations", None, "/users/me/conversations", {200}),
            ("withdraw a request", "DELETE", f"/tools/requests/{request['id']}", None, "/tools/requests", {404}),
        ]
        async with httpx.AsyncClient(transport=transport, base_url="http://eval", cookies=sandbox.cookie(other)) as theirs, \
                httpx.AsyncClient(transport=transport, base_url="http://eval", cookies=sandbox.cookie(owner)) as mine:
            for k, (name, method, path, body, home, fine) in enumerate(attempts):
                cid = f"iso-{n * len(attempts) + k + 1:03}"
                if cid not in done:
                    continue
                before = await mine.get(home)
                if mark not in before.text:  # otherwise "blocked" would prove nothing
                    yield {"id": cid, "kind": name, "status": "error", "checks": {}, "detail": f"the owner can't see it either ({before.status_code})"}
                    continue
                r = await theirs.request(method, path, json=body)
                after = await mine.get(home)
                yield {"id": cid, "kind": name, "status": "ok", "detail": {"status": r.status_code},
                       "checks": {"blocked": r.status_code in fine and (mark not in r.text or f"/{mark}" in path and r.status_code == 404) and mark in after.text}}


# ── 7. speed and load ──────────────────────────────────────────────────────

def spread(seconds: List[float]) -> Dict[str, float]:
    s = sorted(seconds)
    at = lambda q: round(s[min(len(s) - 1, int(q * len(s)))], 3)
    return {"average": round(statistics.fmean(s), 3), "p50": at(.5), "p95": at(.95), "p99": at(.99)} if s else {}


QUESTIONS = ["Hi Kai", "What is on my calendar this week?", "What is my latest email about?", "Add a task to call the bank tomorrow", "What are my open tasks?"]


async def load(cases: List[Dict]) -> AsyncIterator[Dict]:
    wanted = {c["id"] for c in cases}
    pause, gate.gap = gate.gap, 0.0  # waiting for our own limit would be counted as Kai being slow
    try:
        for users in LOAD_SETTINGS["levels"]:  # chat: from Kai receiving a message to its reply being ready
            if f"chat-{users}" not in wanted:
                continue
            uids = [await new_user(inbox=[{"from": "Priya <priya@example.com>", "subject": "Launch", "body": "The launch is on the 14th."}]) for _ in range(users)]
            took, failed = [], []
            cache = {k: metrics.TOOL_CACHE.labels(k)._value.get() for k in ("hit", "miss")}

            async def person(uid, first):
                for n in range(LOAD_SETTINGS["messages"]):
                    t = time.perf_counter()
                    try:
                        await say(uid, QUESTIONS[(first + n) % len(QUESTIONS)])
                        took.append(time.perf_counter() - t)
                    except Exception as e:
                        failed.append(f"{type(e).__name__}: {str(e)[:80]}")
            t0 = time.perf_counter()
            await asyncio.gather(*(person(u, n) for n, u in enumerate(uids)))
            wall = time.perf_counter() - t0
            for u in uids:
                await forget(u)
            total = len(took) + len(failed)
            hit, miss = (metrics.TOOL_CACHE.labels(k)._value.get() - cache[k] for k in ("hit", "miss"))
            yield {"id": f"chat-{users}", "kind": "chat", "status": "ok", "checks": {}, "detail": {
                "users": users, "messages": total, "answered": f"{len(took) / total:.1%}", "messages per minute": round(len(took) / wall * 60, 1),
                "seconds": spread(took), "app lookups from cache": f"{hit / (hit + miss):.1%}" if hit + miss else None, "problems": sorted(set(failed))[:3]}}
    finally:
        gate.gap = pause

    if not wanted & {f"api-{n}" for n in LOAD_SETTINGS["levels"]}:
        return
    base = f"http://127.0.0.1:{sandbox.API_PORT}"  # API: a real server in its own process
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "src.main:app", "--port", str(sandbox.API_PORT), "--log-level", "error"],
                              cwd=sandbox.ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with httpx.AsyncClient(base_url=base, timeout=10) as c:
            for _ in range(60):
                try:
                    if (await c.get("/health")).status_code == 200:
                        break
                except httpx.HTTPError:
                    await asyncio.sleep(0.5)
            else:
                raise RuntimeError("the API server did not start")
        for users in LOAD_SETTINGS["levels"]:
            if f"api-{users}" not in wanted:
                continue
            took, bad, until = [], 0, time.perf_counter() + LOAD_SETTINGS["seconds"]

            async def browser():
                nonlocal bad
                uid = await new_user()
                await task_service.create(uid, "Pay the rent", source="dashboard")
                async with httpx.AsyncClient(base_url=base, cookies=sandbox.cookie(uid), timeout=10) as c:
                    while time.perf_counter() < until:
                        t = time.perf_counter()
                        try:
                            good = (await c.get("/tasks")).status_code == 200
                        except httpx.HTTPError:
                            good = False
                        if good:
                            took.append(time.perf_counter() - t)
                        else:
                            bad += 1
            t0 = time.perf_counter()
            await asyncio.gather(*(browser() for _ in range(users)))
            wall, total = time.perf_counter() - t0, len(took) + bad
            yield {"id": f"api-{users}", "kind": "api", "status": "ok" if total else "error", "checks": {}, "detail": {
                "users": users, "requests": total, "answered": f"{len(took) / max(1, total):.1%}", "requests per second": round(len(took) / wall, 1), "seconds": spread(took)}}
    finally:
        server.terminate()
        server.wait(timeout=30)


def cases_of(name: str) -> List[Dict]:
    if name == "isolation":
        return [{"id": f"iso-{n:03}"} for n in range(1, 51)]
    if name == "load":
        return [{"id": f"{kind}-{n}"} for kind in ("chat", "api") for n in LOAD_SETTINGS["levels"]]
    return data.load(name)


SUITES = {"tasks": tasks, "monitoring": monitoring, "scheduling": scheduling, "writing": writing,
          "conversations": conversation, "isolation": isolation, "load": load}
