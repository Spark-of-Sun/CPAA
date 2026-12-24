"""The database stores UTC times without a timezone."""
from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def stamp(when):
    """A stored time for the website, marked as UTC so the browser turns it into the reader's local time"""
    return when.isoformat() + ("" if when.tzinfo else "Z") if when else None


def in_words(when: datetime, tz) -> str:
    """Mon, 28 Dec 2026, 7:30 PM in the user's own time. A time without a zone is taken as local already."""
    when = when.astimezone(tz) if when.tzinfo else when
    return f"{when.strftime('%a')}, {when.day} {when.strftime('%b %Y')}, {when.strftime('%I:%M %p').lstrip('0')}"
