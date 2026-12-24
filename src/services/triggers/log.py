"""Trigger logging.

Everything the listener does (connect, reconnect, raw events, rating details,
errors) goes to logs/triggers.log. The backend terminal only gets one short
line when an event actually arrives or an action is taken.

Watch it with:  tail -f logs/triggers.log
"""
import logging
import os
from logging.handlers import RotatingFileHandler

LOG_DIR = os.getenv("TRIGGER_LOG_DIR", "logs")
os.makedirs(LOG_DIR, exist_ok=True)

tlog = logging.getLogger("cpaa.triggers")
if not any(str(getattr(h, "baseFilename", "")).endswith("triggers.log") for h in tlog.handlers):  # app.jsonl may be there already
    tlog.setLevel(logging.DEBUG if os.getenv("TRIGGER_LOG_LEVEL", "").upper() == "DEBUG" else logging.INFO)
    _h = RotatingFileHandler(os.path.join(LOG_DIR, "triggers.log"), maxBytes=5_000_000, backupCount=3)
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    tlog.addHandler(_h)
    tlog.propagate = False  # keep it out of the backend console


def _short(user_id: str) -> str:
    return (user_id or "?")[-8:]


def backend(msg: str):
    """One line in the backend console (and mirrored to the trigger log)."""
    print(msg, flush=True)
    tlog.info(msg)


def event_line(toolkit: str, user_id: str, title: str, priority: str = "", action: str = ""):
    p = f" | {priority.upper()}" if priority else ""
    a = f" → {action}" if action else ""
    backend(f"trigger {toolkit} | user …{_short(user_id)} | {title[:60]!r}{p}{a}")
