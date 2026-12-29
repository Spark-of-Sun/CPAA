"""WhatsApp linking: a code sent to WhatsApp and typed on the dashboard, or the other way round."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from src.services.whatsapp_linking import LinkingError, whatsapp_linking
from src.services.agent_manager import agent_manager
from src.routers.auth import get_current_user_dep
from src.services import audit
from src.services.prefilter import is_code, is_otp_request, otp_wait
from src.services.rate_limit import hit

router = APIRouter()


class SendOTPRequest(BaseModel):
    phone_number: str


class VerifyOTPRequest(BaseModel):
    phone_number: str
    code: str


async def _otp_slot(*owners: str):
    wait = await otp_wait(*owners)
    if wait:
        raise HTTPException(status_code=429, detail=f"Please wait {wait} seconds before requesting another code.",
                            headers={"Retry-After": str(wait)})


@router.post("/generate-code")
async def generate_code(user: dict = Depends(get_current_user_dep)):
    """Create a 6-digit code for the user to send to the assistant from WhatsApp."""
    uid = user["sub"]
    if (await whatsapp_linking.get_status(uid)).get("linked"):
        raise HTTPException(status_code=400, detail="Already linked. Unlink first to change number.")
    await _otp_slot(f"user:{uid}")
    return {"code": await whatsapp_linking.create_dashboard_code(uid),
            "expires_in": whatsapp_linking.OTP_EXPIRY_MINUTES * 60}


@router.post("/send-otp")
async def send_otp(request: SendOTPRequest, user: dict = Depends(get_current_user_dep)):
    """
    Send OTP to user's WhatsApp number.
    
    Flow:
    1. User enters phone on dashboard
    2. OTP sent to WhatsApp
    3. User enters OTP on dashboard
    4. Linked!
    """
    auth0_user_id = user.get("sub")
    phone = whatsapp_linking.normalize_phone(request.phone_number)
    
    if not phone or len(phone) < 10:
        raise HTTPException(status_code=400, detail="Invalid phone number")
    
    # Check if already linked
    status = await whatsapp_linking.get_status(auth0_user_id)
    if status.get("linked"):
        raise HTTPException(status_code=400, detail="Already linked. Unlink first to change number.")
    
    # Check if phone linked to another user
    if await whatsapp_linking.is_phone_linked(phone):
        raise HTTPException(status_code=400, detail="This phone is linked to another account")
    
    await _otp_slot(f"user:{auth0_user_id}", f"phone:{phone}")

    # Generate OTP
    code = await whatsapp_linking.send_otp(auth0_user_id, phone)
    
    # Send via WhatsApp
    from src.routers.webhook import send_whatsapp_message
    sent = await send_whatsapp_message(
        phone,
        f"🔐 Your verification code is: *{code}*\n\nEnter this on the dashboard to link your WhatsApp.\n\nExpires in 10 minutes."
    )
    
    if not sent:
        raise HTTPException(status_code=502, detail="WhatsApp didn't accept the message. Check the number and try again.")
    return {"status": "sent", "message": "OTP sent to your WhatsApp"}


@router.post("/verify-otp")
async def verify_otp(request: VerifyOTPRequest, user: dict = Depends(get_current_user_dep)):
    """Verify OTP and link WhatsApp"""
    auth0_user_id = user.get("sub")
    if not await hit(f"otpverify:{auth0_user_id}", 15, window=3600):  # guesses, not requests
        raise HTTPException(status_code=429, detail="Too many attempts. Try again in an hour.")
    
    try:
        result = await whatsapp_linking.verify_otp(
            auth0_user_id=auth0_user_id,
            phone_number=whatsapp_linking.normalize_phone(request.phone_number),
            code=request.code
        )
    except LinkingError as e:
        raise HTTPException(status_code=503, detail=str(e))
    
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    await audit.record(auth0_user_id, "whatsapp.link")
    
    return result


@router.get("/status")
async def get_status(user: dict = Depends(get_current_user_dep)):
    """Get WhatsApp linking status"""
    auth0_user_id = user.get("sub")
    return await whatsapp_linking.get_status(auth0_user_id)


@router.delete("/unlink")
async def unlink(user: dict = Depends(get_current_user_dep)):
    """Unlink WhatsApp"""
    auth0_user_id = user.get("sub")
    
    try:
        success = await whatsapp_linking.unlink(auth0_user_id)
    except LinkingError as e:
        raise HTTPException(status_code=503, detail=str(e))
    if not success:
        raise HTTPException(status_code=404, detail="No WhatsApp linked")
    
    await agent_manager.clear_session(auth0_user_id)
    await audit.record(auth0_user_id, "whatsapp.unlink")
    
    return {"status": "unlinked"}


async def handle_linking_message(phone_number: str, message: str) -> str | None:
    """
    Handle linking-related messages from WhatsApp.
    Returns the reply if handled ("" = handled, send nothing), None if not a linking command.
    """
    text = message.strip().lower()
    
    # Check if user wants to link
    if is_otp_request(text):
        # Check if already linked
        auth0_user_id = await whatsapp_linking.get_auth0_user_for_phone(phone_number)
        if auth0_user_id:
            return "✅ Your WhatsApp is already linked to an account!"
        
        if await otp_wait(f"phone:{phone_number}"):
            return ""  # within 30 seconds of the last OTP: ignore
        code = await whatsapp_linking.create_phone_otp(phone_number)
        return (
            f"🔐 Your verification code is: *{code}*\n\n"
            "Sign in to the dashboard, open WhatsApp, enter this number, choose *I have a code* and type it in.\n\n"
            "Expires in 10 minutes. Never share this code with anyone."
        )
    
    # Check if message is a 6-digit code (dashboard-generated)
    if is_code(text) and not await whatsapp_linking.get_auth0_user_for_phone(phone_number):
        # An unlimited guesser could attach their phone to someone else's account
        if not await hit(f"linktry:{phone_number}", 5, window=3600):
            return "⏳ Too many codes tried. Please wait an hour and try again."
        # Try to verify as a dashboard-generated code
        try:
            result = await whatsapp_linking.verify_phone_code(phone_number, text)
        except LinkingError as e:
            return f"❌ {e}"
        if result.get("success"):
            await audit.record(result["auth0_user_id"], "whatsapp.link")
            return "✅ Your WhatsApp is now linked! You can now use all your connected tools."
        elif result.get("error") == "invalid_code":
            return None  # Not a linking code, let agent handle it
        else:
            return f"❌ {result.get('error', 'Failed to link')}"
    
    # Check unlink command
    if text == "unlink":
        auth0_user_id = await whatsapp_linking.get_auth0_user_for_phone(phone_number)
        if not auth0_user_id:
            return "⚠️ Your WhatsApp is not linked to any account."
        
        try:
            success = await whatsapp_linking.unlink(auth0_user_id)
        except LinkingError:
            success = False
        if success:
            await agent_manager.clear_session(auth0_user_id)
            await audit.record(auth0_user_id, "whatsapp.unlink")
            return "✅ Your WhatsApp has been unlinked."
        return "❌ Failed to unlink. Please try again."
    
    # Not a linking command
    return None
