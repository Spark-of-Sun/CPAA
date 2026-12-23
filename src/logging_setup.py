"""Structured logs for ELK: every console line and request also goes to logs/app.jsonl.

One JSON object per line: time, level, logger, message, plus fields for requests. Turn off
with LOG_JSON=off. Message text and full phone numbers are never printed by the app.
"""
import json
import logging
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

_console = logging.getLogger("cpaa.console")
_requests = logging.getLogger("cpaa.request")
_FIELDS = ("request_id", "method", "route", "status", "ms")
_QUIET = ("/health", "/metrics")


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        out = {"@timestamp": datetime.fromtimestamp(r.created, timezone.utc).isoformat(timespec="milliseconds"),
               "level": r.levelname, "logger": r.name, "message": r.getMessage(),
               "instance": os.getenv("HOSTNAME", "local")}
        out.update({f: getattr(r, f) for f in _FIELDS if hasattr(r, f)})
        if r.exc_info:
            out["exception"] = self.formatException(r.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


class _Tee:
    """Passes console output through unchanged and logs each finished line."""

    def __init__(self, stream):
        self._stream, self._rest = stream, ""

    def write(self, text: str) -> int:
        n = self._stream.write(text)
        *lines, self._rest = (self._rest + text).split("\n")
        for line in lines:
            if line.strip():
                level = (logging.ERROR if re.match(r"\s*error\b", line, re.I) else
                         logging.WARNING if re.match(r"\s*warning\b", line, re.I) else logging.INFO)
                _console.log(level, line.strip())
        return n

    def __getattr__(self, name):
        return getattr(self._stream, name)


def setup():
    if os.getenv("LOG_JSON", "on").strip().lower() == "off" or _console.handlers:
        return
    folder = os.getenv("TRIGGER_LOG_DIR", "logs")
    os.makedirs(folder, exist_ok=True)
    handler = RotatingFileHandler(os.path.join(folder, "app.jsonl"), maxBytes=20_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(JsonFormatter())
    for logger in (_console, _requests, logging.getLogger("cpaa.triggers")):
        logger.addHandler(handler)
        logger.setLevel(min(logger.level or logging.INFO, logging.INFO))
        logger.propagate = False
    for name in ("uvicorn.error", "strands"):  # tracebacks and library warnings
        logging.getLogger(name).addHandler(handler)
    sys.stdout = _Tee(sys.stdout)


class RequestLogMiddleware:
    """One line per request. Logs the route pattern, not the URL, so no ids or codes are kept."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith(_QUIET):
            return await self.app(scope, receive, send)
        started, status, request_id = time.perf_counter(), 500, uuid.uuid4().hex[:12]

        async def wrapped(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", []).append((b"x-request-id", request_id.encode()))
            await send(message)

        try:
            await self.app(scope, receive, wrapped)
        finally:
            route = getattr(scope.get("route"), "path", None) or "(no route)"
            _requests.log(logging.ERROR if status >= 500 else logging.INFO, f"{scope['method']} {route} {status}", extra={
                "request_id": request_id, "method": scope["method"], "route": route, "status": status,
                "ms": round((time.perf_counter() - started) * 1000)})


class StripPrefixMiddleware:
    """For load balancers that can't rewrite paths (AWS ALB): serve /api/... as /..."""

    def __init__(self, app, prefix: str):
        self.app, self.prefix = app, prefix.rstrip("/")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith(self.prefix + "/"):
            path = scope["path"][len(self.prefix):]
            scope = {**scope, "path": path, "raw_path": path.encode()}
        await self.app(scope, receive, send)
