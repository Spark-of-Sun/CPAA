"""WhatsApp number linking service - Phone OTP only"""
import json
import os
import secrets
import string
from datetime import datetime, timezone
from typing import Optional, Dict
from sqlalchemy import select
from src.clock import utcnow
from src.services.redis_client import redis_client
from src.database import async_session, read_session
from src.models.db_models import User


class LinkingError(Exception):
    """The database couldn't be reached; the message is safe to show"""


class WhatsAppLinkingService:
    """
    Service for linking WhatsApp numbers to Auth0 users via Phone OTP.
    
    Single flow:
    1. User enters phone number on dashboard
    2. OTP sent to their WhatsApp
    3. User enters OTP on dashboard
    4. Account linked!
    """
    
    OTP_LENGTH = 6
    OTP_EXPIRY_MINUTES = 10
    
    def _generate_otp(self) -> str:
        """Generate a 6-digit OTP"""
        return ''.join(secrets.choice(string.digits) for _ in range(self.OTP_LENGTH))
    
    @staticmethod
    def normalize_phone(phone: str) -> str:
        """Digits only, the way WhatsApp sends numbers (+91 98... -> 9198...)"""
        return "".join(c for c in phone or "" if c.isdigit())

    async def create_dashboard_code(self, auth0_user_id: str) -> str:
        """Code shown on the dashboard, for the user to send from WhatsApp. Replaces any earlier one."""
        await redis_client._ensure_connected()
        old = await redis_client.client.get(f"dashboard_code_of:{auth0_user_id}")
        if old:
            await redis_client.delete(f"dashboard_code:{old}")
        ttl = self.OTP_EXPIRY_MINUTES * 60
        for _ in range(5):
            code = self._generate_otp()
            if await redis_client.client.set(f"dashboard_code:{code}", json.dumps({"auth0_user_id": auth0_user_id}), nx=True, ex=ttl):
                await redis_client.client.set(f"dashboard_code_of:{auth0_user_id}", code, ex=ttl)
                return code
        raise RuntimeError("Could not generate a unique code")

    async def create_phone_otp(self, phone_number: str) -> str:
        """OTP asked for from WhatsApp, to be typed on the dashboard by whoever is signed in there."""
        code = self._generate_otp()
        await redis_client.set(f"phone_otp:whatsapp:{phone_number}", {"code": code, "attempts": 0},
                               ttl=self.OTP_EXPIRY_MINUTES * 60)
        return code

    async def send_otp(self, auth0_user_id: str, phone_number: str) -> str:
        """
        Generate and store OTP for phone verification.
        Returns the OTP code to be sent via WhatsApp.
        """
        code = self._generate_otp()
        
        # Store OTP
        await redis_client.set(
            f"phone_otp:{auth0_user_id}:{phone_number}",
            {
                "code": code,
                "auth0_user_id": auth0_user_id,
                "phone_number": phone_number,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "attempts": 0
            },
            ttl=self.OTP_EXPIRY_MINUTES * 60
        )
        
        return code
    
    async def verify_otp(self, auth0_user_id: str, phone_number: str, code: str) -> Dict:
        """Verify OTP and link phone to user"""
        # A code can come from the dashboard or from texting "otp"; either one is fine
        waiting = {}
        for key in (f"phone_otp:{auth0_user_id}:{phone_number}", f"phone_otp:whatsapp:{phone_number}"):
            data = await redis_client.get(key)
            if data:
                waiting[key] = data
        if not waiting:
            return {"success": False, "error": "OTP expired. Please request a new one."}

        usable = {k: d for k, d in waiting.items() if d.get("attempts", 0) < 3}
        if not usable:
            await redis_client.delete(*waiting)
            return {"success": False, "error": "Too many attempts. Please request a new OTP."}

        if not any(secrets.compare_digest(str(d.get("code")).encode(), str(code).strip().encode()) for d in usable.values()):
            for key, data in usable.items():
                left = await redis_client.client.ttl(key)  # a wrong guess must not extend the code
                if left > 0:
                    await redis_client.set(key, {**data, "attempts": data.get("attempts", 0) + 1}, ttl=left)
            return {"success": False, "error": "Incorrect OTP. Please try again."}

        refused = await self._cannot_link(auth0_user_id, phone_number)
        if refused:
            return {"success": False, "error": refused}

        # Create link
        await self._create_link(auth0_user_id, phone_number)
        
        # Cleanup
        await redis_client.delete(*waiting)
        
        return {
            "success": True,
            "auth0_user_id": auth0_user_id,
            "phone_number": phone_number
        }
    
    async def _cannot_link(self, auth0_user_id: str, phone_number: str) -> Optional[str]:
        """Why this account and number can't be linked, or None"""
        owner = await self.get_auth0_user_for_phone(phone_number)
        if owner and owner != auth0_user_id:
            return "This phone is already linked to another account."
        current = (await self.get_status(auth0_user_id)).get("phone_number")
        if current and current != phone_number:
            return "Your account already has a WhatsApp number. Unlink it first."
        return None

    async def _create_link(self, auth0_user_id: str, phone_number: str):
        """Create bidirectional link between Auth0 user and WhatsApp number"""
        # Store in database
        try:
            async with async_session() as session:
                result = await session.execute(
                    select(User).where(User.id == auth0_user_id)
                )
                user = result.scalar_one_or_none()
                
                now = utcnow()  # naive datetime, no timezone

                if user:
                    user.whatsapp_number = phone_number
                    user.whatsapp_linked_at = now
                    user.updated_at = now
                else:
                    user = User(
                        id=auth0_user_id,
                        whatsapp_number=phone_number,
                        whatsapp_linked_at=now,
                        updated_at=now
                    )
                    session.add(user)
                
                await session.commit()
        except Exception as e:
            print(f"ERROR: Could not save the WhatsApp link: {type(e).__name__}")
            raise LinkingError("The link couldn't be saved. Please try again.") from e
        
        # Also store in Redis for fast lookup
        await redis_client.set(f"user_whatsapp:{auth0_user_id}", phone_number, ttl=None)
        await redis_client.set(
            f"whatsapp_user:{phone_number}",
            {
                "auth0_user_id": auth0_user_id,
                "phone_number": phone_number,
                "linked_at": utcnow().isoformat()
            },
            ttl=None
        )
        
    async def unlink(self, auth0_user_id: str) -> bool:
        """Unlink WhatsApp from user"""
        phone = await redis_client.get(f"user_whatsapp:{auth0_user_id}")
        # redis_client.get() json-decodes, so an all-digit phone comes back as int
        phone = str(phone) if phone is not None else None
        if not phone:
            # Try from DB
            try:
                async with read_session() as session:
                    result = await session.execute(
                        select(User).where(User.id == auth0_user_id)
                    )
                    user = result.scalar_one_or_none()
                    if user and user.whatsapp_number:
                        phone = user.whatsapp_number
            except Exception as e:
                print(f"Error getting phone from DB: {e}")
        
        if not phone:
            return False
        
        # Remove from database
        try:
            async with async_session() as session:
                result = await session.execute(
                    select(User).where(User.id == auth0_user_id)
                )
                user = result.scalar_one_or_none()
                if user:
                    user.whatsapp_number = None
                    user.whatsapp_linked_at = None
                    await session.commit()
        except Exception as e:
            # The number would keep its access through the database, so don't claim success
            print(f"ERROR: Could not unlink: {type(e).__name__}")
            raise LinkingError("The number couldn't be unlinked. Please try again.") from e
        
        # Remove from Redis
        await redis_client.delete(f"user_whatsapp:{auth0_user_id}")
        await redis_client.delete(f"whatsapp_user:{phone}")
        
        return True
    
    async def get_status(self, auth0_user_id: str) -> Dict:
        """Get linking status - check DB first, then Redis"""
        phone = None
        linked_at = None
        
        # Check database first
        try:
            async with read_session() as session:
                result = await session.execute(
                    select(User).where(User.id == auth0_user_id)
                )
                user = result.scalar_one_or_none()
                if user and user.whatsapp_number:
                    phone = user.whatsapp_number
                    linked_at = user.whatsapp_linked_at.isoformat() + "Z" if user.whatsapp_linked_at else None
        except Exception as e:
            print(f"Error getting status from DB: {e}")
        
        # Fallback to Redis
        if not phone:
            phone = await redis_client.get(f"user_whatsapp:{auth0_user_id}")
            # redis_client.get() json-decodes, so an all-digit phone comes back as int
            phone = str(phone) if phone is not None else None
        
        return {
            "linked": phone is not None,
            "phone_number": phone,
            "linked_at": linked_at,
            "assistant_number": self.normalize_phone(os.getenv("WHATSAPP_DISPLAY_NUMBER", "")) or None,
        }
    
    async def get_auth0_user_for_phone(self, phone_number: str) -> Optional[str]:
        """Get Auth0 user ID for a phone number - check DB first.
        Raises if the database can't answer and Redis doesn't know the number either."""
        failed = None
        # Check database first
        try:
            async with read_session() as session:
                result = await session.execute(
                    select(User).where(User.whatsapp_number == phone_number)
                )
                user = result.scalar_one_or_none()
                if user:
                    return user.id
        except Exception as e:
            print(f"WARNING: Number lookup failed in the database: {type(e).__name__}")
            failed = e
        
        # Fallback to Redis
        data = await redis_client.get(f"whatsapp_user:{phone_number}")
        if not data and failed:
            raise LinkingError("Couldn't check this number. Please try again.") from failed
        return data.get("auth0_user_id") if data else None
    
    async def is_phone_linked(self, phone_number: str) -> bool:
        """Check if phone is linked - check DB first"""
        # Check database first
        try:
            async with read_session() as session:
                result = await session.execute(
                    select(User).where(User.whatsapp_number == phone_number)
                )
                user = result.scalar_one_or_none()
                if user:
                    return True
        except Exception as e:
            print(f"Error checking link in DB: {e}")
        
        # Fallback to Redis
        return await redis_client.exists(f"whatsapp_user:{phone_number}")

    async def verify_phone_code(self, phone_number: str, code: str) -> Dict:
        """
        Verify a dashboard-generated code sent via WhatsApp.
        This is for reverse flow: dashboard generates code, user sends it via WhatsApp.
        """
        # Look for pending code in Redis
        key = f"dashboard_code:{code}"
        code_data = await redis_client.get(key)
        
        if not code_data:
            # Code not found - might not be a linking code
            return {"success": False, "error": "invalid_code"}
        
        auth0_user_id = code_data.get("auth0_user_id")
        if not auth0_user_id:
            return {"success": False, "error": "Invalid code data"}
        
        # Check if phone already linked to another user
        refused = await self._cannot_link(auth0_user_id, phone_number)
        if refused:
            return {"success": False, "error": refused}
        
        # Create link
        await self._create_link(auth0_user_id, phone_number)
        
        # Cleanup
        await redis_client.delete(key)
        
        return {
            "success": True,
            "auth0_user_id": auth0_user_id,
            "phone_number": phone_number
        }


whatsapp_linking = WhatsAppLinkingService()
