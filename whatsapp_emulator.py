"""
WhatsApp Emulator for CPAA Backend

Simulates the WhatsApp Cloud API locally so you can chat with the CPAA backend
without going through Meta's WhatsApp API or ngrok/public webhooks:
  1. Sends Meta-formatted webhook payloads to POST {backend_url}/webhook.
  2. Runs a local mock Meta Graph API server (default http://127.0.0.1:9000)
     listening on POST /{api_version}/{phone_number_id}/messages, which the
     backend's existing emulator hook in src/routers/webhook.py targets
     automatically whenever this server is running.

Usage:
  Interactive chat:   python whatsapp_emulator.py
  Custom phone:       python whatsapp_emulator.py --phone 919876543210
  Single message:     python whatsapp_emulator.py -m "hello"
  Listen-only server: python whatsapp_emulator.py --listen
  Verify webhook:     python whatsapp_emulator.py --verify
"""
import argparse
import os
import queue
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Request

load_dotenv()

# Ensure Windows terminals can display UTF-8/emoji replies from the agent.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_BACKEND_URL = os.getenv("CPAA_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
DEFAULT_EMULATOR_URL = os.getenv("WHATSAPP_EMULATOR_URL", "http://127.0.0.1:9000").rstrip("/")
DEFAULT_PHONE_NUMBER = os.getenv("EMULATOR_PHONE_NUMBER", "919999999999")
DEFAULT_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID") or "100000000000001"
DEFAULT_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")


@dataclass
class OutgoingMessage:
    """Message delivered by the CPAA backend to the mock Graph API."""

    to: str
    text: str
    phone_number_id: str
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))
    raw: dict = field(default_factory=dict)


class EmulatorState:
    """Thread-safe shared state between the mock Graph API server and CLI."""

    def __init__(self) -> None:
        self.inbox: "queue.Queue[OutgoingMessage]" = queue.Queue()
        self.history: List[Dict[str, str]] = []
        self.lock = threading.Lock()
        self.waiting_for_reply = threading.Event()

    def record(self, role: str, phone: str, text: str) -> None:
        with self.lock:
            self.history.append(
                {
                    "time": datetime.now().strftime("%H:%M:%S"),
                    "role": role,
                    "phone": phone,
                    "text": text,
                }
            )


def create_mock_meta_app(state: EmulatorState, print_unsolicited: bool = True) -> FastAPI:
    """Create a FastAPI app mimicking Meta's Graph API messages endpoint."""
    mock_app = FastAPI(title="WhatsApp Cloud API Emulator")

    @mock_app.get("/health")
    async def health() -> dict:
        return {"status": "healthy", "service": "whatsapp-emulator"}

    @mock_app.post("/{api_version}/{phone_number_id}/messages")
    async def receive_outgoing_message(
        api_version: str,
        phone_number_id: str,
        request: Request,
    ) -> dict:
        payload = await request.json()
        to = str(payload.get("to", ""))
        msg_type = payload.get("type", "text")
        if msg_type == "text":
            text = payload.get("text", {}).get("body", "")
        else:
            text = f"[{msg_type}] {payload}"

        msg = OutgoingMessage(
            to=to,
            text=text,
            phone_number_id=phone_number_id,
            raw=payload,
        )
        state.record("assistant", to, text)

        if state.waiting_for_reply.is_set() or not print_unsolicited:
            state.inbox.put(msg)
        else:
            # Delivered asynchronously (e.g. OTP from /linking/send-otp or late reply).
            print(f"\n📩 [{msg.timestamp}] Assistant -> {msg.to}:\n{msg.text}\n")
            print(f"You ({msg.to})> ", end="", flush=True)

        return {
            "messaging_product": "whatsapp",
            "contacts": [{"input": to, "wa_id": to}],
            "messages": [{"id": f"wamid.emu.{uuid.uuid4().hex[:16]}"}],
        }

    return mock_app


class MockServerThread:
    """Runs the mock Meta Graph API server in a background daemon thread."""

    def __init__(self, app: FastAPI, host: str, port: int) -> None:
        self.host = host
        self.port = port
        self._config = uvicorn.Config(
            app,
            host=host,
            port=port,
            log_level="warning",
            access_log=False,
        )
        self._server = uvicorn.Server(self._config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def start(self) -> None:
        self._thread.start()
        deadline = time.monotonic() + 5.0
        while not self._server.started and time.monotonic() < deadline:
            if not self._thread.is_alive():
                raise RuntimeError(
                    f"Mock WhatsApp server failed to start on http://{self.host}:{self.port}"
                )
            time.sleep(0.05)

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=2.0)


