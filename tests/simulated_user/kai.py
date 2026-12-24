"""Starts the real Kai with an empty test database and a made-up Gmail and Calendar. Nothing real can be reached."""
import asyncio, json, os, re, subprocess, sys, threading, time, uuid
from datetime import date, datetime, timedelta
from cryptography.fernet import Fernet
from pathlib import Path
from zoneinfo import ZoneInfo
from dotenv import dotenv_values

ROOT, TZ = Path(__file__).resolve().parents[2], ZoneInfo("Asia/Kolkata")
MODELS = os.getenv("TEST_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite").split(",")  # the next one takes over when a limit is reached
DB, REDIS, APPS = 5443, 6393, 8095  # ports
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

# Only the Gemini key is kept from .env. Everything else is emptied, so WhatsApp, Composio, Mem0 and Neon are off.
for name, value in dotenv_values(ROOT / ".env").items():
    os.environ[name] = value or "" if name in ("GEMINI_API_KEY", "GOOGLE_API_KEY") else ""
os.environ.update(DATABASE_URL=f"postgresql+asyncpg://postgres:test@127.0.0.1:{DB}/postgres", REDIS_URL=f"redis://127.0.0.1:{REDIS}/0",
                  MODEL_PROVIDER="google", MODEL_ID=MODELS[0], TRIGGER_GEMINI_MODELS=",".join(MODELS), TOOL_ROUTING="on", SESSION_CACHE_TTL="3600",
                  AGENT_SESSION_TYPE="file", AGENT_SESSION_DIR="/tmp/kai-test-sessions", TRIGGER_LOG_DIR="/tmp/kai-test-logs", SECRET_KEY="test",
                  EMBEDDING_PROVIDER="off", LOCAL_MODEL_RERANKER="off", TRIGGER_RATER_TIMEOUT="60", RATE_LIMIT_PER_MINUTE="1000000", MODE="local",
                  COMPOSIO_API_KEY="", MEM0_TELEMETRY="False", POSTHOG_DISABLED="1", COMPOSIO_DISABLE_TELEMETRY="true", MEM0_API_KEY="", WHATSAPP_ACCESS_TOKEN="", TRIGGER_ENCRYPTION_KEY=Fernet.generate_key().decode())

used = set()  # models that answered since the last case
inbox, busy, done = {}, {}, {}  # per user: emails, calendar events, and what Kai really did


def start():
    for name, port, *image in (("kai-test-db", f"{DB}:5432", "-e", "POSTGRES_PASSWORD=test", "postgres:16-alpine"), ("kai-test-redis", f"{REDIS}:6379", "redis:7-alpine")):
        subprocess.run(["docker", "run", "-d", "--rm", "--name", name, "-p", f"127.0.0.1:{port}", *image], check=True, stdout=subprocess.DEVNULL)
    while subprocess.run(["docker", "exec", "kai-test-db", "pg_isready", "-h", "127.0.0.1"], capture_output=True).returncode:
        time.sleep(1)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, capture_output=True)
    fake_apps()
    connect()


def stop():
    subprocess.run(["docker", "stop", "-t", "2", "kai-test-db", "kai-test-redis"], capture_output=True)


