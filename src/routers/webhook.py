"""WhatsApp Webhook handler"""
import hashlib
import hmac
import json
import os
import httpx
import time
import traceback
from fastapi import APIRouter, Request, HTTPException, BackgroundTasks
from fastapi.responses import PlainTextResponse
from src.config import settings
from src.services.agent_manager import agent_manager
from src.services import metrics, prefilter
from src.services.rate_limit import hit
from src.services.triggers import store as trigger_store
from src.services.redis_client import redis_client
from src.models.user import WhatsAppMessage

router = APIRouter()

VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN")
ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN")
PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID")

# Shared HTTP client: created once, reused for every message.
# Long connect timeout + retries because the network to Meta can be slow.
_timeout = httpx.Timeout(30.0, connect=20.0)
_transport = httpx.AsyncHTTPTransport(retries=3)
_http_client = httpx.AsyncClient(transport=_transport, timeout=_timeout)
_http_client_local = httpx.AsyncClient(timeout=2.0)  # emulator only


async def close_http_client():
    """Call this on app shutdown (e.g. in FastAPI lifespan)."""
    await _http_client.aclose()
    await _http_client_local.aclose()


@router.get("")
async def verify_webhook(request: Request):
    """Meta webhook verification endpoint"""
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")

    if mode == "subscribe" and VERIFY_TOKEN and hmac.compare_digest((token or "").encode(), VERIFY_TOKEN.encode()):
        return PlainTextResponse(content=challenge or "")

    raise HTTPException(status_code=403, detail="Verification failed")


def verify_signature(body: bytes, header: str | None):
    """Meta signs every webhook with the App Secret (X-Hub-Signature-256: sha256=<hex>).
    Without this check anyone could send messages in a linked user's name."""
    secret = settings.whatsapp_app_secret.strip()
    if not secret:
        if settings.is_production:
            print("ERROR: WHATSAPP_APP_SECRET missing in production; rejecting message")
            raise HTTPException(status_code=503, detail="Webhook not configured")
        return  # MODE=local: the emulator doesn't sign
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), (header or "").encode()):
        raise HTTPException(status_code=401, detail="Invalid signature")


@router.post("")
async def receive_webhook(request: Request, background_tasks: BackgroundTasks):
    """Receive WhatsApp messages and process with agent"""
    body = await request.body()
    verify_signature(body, request.headers.get("x-hub-signature-256"))
    try:
        data = json.loads(body)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    messages = extract_messages(data)
    if not messages:
        return {"status": "no_message"}

    allowed = [m for m in messages if m.from_number and await prefilter.allow(m.from_number, m.text)]
    if not allowed:
        metrics.DROPPED.inc()
        print(f"Dropped message from unverified number …{messages[0].from_number[-4:]}")
        return {"status": "ignored"}  # still 200, or Meta would keep re-sending it

    fresh = [m for m in allowed if await _first_delivery(m)]
    for message in fresh:
        background_tasks.add_task(process_message, message)
    return {"status": "received" if fresh else "duplicate"}


async def _first_delivery(message: WhatsAppMessage) -> bool:
    """Meta re-delivers when we're slow to answer; handle each message id once"""
    if not message.message_id:
        return True
    try:
        await redis_client._ensure_connected()
        if await redis_client.client.set(f"wa:msg:{message.message_id}", "1", nx=True, ex=24 * 3600):
            return True
        print(f"Duplicate WhatsApp delivery ignored ({message.message_id[-10:]})")
        return False
    except Exception as e:
        print(f"WARNING: Duplicate check skipped: {e}")
        return True


def extract_messages(data: dict) -> list[WhatsAppMessage]:
    """All messages in a WhatsApp webhook payload. Failed deliveries are logged: Meta accepts a
    message first and only reports here that it couldn't be delivered."""
    out = []
    try:
        for entry in data.get("entry") or []:
            for change in entry.get("changes") or []:
                for st in (change.get("value") or {}).get("statuses") or []:
                    if st.get("status") == "failed":
                        why = (st.get("errors") or [{}])[0]
                        print(f"ERROR: WhatsApp did not deliver to …{str(st.get('recipient_id'))[-4:]}: {why.get('code')} {why.get('title')}")
                for msg in (change.get("value") or {}).get("messages") or []:
                    out.append(WhatsAppMessage(
                        from_number=msg.get("from"),
                        message_id=msg.get("id") or "",
                        timestamp=msg.get("timestamp") or "",
                        text=(msg.get("text") or {}).get("body") if msg.get("type") == "text" else None,
                        message_type=msg.get("type", "text"),
                    ))
    except (AttributeError, TypeError, ValueError) as e:
        print(f"WARNING: Unreadable webhook payload: {type(e).__name__}")
    return out


async def deliver_held(phone: str, user_id: str | None = None):
    """Any message from a linked number reopens WhatsApp's 24-hour window: note it, and send what was held."""
    try:
        from src.services.trigger_service import trigger_service
        from src.services.whatsapp_linking import whatsapp_linking
        user_id = user_id or await whatsapp_linking.get_auth0_user_for_phone(phone)
        if not user_id:
            return
        held = await trigger_service.note_inbound(user_id)
        for n, text in enumerate(held):
            if not await send_whatsapp_message(phone, text):
                for unsent in held[n:]:  # keep them for the next message
                    await trigger_store.hold(user_id, unsent)
                break
    except Exception as e:
        print(f"WARNING: Held messages not delivered: {type(e).__name__}")