def build_webhook_payload(
    from_number: str,
    text: str,
    display_name: str = "Emulator User",
    phone_number_id: str = DEFAULT_PHONE_NUMBER_ID,
) -> dict:
    """Build a Meta WhatsApp Cloud API webhook payload matching extract_message()."""
    now_ts = str(int(time.time()))
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": phone_number_id,
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": from_number,
                                "phone_number_id": phone_number_id,
                            },
                            "contacts": [
                                {
                                    "profile": {"name": display_name},
                                    "wa_id": from_number,
                                }
                            ],
                            "messages": [
                                {
                                    "from": from_number,
                                    "id": f"wamid.emu.{uuid.uuid4().hex[:16]}",
                                    "timestamp": now_ts,
                                    "text": {"body": text},
                                    "type": "text",
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def check_backend_health(backend_url: str) -> bool:
    """Return True if the CPAA backend responds on /health."""
    try:
        r = httpx.get(f"{backend_url}/health", timeout=3.0)
        return r.status_code == 200
    except httpx.HTTPError:
        return False


def verify_backend_webhook(backend_url: str, verify_token: str) -> bool:
    """Test GET /webhook verification handshake against the CPAA backend."""
    challenge = "emu_challenge_12345"
    try:
        r = httpx.get(
            f"{backend_url}/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": verify_token,
                "hub.challenge": challenge,
            },
            timeout=5.0,
        )
        ok = r.status_code == 200 and r.text == challenge
        if ok:
            print(f"✅ Webhook verification succeeded ({backend_url}/webhook)")
        else:
            print(
                f"❌ Webhook verification failed: HTTP {r.status_code} - {r.text}"
            )
        return ok
    except httpx.HTTPError as exc:
        print(f"❌ Could not reach backend at {backend_url}/webhook: {exc}")
        return False


def send_and_wait(
    backend_url: str,
    state: EmulatorState,
    phone_number: str,
    text: str,
    display_name: str,
    timeout: float,
) -> Optional[OutgoingMessage]:
    """Send a message to POST /webhook and wait for the backend's reply."""
    # Drain any stale queued items before sending a new message.
    while not state.inbox.empty():
        stale = state.inbox.get_nowait()
        print(f"\n📩 [{stale.timestamp}] Assistant -> {stale.to}:\n{stale.text}\n")

    payload = build_webhook_payload(
        from_number=phone_number,
        text=text,
        display_name=display_name,
    )
    state.record("user", phone_number, text)
    state.waiting_for_reply.set()
    try:
        resp = httpx.post(f"{backend_url}/webhook", json=payload, timeout=10.0)
        resp.raise_for_status()
        body = resp.json()
        if body.get("status") != "received":
            print(f"⚠️ Unexpected webhook response: {body}")
            return None

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            remaining = max(0.1, deadline - time.monotonic())
            try:
                msg = state.inbox.get(timeout=min(remaining, 0.5))
                if msg.to == phone_number:
                    return msg
                # Reply was for another number (e.g. concurrent OTP); print and keep waiting.
                print(f"\n📩 [{msg.timestamp}] Assistant -> {msg.to}:\n{msg.text}\n")
            except queue.Empty:
                continue
        return None
    finally:
        state.waiting_for_reply.clear()


def print_emulator_help() -> None:
    print(
        "\nEmulator commands:\n"
        "  /help              Show this emulator command list\n"
        "  /phone <number>    Switch sender WhatsApp phone number\n"
        "  /status            Check backend health and user linking/tools status\n"
        "  /history           Show message history from this session\n"
        "  /quit or /exit     Exit the emulator\n"
        "  (Type 'help' without slash to send the 'help' command to the CPAA bot)\n"
    )


def print_user_status(backend_url: str, phone_number: str) -> None:
    healthy = check_backend_health(backend_url)
    print(f"Backend ({backend_url}): {'✅ online' if healthy else '❌ unreachable'}")
    if not healthy:
        return
    try:
        r = httpx.get(f"{backend_url}/whatsapp/{phone_number}/status", timeout=5.0)
        if r.status_code == 200:
            print(f"WhatsApp user {phone_number}: {r.json()}")
        else:
            print(f"Status HTTP {r.status_code}: {r.text}")
    except httpx.HTTPError as exc:
        print(f"Failed to query status: {exc}")


def run_interactive(
    backend_url: str,
    state: EmulatorState,
    phone_number: str,
    display_name: str,
    timeout: float,
) -> None:
    print("Type a message and press Enter to send it to the CPAA backend.")
    print("Type /help for emulator commands or /quit to exit.\n")

    current_phone = phone_number
    while True:
        try:
            user_input = input(f"You ({current_phone})> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting emulator.")
            break

        if not user_input:
            continue

        if user_input in ("/quit", "/exit"):
            print("Exiting emulator.")
            break
        if user_input == "/help":
            print_emulator_help()
            continue
        if user_input == "/status":
            print_user_status(backend_url, current_phone)
            continue
        if user_input == "/history":
            with state.lock:
                if not state.history:
                    print("(No messages yet)")
                for item in state.history:
                    print(f"[{item['time']}] {item['role']} ({item['phone']}): {item['text']}")
            print()
            continue
        if user_input.startswith("/phone"):
            parts = user_input.split(maxsplit=1)
            if len(parts) == 2 and parts[1].strip():
                current_phone = parts[1].strip()
                print(f"Switched sender phone number to: {current_phone}\n")
            else:
                print("Usage: /phone <number>\n")
            continue

        try:
            print("⏳ Waiting for CPAA backend reply...")
            reply = send_and_wait(
                backend_url=backend_url,
                state=state,
                phone_number=current_phone,
                text=user_input,
                display_name=display_name,
                timeout=timeout,
            )
            if reply:
                print(f"\n🤖 [{reply.timestamp}] CPAA -> {reply.to}:\n{reply.text}\n")
            else:
                print(
                    f"\n⚠️ Timed out after {timeout:.0f}s waiting for a reply. "
                    "Check backend logs (if it replies late, it will still print here).\n"
                )
        except httpx.HTTPError as exc:
            print(f"\n❌ Failed to send to {backend_url}/webhook: {exc}\n")


def run_listen_only(state: EmulatorState) -> None:
    print("Listening for outgoing messages from CPAA backend. Press Ctrl+C to stop.\n")
    try:
        while True:
            try:
                msg = state.inbox.get(timeout=0.5)
                print(f"📩 [{msg.timestamp}] CPAA -> {msg.to}:\n{msg.text}\n")
            except queue.Empty:
                continue
    except KeyboardInterrupt:
        print("\nStopping listener.")


def parse_host_port(url: str) -> tuple[str, int]:
    parsed = httpx.URL(url)
    host = parsed.host or "127.0.0.1"
    port = parsed.port or 9000
    return host, port


def main() -> int:
    default_host, default_port = parse_host_port(DEFAULT_EMULATOR_URL)

    parser = argparse.ArgumentParser(
        description="Local WhatsApp emulator for communicating with the CPAA backend."
    )
    parser.add_argument(
        "--backend-url",
        default=DEFAULT_BACKEND_URL,
        help=f"CPAA backend base URL (default: {DEFAULT_BACKEND_URL})",
    )
    parser.add_argument(
        "--emu-host",
        default=default_host,
        help=f"Host for mock WhatsApp Graph API server (default: {default_host})",
    )
    parser.add_argument(
        "--emu-port",
        type=int,
        default=default_port,
        help=f"Port for mock WhatsApp Graph API server (default: {default_port})",
    )
    parser.add_argument(
        "--phone",
        default=DEFAULT_PHONE_NUMBER,
        help=f"Sender WhatsApp phone number (default: {DEFAULT_PHONE_NUMBER})",
    )
    parser.add_argument(
        "--name",
        default="Emulator User",
        help="Sender display name in webhook contacts payload",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Seconds to wait for backend reply per message (default: 60)",
    )
    parser.add_argument(
        "-m",
        "--message",
        help="Send a single message, print the reply, and exit",
    )
    parser.add_argument(
        "--listen",
        action="store_true",
        help="Run only the mock Graph API receiver server without an interactive prompt",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Run GET /webhook verification check against the backend and exit",
    )
    args = parser.parse_args()

    backend_url = args.backend_url.rstrip("/")

    if args.verify:
        return 0 if verify_backend_webhook(backend_url, DEFAULT_VERIFY_TOKEN) else 1

    state = EmulatorState()
    mock_app = create_mock_meta_app(state, print_unsolicited=not args.listen)
    server = MockServerThread(mock_app, args.emu_host, args.emu_port)

    try:
        server.start()
    except Exception as exc:
        print(f"❌ {exc}")
        return 1

    emu_url = f"http://{args.emu_host}:{args.emu_port}"
    print(f"🧪 WhatsApp Emulator listening on {emu_url}")
    print(f"🔗 Target CPAA webhook: {backend_url}/webhook")

    expected_emu = os.getenv("WHATSAPP_EMULATOR_URL", "http://127.0.0.1:9000").rstrip("/")
    if emu_url != expected_emu and not args.emu_host == "0.0.0.0":
        print(
            f"⚠️ Note: backend WHATSAPP_EMULATOR_URL is {expected_emu}, "
            f"which differs from {emu_url}."
        )

    if check_backend_health(backend_url):
        print(f"✅ CPAA backend is online at {backend_url}\n")
    else:
        print(
            f"⚠️ CPAA backend is not reachable at {backend_url} yet. "
            "Start it with: .venv\\Scripts\\python.exe run.py\n"
        )

    try:
        if args.listen:
            run_listen_only(state)
            return 0

        if args.message is not None:
            reply = send_and_wait(
                backend_url=backend_url,
                state=state,
                phone_number=args.phone,
                text=args.message,
                display_name=args.name,
                timeout=args.timeout,
            )
            if reply:
                print(reply.text)
                return 0
            print(f"Timed out after {args.timeout:.0f}s waiting for a reply.", file=sys.stderr)
            return 1

        run_interactive(
            backend_url=backend_url,
            state=state,
            phone_number=args.phone,
            display_name=args.name,
            timeout=args.timeout,
        )
        return 0
    finally:
        server.stop()


if __name__ == "__main__":
    raise SystemExit(main())
