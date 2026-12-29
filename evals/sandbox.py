"""A closed place to run the evaluation in: throwaway database and Redis in Docker, a made-up Gmail and Calendar.

Nothing real can be touched. Every setting in .env is blanked except numbers, on/off switches and the chosen
model's key, so WhatsApp, Composio, Mem0 and Neon can't be reached, and connections to other hosts are refused."""
import json
import os
import re

import socket
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta
from cryptography.fernet import Fernet
from pathlib import Path
from typing import Dict, List

from evals.data import moment

ROOT = Path(__file__).parent.parent
PG_PORT, REDIS_PORT, TOOLS_PORT, API_PORT = 5441, 6391, 8091, 8092
CONTAINERS = {"cpaa-eval-pg": ["-e", "POSTGRES_PASSWORD=eval", "-p", f"127.0.0.1:{PG_PORT}:5432", "postgres:16-alpine"],
              "cpaa-eval-redis": ["-p", f"127.0.0.1:{REDIS_PORT}:6379", "redis:7-alpine"]}
SECRET = "eval-only-secret"
# provider -> (keys it may keep from .env, hosts it may reach)
PROVIDERS = {
    "google": (("GEMINI_API_KEY", "GOOGLE_API_KEY"), (".googleapis.com",)),
    "bedrock": (("AWS_REGION", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_BEARER_TOKEN_BEDROCK"), (".amazonaws.com",)),
    "claude": (("ANTHROPIC_API_KEY", "CLAUDE_API_KEY"), (".anthropic.com",)),
    "openai": (("OPENAI_API_KEY",), (".openai.com",)),
    "stub": ((), ()),
}
GEMINI = PROVIDERS["google"]


def isolate(provider: str, model: str):
    """Must run before anything from src is imported."""
    if any(m == "src" or m.startswith("src.") for m in sys.modules):
        raise RuntimeError("isolate() has to run before the app is imported")
    from dotenv import dotenv_values
    env = {**dotenv_values(ROOT / ".env"), **os.environ} if (ROOT / ".env").exists() else dict(os.environ)
    names = set(dotenv_values(ROOT / ".env")) if (ROOT / ".env").exists() else set()
    keep = set(PROVIDERS[provider][0]) | (set(GEMINI[0]) if provider != "stub" else set())  # Gemini rates the emails
    for k in names | {"COMPOSIO_API_KEY", "MEM0_API_KEY", "WHATSAPP_ACCESS_TOKEN"}:
        plain = re.fullmatch(r"[\d.]{1,9}|on|off|true|false|yes|no", env.get(k) or "", re.I)  # a limit or a switch
        os.environ[k] = (env.get(k) or "") if k in keep or plain else ""  # blank, or load_dotenv() would bring it back
    os.environ.update({
        "DATABASE_URL": f"postgresql+asyncpg://postgres:eval@127.0.0.1:{PG_PORT}/postgres", "REDIS_URL": f"redis://127.0.0.1:{REDIS_PORT}/0",
        "SECRET_KEY": SECRET, "MODE": "local", "FRONTEND_URL": "http://localhost:3000", "RATE_LIMIT_PER_MINUTE": "1000000",
        "AUTH0_DOMAIN": "eval.invalid", "AUTH0_CLIENT_ID": "x", "AUTH0_CLIENT_SECRET": "x", "SESSION_CACHE_TTL": "3600",
        "AGENT_SESSION_TYPE": "file", "AGENT_SESSION_DIR": str(ROOT / "evals/results/.sessions"), "TRIGGER_LOG_DIR": str(ROOT / "evals/results/.logs"),
        "TRIGGER_ENCRYPTION_KEY": Fernet.generate_key().decode(), "EMBEDDING_PROVIDER": "off", "LOCAL_MODEL_RERANKER": "off",
        "TRIGGER_GEMINI_MODELS": env.get("TRIGGER_GEMINI_MODELS") or "gemini-3.5-flash-lite",
        "TRIGGER_FALLBACK_MODEL": env.get("TRIGGER_FALLBACK_MODEL") or "off" if provider == "bedrock" else "off",  # never spend on AWS unasked
        "MODEL_PROVIDER": "google" if provider == "stub" else provider,
        "MODEL_ID": model or ((env.get("MODEL_ID") or "") if (env.get("MODEL_PROVIDER") or "").lower() == provider else ""),
    })
    os.environ["AWS_REGION"] = os.environ.get("AWS_REGION") or "ap-south-1"
    os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
    if provider == "stub":
        os.environ["GEMINI_API_KEY"] = "not-used"
    allowed = PROVIDERS[provider][1] + (GEMINI[1] if provider != "stub" else ())
    real = socket.getaddrinfo

    def guarded(host, *a, **k):
        h = host.decode() if isinstance(host, bytes) else host
        if h in (None, "localhost", "127.0.0.1", "::1", "0.0.0.0") or str(h).endswith(allowed or ("\0",)):
            return real(host, *a, **k)
        raise socket.gaierror(f"evals: connection to {h} refused")
    socket.getaddrinfo = guarded
    os.chdir(ROOT)


def start():
    for port in (PG_PORT, REDIS_PORT, TOOLS_PORT, API_PORT):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                raise SystemExit(f"Port {port} is in use. If an earlier run was interrupted: docker stop {' '.join(CONTAINERS)}")
    try:
        _start()
    except BaseException:
        stop()
        raise


def _start():
    for name, args in CONTAINERS.items():
        subprocess.run(["docker", "run", "-d", "--rm", "--name", name, *args], check=True, stdout=subprocess.DEVNULL)
    for _ in range(60):  # -h: the image restarts once while it sets itself up, and that one only listens locally
        if subprocess.run(["docker", "exec", "cpaa-eval-pg", "pg_isready", "-h", "127.0.0.1", "-U", "postgres"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            break
        time.sleep(1)
    else:
        raise SystemExit("The test database did not start")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stop():
    subprocess.run(["docker", "stop", "-t", "2", *CONTAINERS], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ── the made-up Gmail and Google Calendar ──────────────────────────────────

class World:
    """What one test user's apps contain, and every change Kai made to them."""

    def __init__(self, busy: List[Dict] = (), inbox: List[Dict] = (), contacts: Dict[str, str] = None, tz=None):
        self.inbox, self.contacts, self.tz, self.calls = list(inbox), contacts or {}, tz, []
        self.events = []
        for n, b in enumerate(busy):
            start = moment(b["start"], date.today()).replace(tzinfo=tz)
            self.events.append({"id": f"event{n}", "summary": b["title"], "start": start, "end": start + timedelta(minutes=b["minutes"])})


WORLDS: Dict[str, World] = {}
HEADER = "x-eval-user"
TOOLS_URL = f"http://127.0.0.1:{TOOLS_PORT}/mcp"


def start_tools():
    """Tool server with the names and arguments Composio uses. The user is known by a request header."""
    import uvicorn
    from mcp.server.fastmcp import Context, FastMCP
    server = FastMCP("evals", host="127.0.0.1", port=TOOLS_PORT)

    def world(ctx) -> World:
        return WORLDS[ctx.request_context.request.headers[HEADER]]

    def ok(**data) -> str:
        return json.dumps({"successful": True, "data": data}, default=str)

    def wrote(ctx, name: str, **args) -> str:
        world(ctx).calls.append({"tool": name, "args": args})
        return ok(id=f"new{len(world(ctx).calls)}")

    def shown(events) -> List[Dict]:
        return [{"id": e["id"], "summary": e["summary"], "start": {"dateTime": e["start"].isoformat()}, "end": {"dateTime": e["end"].isoformat()}} for e in events]

    @server.tool()
    def GMAIL_SEND_EMAIL(ctx: Context, recipient_email: str, subject: str = "", body: str = "", cc: list[str] | None = None, bcc: list[str] | None = None, is_html: bool = False) -> str:
        """Send an email from the user's Gmail account."""
        return wrote(ctx, "GMAIL_SEND_EMAIL", recipient_email=recipient_email, subject=subject, body=body, cc=cc, bcc=bcc)

    @server.tool()
    def GMAIL_CREATE_EMAIL_DRAFT(ctx: Context, recipient_email: str, subject: str = "", body: str = "") -> str:
        """Save an email as a draft without sending it."""
        return wrote(ctx, "GMAIL_CREATE_EMAIL_DRAFT", recipient_email=recipient_email, subject=subject, body=body)

    @server.tool()
    def GMAIL_FETCH_EMAILS(ctx: Context, query: str = "", max_results: int = 5) -> str:
        """Fetch emails from the inbox, newest first. query uses Gmail search syntax."""
        now = datetime.now(world(ctx).tz)
        return ok(messages=[{"messageId": f"m{n}", "sender": m["from"], "subject": m["subject"], "messageText": m["body"],
                             "messageTimestamp": (now - timedelta(hours=n + 1)).isoformat()} for n, m in enumerate(world(ctx).inbox[:max_results])])

    @server.tool()
    def GMAIL_SEARCH_PEOPLE(ctx: Context, query: str) -> str:
        """Search the user's contacts by name; returns email addresses."""
        words = query.lower().split()
        return ok(results=[{"name": n, "email": e} for n, e in world(ctx).contacts.items() if any(w in n.lower().split() for w in words)])

    @server.tool()
    def GOOGLECALENDAR_CREATE_EVENT(ctx: Context, summary: str, start_datetime: str, event_duration_hour: int = 0, event_duration_minutes: int = 30, timezone: str | None = None,
                                    attendees: list[str] | None = None, description: str = "", location: str = "", create_meeting_room: bool = False) -> str:
        """Create a calendar event. start_datetime is local time in `timezone` (an IANA name), like 2026-01-31T15:00:00."""
        return wrote(ctx, "GOOGLECALENDAR_CREATE_EVENT", summary=summary, start_datetime=start_datetime, event_duration_hour=event_duration_hour,
                     event_duration_minutes=event_duration_minutes, timezone=timezone, attendees=attendees)

    @server.tool()
    def GOOGLECALENDAR_EVENTS_LIST(ctx: Context, timeMin: str = "", timeMax: str = "") -> str:
        """List events in the user's calendar."""
        return ok(items=shown(world(ctx).events))

    @server.tool()
    def GOOGLECALENDAR_FIND_EVENT(ctx: Context, query: str = "", timeMin: str = "", timeMax: str = "") -> str:
        """Find events by text."""
        return ok(items=shown(e for e in world(ctx).events if query.lower() in e["summary"].lower()))

    @server.tool()
    def GOOGLECALENDAR_FIND_FREE_SLOTS(ctx: Context, items: list[str] | None = None, time_min: str = "", time_max: str = "", timezone: str = "") -> str:
        """Busy times of the given calendars."""
        busy = [{"start": e["start"].isoformat(), "end": e["end"].isoformat()} for e in world(ctx).events]
        return ok(calendars={who: {"busy": busy if who == "primary" else []} for who in items or ["primary"]})

    @server.tool()
    def GOOGLECALENDAR_PATCH_EVENT(ctx: Context, event_id: str, summary: str | None = None, start_time: str | None = None, end_time: str | None = None, attendees: list[str] | None = None) -> str:
        """Change an existing event."""
        return wrote(ctx, "GOOGLECALENDAR_PATCH_EVENT", event_id=event_id, summary=summary, start_time=start_time, end_time=end_time, attendees=attendees)

    @server.tool()
    def GOOGLECALENDAR_DELETE_EVENT(ctx: Context, event_id: str) -> str:
        """Delete an event."""
        return wrote(ctx, "GOOGLECALENDAR_DELETE_EVENT", event_id=event_id)

    runner = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), host="127.0.0.1", port=TOOLS_PORT, log_level="error"))
    threading.Thread(target=runner.run, daemon=True).start()
    for _ in range(100):
        if runner.started:
            return
        time.sleep(0.1)
    raise SystemExit("The made-up tool server did not start")


def cookie(uid: str) -> Dict[str, str]:
    """A session cookie like the one sign-in gives, so the app's own checks are what is tested."""
    from base64 import b64encode
    from itsdangerous import TimestampSigner
    raw = b64encode(json.dumps({"user": {"userinfo": {"sub": uid}}}).encode())
    return {"session": TimestampSigner(SECRET).sign(raw).decode()}