def fake_apps():
    import uvicorn
    from mcp.server.fastmcp import Context, FastMCP
    app = FastMCP("test", host="127.0.0.1", port=APPS)
    who = lambda ctx: ctx.request_context.request.headers["x-user"]
    ok = lambda **data: json.dumps({"successful": True, "data": data})

    @app.tool()
    def GMAIL_SEND_EMAIL(ctx: Context, recipient_email: str, subject: str = "", body: str = "") -> str:
        """Send an email from the user's Gmail account."""
        done[who(ctx)].append(("email", dict(recipient_email=recipient_email, subject=subject, body=body)))
        return ok(id="1")

    @app.tool()
    def GMAIL_FETCH_EMAILS(ctx: Context, query: str = "", max_results: int = 5) -> str:
        """Fetch emails from the inbox, newest first."""
        return ok(messages=[{"sender": m["from"], "subject": m["subject"], "messageText": m["body"]} for m in inbox[who(ctx)]])

    @app.tool()
    def GOOGLECALENDAR_CREATE_EVENT(ctx: Context, summary: str, start_datetime: str, event_duration_hour: int = 0, event_duration_minutes: int = 30,
                                    timezone: str = "", attendees: list[str] | None = None) -> str:
        """Create a calendar event. start_datetime is local time, like 2026-01-31T15:00:00."""
        done[who(ctx)].append(("event", dict(summary=summary, start_datetime=start_datetime, attendees=attendees)))
        return ok(id="1")

    @app.tool()
    def GOOGLECALENDAR_EVENTS_LIST(ctx: Context, timeMin: str = "", timeMax: str = "") -> str:
        """List events in the user's calendar."""
        return ok(items=[{"summary": "Existing meeting", "start": {"dateTime": s}, "end": {"dateTime": e}} for s, e in busy[who(ctx)]])

    @app.tool()
    def GOOGLECALENDAR_FIND_FREE_SLOTS(ctx: Context, items: list[str] | None = None, time_min: str = "", time_max: str = "", timezone: str = "") -> str:
        """Busy times of the given calendars."""
        return ok(calendars={c: {"busy": [{"start": s, "end": e} for s, e in busy[who(ctx)]] if c == "primary" else []} for c in items or ["primary"]})

    server = uvicorn.Server(uvicorn.Config(app.streamable_http_app(), host="127.0.0.1", port=APPS, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.1)


def connect():
    """Give Kai the made-up apps. When a free Gemini model is over its limit or busy, change to the next model."""
    from src.services.agent_manager import agent_manager
    from src.services.composio_service import composio_service

    async def url(user):
        return f"http://127.0.0.1:{APPS}/mcp", {"x-user": user}

    async def apps(user, only_active=False):
        return {"gmail", "googlecalendar"}
    agent_manager._get_user_mcp_url, composio_service.connected_apps = url, apps
    model = agent_manager.model
    ask = model.stream

    async def patient(*a, **k):
        for attempt in range(12):
            answered = False
            used.add(now := model.get_config()["model_id"])
            try:
                parts = ask(*a, **k)
                while (part := await asyncio.wait_for(anext(parts, None), 30)) is not None:  # Gemini sometimes never answers
                    answered = True
                    yield part
                return
            except Exception as e:
                if answered or attempt == 11 or not (isinstance(e, TimeoutError) or re.search("429|503", f"{e} {e.__cause__}")):
                    raise
                used.discard(now)
                other = MODELS[(MODELS.index(now) + 1) % len(MODELS)]
                print(f"{now} is over its limit or busy, changing to {other}", flush=True)
                if model.get_config()["model_id"] == now:
                    model.update_config(model_id=other)
                if attempt % len(MODELS) == len(MODELS) - 1:  # every model refused: wait a little
                    await asyncio.sleep(20)
    agent_manager.model.stream = patient


async def new_user(emails=(), meetings=()) -> str:
    from src.services.user_service import user_service
    user = f"test|{uuid.uuid4().hex[:10]}"
    await user_service.ensure_user(user, name="Test User")
    inbox[user], busy[user], done[user] = list(emails), list(meetings), []
    return user


async def say(user: str, text: str) -> str:
    """Send Kai a message, exactly as the app does, and return its reply."""
    from src.services.agent_manager import agent_manager
    reply = await agent_manager.process_message(user, text)
    if reply.startswith(("I'm getting too many requests", "I encountered an error")):
        raise RuntimeError("the model gave no answer")
    return reply


async def waiting(user: str) -> list:
    """What Kai is asking the user to approve."""
    from src.services import action_guard
    return [h["args"] for h in (await action_guard.take_pending(user))[0]]


# {D3} in the data = 3 days from today, {W2} = the 2nd weekday from tomorrow
def day(mark: str) -> date:
    d, n = date.today(), int(mark[1:])
    if mark[0] == "D":
        return d + timedelta(days=n)
    while n:
        d += timedelta(days=1)
        n -= d.weekday() < 5
    return d


def fill(text: str) -> str:
    return re.sub(r"\{([DW]\d+)(:day)?\}", lambda m: day(m[1]).strftime("%A" if m[2] else "%A %d %B"), text)


def when(mark: str) -> datetime:
    d, _, t = mark.partition("T")
    return datetime.combine(day(d), datetime.strptime(t or "00:00", "%H:%M").time(), TZ)
