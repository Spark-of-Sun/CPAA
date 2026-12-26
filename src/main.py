"""
Personal WhatsApp Agent - FastAPI Backend
A multi-platform personal assistant accessible via WhatsApp
"""
import asyncio
import os
import warnings
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware
from dotenv import load_dotenv

load_dotenv()
warnings.filterwarnings("ignore", message="Inheritance class AiohttpClientSession")  # inside Google's own library

from src import logging_setup
logging_setup.setup()

from src.routers import webhook, users, tools, connections, auth, whatsapp, linking, triggers, tasks, knowledge, chats
from src.config import settings
from src.services.rate_limit import RateLimitMiddleware
from src.services.redis_client import redis_client
from src.services.agent_manager import agent_manager
from src.services.trigger_service import trigger_service
from src.services.composio_service import composio_service
from src.services.task_service import task_scheduler
from src.services import web_chats


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events"""
    # Startup
    if settings.is_production:
        if settings.secret_key == "change-me-in-production":
            raise RuntimeError("Set SECRET_KEY before running with MODE=production")
        if not settings.whatsapp_app_secret:
            print("WARNING: WHATSAPP_APP_SECRET is not set: incoming WhatsApp messages will be rejected")
    # Agent turns run in worker threads (they mostly wait on Bedrock/Composio)
    from concurrent.futures import ThreadPoolExecutor
    asyncio.get_running_loop().set_default_executor(
        ThreadPoolExecutor(max_workers=int(os.getenv("AGENT_MAX_CONCURRENCY", "50")), thread_name_prefix="agent"))
    await redis_client.connect()
    
    # Start Composio triggers (listener in MODE=local, scheduler always)
    await trigger_service.start()

    # Task reminders
    task_scheduler.start()

    warm_up = asyncio.create_task(composio_service.catalog_page())  # so the first visitor doesn't wait for it
    warm_up.add_done_callback(lambda t: t.cancelled() or t.exception())  # tried again when someone asks

    print("Personal Agent API started")
    yield
    # Shutdown
    warm_up.cancel()
    await web_chats.finish()  # WhatsApp replies are already done here: the server waits for them itself
    task_scheduler.stop()
    await trigger_service.stop()
    await agent_manager.close()
    await webhook.close_http_client()
    await redis_client.disconnect()
    print("Personal Agent API shutdown")


app = FastAPI(
    title="Personal WhatsApp Agent",
    description="Multi-platform personal assistant accessible via WhatsApp",
    version="1.0.0",
    lifespan=lifespan
)

# Added before SessionMiddleware, so it runs after it and can see who is logged in
app.add_middleware(RateLimitMiddleware)

# Session middleware for Auth0
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    max_age=86400,  # 24 hours
    same_site="lax",
    https_only=os.getenv("FRONTEND_URL", "").startswith("https"),
)

# CORS
cors_origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "https://cpaa.ganpatikrsah.site",
    "https://ganpatikrsah.site",
]
frontend_url = os.getenv("FRONTEND_URL")
if frontend_url and frontend_url not in cors_origins:
    cors_origins.append(frontend_url)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(logging_setup.RequestLogMiddleware)
if settings.strip_path_prefix:
    app.add_middleware(logging_setup.StripPrefixMiddleware, prefix=settings.strip_path_prefix)

# Routers
app.include_router(auth.router, prefix="/auth", tags=["Authentication"])
app.include_router(webhook.router, prefix="/webhook", tags=["WhatsApp Webhook"])
app.include_router(users.router, prefix="/users", tags=["User Management"])
app.include_router(tools.router, prefix="/tools", tags=["Tool Management"])
app.include_router(connections.router, prefix="/connections", tags=["Connections"])
app.include_router(whatsapp.router, prefix="/whatsapp", tags=["WhatsApp Users"])
app.include_router(linking.router, prefix="/linking", tags=["WhatsApp Linking"])
app.include_router(tasks.router, prefix="/tasks", tags=["Tasks"])
app.include_router(chats.router, prefix="/chats", tags=["Web Chat"])
app.include_router(knowledge.router, prefix="/knowledge", tags=["Knowledge Base"])
app.include_router(triggers.router, prefix="/triggers", tags=["Triggers"])
app.include_router(triggers.webhook_router, prefix="/webhook", tags=["Composio Webhook"])


@app.get("/", name="home")
async def home():
    """API endpoint links"""
    return {
        "service": "Personal WhatsApp Agent API",
        "version": "1.0.0",
        "endpoints": {
            "authentication": {
                "login": "/auth/login",
                "callback": "/auth/callback",
                "logout": "/auth/logout",
                "current_user": "/auth/me"
            },
            "users": {
                "my_profile": "/users/me",
                "my_connections": "/users/me/connections",
                "my_sessions": "/users/me/sessions"
            },
            "tools": {
                "available_toolkits": "/tools/available",
                "connected_tools": "/tools/connected",
                "connect_toolkit": "/tools/connect/{toolkit}",
                "callback": "/tools/callback"
            },
            "connections": {
                "list": "/connections",
                "get": "/connections/{connection_id}",
                "delete": "/connections/{connection_id}",
                "refresh": "/connections/{connection_id}/refresh"
            },
            "whatsapp": {
                "status": "/whatsapp/status",
                "clear_session": "/whatsapp/session"
            },
            "tasks": "/tasks",
            "knowledge": "/knowledge",
            "triggers": "/triggers/settings",
            "linking": {
                "generate_code": "/linking/generate-code",
                "send_otp": "/linking/send-otp",
                "verify_otp": "/linking/verify-otp",
                "status": "/linking/status",
                "unlink": "/linking/unlink"
            },
            "webhook": {
                "whatsapp": "/webhook",
                "composio": "/webhook/composio"
            },
            "health": "/health",
            "docs": "/docs",
            "redoc": "/redoc"
        }
    }



@app.get("/metrics", include_in_schema=False)
async def metrics_page():
    """Prometheus metrics. nginx blocks this path from outside."""
    from fastapi import Response
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "personal-agent"}


@app.get("/health/details")
async def health_details():
    """Live check of the parts this server depends on (used by the status page)."""
    from sqlalchemy import text
    from src.database import async_session

    async def check(coro):
        try:
            await asyncio.wait_for(coro, timeout=5)
            return "up"
        except Exception:
            return "down"

    async def db():
        async with async_session() as s:
            await s.execute(text("SELECT 1"))

    async def cache():
        await redis_client._ensure_connected()
        await redis_client.client.ping()

    database, redis = await asyncio.gather(check(db()), check(cache()))
    return {"status": "ok" if database == redis == "up" else "degraded",
            "components": {"api": "up", "database": database, "redis": redis}}
