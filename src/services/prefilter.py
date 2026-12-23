"""First check on every incoming WhatsApp message, before anything else sees it.

  verified (linked) number  -> allowed
  unknown number            -> only an OTP request ("otp" / "link") or a 6-digit code
  anything else             -> dropped without a reply
"""
from typing import Optional

from src.services.redis_client import redis_client

OTP_COOLDOWN = 30  # seconds between OTPs, per phone number and per account
OTP_WORDS = {"otp", "link"}


def is_otp_request(text: Optional[str]) -> bool:
    return (text or "").strip().lower() in OTP_WORDS


def is_code(text: Optional[str]) -> bool:
    t = (text or "").strip()
    return len(t) == 6 and t.isascii() and t.isdigit()


async def allow(phone: str, text: Optional[str]) -> bool:
    if is_otp_request(text) or is_code(text):
        return True
    from src.services.whatsapp_linking import whatsapp_linking
    return bool(await whatsapp_linking.get_auth0_user_for_phone(phone))


async def otp_wait(*owners: str) -> int:
    """Claim the OTP slot for a phone number and/or account.
    Returns 0 when an OTP may be sent now, otherwise the seconds left to wait."""
    await redis_client._ensure_connected()
    r = redis_client.client
    claimed = []
    for owner in owners:
        key = f"otp_cooldown:{owner}"
        if await r.set(key, "1", nx=True, ex=OTP_COOLDOWN):
            claimed.append(key)
            continue
        left = await r.ttl(key)
        if claimed:  # nothing is sent, so don't use up the other slot
            await r.delete(*claimed)
        return max(1, left)
    return 0
