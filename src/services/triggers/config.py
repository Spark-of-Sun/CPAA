"""Static trigger configuration: priorities, survey, tiers, toolkit profiles."""

import os

PRIORITIES = ["insignificant", "low", "medium", "high"]
SURVEY_CHOICES = ["ignore", "low", "medium", "high"]   # "ignore" == insignificant
CHOICE_TO_PRIORITY = {"ignore": "insignificant", "low": "low", "medium": "medium", "high": "high"}

# The 11 general questions (apply to every toolkit). Answer: ignore/low/medium/high.
SURVEY_QUESTIONS = [
    {"id": "close_contact", "text": "A direct message or email from someone you work with closely (manager, client, teammate)."},
    {"id": "deadline", "text": "Something assigned to you with a deadline today or tomorrow (task, issue, review request)."},
    {"id": "security", "text": "A security alert: new login, password change, suspicious activity."},
    {"id": "otp", "text": "A one-time code (OTP) or verification link."},
    {"id": "money", "text": "Money: payment received, invoice due, failed payment, bank alert."},
    {"id": "schedule", "text": "A change to your schedule: meeting moved, cancelled or starting soon, a new invite."},
    {"id": "mention", "text": "Someone @mentions you or replies to you in a group channel or thread."},
    {"id": "group_activity", "text": "Normal activity in groups or channels you're in, without a mention."},
    {"id": "automated", "text": "Automated status updates: builds, deployments, file changes, ticket status changes."},
    {"id": "marketing", "text": "Newsletters, promotions, product updates and marketing."},
    {"id": "unknown_sender", "text": "A message from a new or unknown sender."},
]
SURVEY_IDS = [q["id"] for q in SURVEY_QUESTIONS]

# ── Tiers ────────────────────────────────────────────────────────────────────
# Free: every connected toolkit, fixed storage/batching, Slack DMs + @mentions.
# Pro: adjustable storage/batching within these bounds, chosen Slack channels.
# New items wait together and are ranked in one model call every BATCH_MINUTES (or sooner if
# `size` are already waiting). An urgent item can therefore take that long to raise an alert;
# the user's own exceptions (VIP senders, phrases) never wait.
BATCH_MINUTES = float(os.getenv("TRIGGER_BATCH_MINUTES") or 15)
FREE_DEFAULTS = {
    "storage": {"item": {"count": 20, "minutes": 5}, "chat": {"count": 50, "minutes": 5}},
    "batch": {"size": 50, "minutes": BATCH_MINUTES},
}
PRO_LIMITS = {
    "storage": {"item": {"count": (1, 200), "minutes": (1, 60)},
                "chat": {"count": (1, 500), "minutes": (1, 60)}},
    "batch": {"size": (5, 50), "minutes": (1, 30)},
}
TIERS = ["free", "pro"]

# ── Toolkit profiles ────────────────────────────────────────────────────────
# kind: "chat" (high-volume messages) or "item"; only decides how many are kept.
# default_triggers: (slug, trigger_config) created when the user turns triggers on.
# Toolkits not listed here are "item" kind and get every trigger type that needs
# no config (up to GENERIC_TRIGGER_CAP).
CHAT_TOOLKITS = {"slack", "discord", "microsoft_teams", "teams", "telegram", "mattermost", "rocketchat"}

TOOLKIT_PROFILES = {
    "gmail": {
        "kind": "item",
        "default_triggers": [("GMAIL_NEW_GMAIL_MESSAGE", {"labelIds": "INBOX", "userId": "me", "interval": 1})],
    },
    "slack": {
        "kind": "chat",
        "default_triggers": [("SLACK_RECEIVE_MESSAGE", {})],
    },
    "googlecalendar": {
        "kind": "item",
        "default_triggers": [
            ("GOOGLECALENDAR_EVENT_STARTING_SOON_TRIGGER", {"calendarId": "primary", "minutesBeforeStart": 15}),
            ("GOOGLECALENDAR_EVENT_CANCELED_DELETED_TRIGGER", {}),
            ("GOOGLECALENDAR_GOOGLE_CALENDAR_EVENT_UPDATED_TRIGGER", {}),
        ],
    },
}
GENERIC_TRIGGER_CAP = 6

# Apps whose alerts are high priority unless the user picks something else. A meeting can't wait
# for the next ranking round, so while the priority is "high" these skip it and alert at once.
TOOLKIT_DEFAULTS = {"zoom": "high", "googlemeet": "high"}


def kind_of(toolkit: str) -> str:
    t = (toolkit or "").lower()
    return TOOLKIT_PROFILES.get(t, {}).get("kind") or ("chat" if t in CHAT_TOOLKITS else "item")
