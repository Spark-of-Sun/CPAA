"""Structured logs for ELK: every console line and request also goes to logs/app.jsonl.

One JSON object per line: time, level, logger, message, plus fields for requests. Turn off
with LOG_JSON=off. On the console, requests that worked are summed up once a minute, and
changes and failures get a line each; LOG_REQUESTS=on shows every request instead. Message text and full phone numbers are never printed by the app.
"""
import asyncio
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
_POLLED = ("GET", "/chats/{chat_id}")  # an open chat asks every 2 seconds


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


class _Console:
    """Requests on the console: failures and changes at once, everything else as one line a minute."""

    def __init__(self):
        self.on = False
        self.reads = self.changes = self.signed_out = self.bad = 0

    def add(self, method: str, route: str, status: int, ms: int):
        if not self.on:
            return
        if not (self.reads or self.changes or self.signed_out or self.bad):
            asyncio.get_running_loop().call_later(60, self.sum_up)
        if status == 401:  # a visitor who isn't signed in; normal
            self.signed_out += 1
        elif status >= 400:
            self.bad += 1
            self._print(f"BAD       {method} {route} -> {status} ({ms} ms)")
        elif method in ("GET", "HEAD", "OPTIONS"):
            self.reads += 1
        else:
            self.changes += 1
            self._print(f"OK        {method} {route} -> {status} ({ms} ms)")

    def sum_up(self):
        parts = [f"{self.reads} page request{'' if self.reads == 1 else 's'} worked", f"{self.changes} change{'' if self.changes == 1 else 's'}" if self.changes else "",
                 f"{self.signed_out} not signed in" if self.signed_out else "", f"{self.bad} failed, see BAD above" if self.bad else ""]
        self._print(("PROBLEMS  " if self.bad else "ALL GOOD  ") + "last minute: " + ", ".join(p for p in parts if p))
        self.reads = self.changes = self.signed_out = self.bad = 0

    @staticmethod
    def _print(line: str):
        out = getattr(sys.stdout, "_stream", sys.stdout)  # past _Tee: app.jsonl already has the request
        out.write(line + "\n")
        out.flush()


_summary = _Console()


def _route(scope) -> str:
    """The path with ids taken out: /chats/{chat_id}"""
    parts, params = scope["path"].split("/"), {str(v): k for k, v in (scope.get("path_params") or {}).items()}
    if scope.get("route"):
        return "/".join(f"{{{params[s]}}}" if s in params else s for s in parts)
    # Refused before a route was chosen: keep plain words only
    return "/".join(s if re.fullmatch(r"[a-z_-]{0,30}", s) else "{id}" for s in parts)


def setup():
    if os.getenv("LOG_REQUESTS", "off").strip().lower() != "on":
        logging.getLogger("uvicorn.access").addFilter(lambda record: False)
        _summary.on = True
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
            route = "(no route)" if status == 404 and not scope.get("route") else _route(scope)
            ms = round((time.perf_counter() - started) * 1000)
            _summary.add(scope["method"], route, status, ms)
            if status >= 400 or (scope["method"], route) != _POLLED:
                _requests.log(logging.ERROR if status >= 500 else logging.INFO, f"{scope['method']} {route} {status}", extra={
                    "request_id": request_id, "method": scope["method"], "route": route, "status": status, "ms": ms})


class StripPrefixMiddleware:
    """For load balancers that can't rewrite paths (AWS ALB): serve /api/... as /..."""

    def __init__(self, app, prefix: str):
        self.app, self.prefix = app, prefix.rstrip("/")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith(self.prefix + "/"):
            path = scope["path"][len(self.prefix):]
            scope = {**scope, "path": path, "raw_path": path.encode()}
        await self.app(scope, receive, send)