async def process_message(message: WhatsAppMessage):
    """Process incoming message with the agent"""
    print(f"Message from …{message.from_number[-4:]} ({len(message.text or '')} chars)")

    if not await hit(f"wa:{message.from_number}", settings.whatsapp_rate_limit_per_minute):
        if await hit(f"wa-notice:{message.from_number}", 1):  # say so once a minute
            await send_whatsapp_message(message.from_number, "⏳ That's a lot of messages at once. Please wait a minute and try again.")
        return

    if not message.text:
        print("WARNING: Non-text message, skipping")
        await deliver_held(message.from_number)  # a voice note or photo also keeps alerts on
        await send_whatsapp_message(
            message.from_number,
            "I can only process text messages for now.",
        )
        return

    try:
        # Import here to avoid circular imports
        from src.routers.linking import handle_linking_message
        from src.services.whatsapp_linking import whatsapp_linking

        # Check if this is a linking-related message
        linking_response = await handle_linking_message(
            message.from_number,
            message.text,
        )

        if linking_response is not None:
            if linking_response:
                await send_whatsapp_message(message.from_number, linking_response)
            await deliver_held(message.from_number)  # just linked by code: their chat is open now
            return

        # Check if user is linked - get their Auth0 user ID for tools
        auth0_user_id = await whatsapp_linking.get_auth0_user_for_phone(message.from_number)

        # The prefilter already dropped other messages; this covers a wrong code, or a
        # number that was unlinked in the meantime
        if not auth0_user_id:
            return
        user_id = auth0_user_id

        await deliver_held(message.from_number, user_id)

        # Handle help command
        if message.text.strip().lower() == "help":
            help_text = get_help_message()
            print("Sending help message")
            await send_whatsapp_message(message.from_number, help_text)
            return

        if message.text.strip().lower() in ("/reset", "/clear"):
            await agent_manager.clear_session(user_id)
            await send_whatsapp_message(message.from_number, "🧹 Fresh start. I still remember your saved facts and tasks.")
            return

        # Process with agent
        print("Processing with agent...")
        response = await agent_manager.process_message(
            user_id=user_id,
            message=message.text,
            received_at=message.received_at,
        )
        print(f"Agent replied ({len(response)} chars)")

    except Exception as e:
        # Only agent/logic errors land here (send errors are handled inside
        # send_whatsapp_message), so this fallback message is accurate.
        print(f"ERROR: Could not process message: {e}")
        print(traceback.format_exc())
        await send_whatsapp_message(
            message.from_number,
            "Sorry, I encountered an error. Please try again.",
        )
        return

    # Send response back via WhatsApp (outside the try so send failures
    # aren't reported as agent errors)
    await send_whatsapp_message(message.from_number, response)
    print(f"COMPLETE  WhatsApp message answered in {time.time() - message.received_at:.1f}s, from message received to reply sent")


def get_help_message() -> str:
    return (
        "🤖 *Personal Assistant Help*\n\n"
        "✅ Your account is linked!\n\n"
        "*Commands:*\n"
        "• Just ask me anything\n"
        "• I can use your connected tools and keep your tasks\n"
        "• '/reset' - Start a new conversation\n"
        "• 'unlink' - Disconnect this number\n"
        "• 'help' - Show this message\n\n"
        "*Connected Tools:*\n"
        "Manage your tools at the dashboard."
    )


WHATSAPP_MAX_CHARS = 4000  # WhatsApp rejects text bodies over 4096


def split_text(text: str, limit: int = WHATSAPP_MAX_CHARS) -> list[str]:
    """Split a long message at paragraph, line or word breaks"""
    parts = []
    while len(text) > limit:
        cut = max(text.rfind("\n\n", 0, limit), text.rfind("\n", limit // 2, limit), text.rfind(" ", limit // 2, limit))
        cut = cut if cut > 0 else limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [p for p in parts + [text] if p]


async def send_whatsapp_message(to: str, text: str) -> bool:
    """Send a message via WhatsApp Cloud API. Returns True if all of it was accepted."""
    if not text or not text.strip():
        text = "I'm sorry, I couldn't generate a response. Please try again."
    for part in split_text(text):
        if not await _send_part(to, part):
            return False
    return True


async def _send_part(to: str, text: str) -> bool:
    path = f"/v18.0/{PHONE_NUMBER_ID}/messages"
    payload = {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}}

    # Local development: if whatsapp_emulator.py is running, deliver there and skip Meta
    emulator = "" if settings.is_production else os.getenv("WHATSAPP_EMULATOR_URL", "http://127.0.0.1:9000")
    if emulator:
        try:
            r = await _http_client_local.post(emulator + path, json=payload)
            if r.status_code == 200:
                print(f"Delivered to emulator (…{to[-4:]})")
                return True
        except httpx.HTTPError:
            pass  # not running: use Meta

    try:
        response = await _http_client.post(
            "https://graph.facebook.com" + path, json=payload, headers={"Authorization": f"Bearer {ACCESS_TOKEN}"})
        response.raise_for_status()
        print(f"Message sent to …{to[-4:]}")
        return True
    except httpx.HTTPStatusError as e:
        print(f"ERROR: WhatsApp API error {e.response.status_code}: {e.response.text}")
    except httpx.RequestError as e:
        print(f"ERROR: WhatsApp network error: {type(e).__name__}: {e}")
    return False
