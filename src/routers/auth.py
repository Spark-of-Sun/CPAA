"""Auth0 authentication routes"""
import os

import httpx
from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import RedirectResponse
from src.services.auth import PROVIDER, oauth, get_logout_url
from src.services import audit
from src.services.user_service import free_email
from src.database import async_session
from src.models.db_models import User
from src.config import settings
from sqlalchemy import func, select
from datetime import datetime

router = APIRouter()


def _sign_in_unavailable(e: Exception) -> RedirectResponse:
    """The sign-in provider can't be reached: go back to the site, which says so"""
    print(f"WARNING: Sign-in provider not reachable: {type(e).__name__}")
    return RedirectResponse(url=f"{os.getenv('FRONTEND_URL', 'http://localhost:3000')}/dashboard?signin=unavailable")


@router.get("/login")
async def login(request: Request):
    """Redirect to Auth0 login"""
    redirect_uri = (
        os.getenv("AUTH0_REDIRECT_URI")
        or os.getenv("AUTH0_REDIRECT_URL")
        or settings.auth0_redirect_uri
    )
    if redirect_uri:
        if redirect_uri.endswith("/auth/authorize"):
            redirect_uri = redirect_uri[:-len("/auth/authorize")] + "/auth/callback"
    else:
        redirect_uri = str(request.url_for("callback"))
        if request.headers.get("x-forwarded-proto") == "https" and redirect_uri.startswith("http://"):
            redirect_uri = redirect_uri.replace("http://", "https://", 1)

    for last_try in (False, True):
        try:
            return await oauth.login.authorize_redirect(request, redirect_uri)
        except httpx.TransportError as e:  # slow or dropped connection
            if last_try:
                return _sign_in_unavailable(e)


async def _existing_account(user_id: str, email: str | None, verified) -> str:
    """The standby provider gives people a new id. Match them to their account by email, but only
    if the provider confirmed the address: otherwise anyone could claim someone else's account."""
    if not email or str(verified).lower() != "true":
        raise HTTPException(status_code=403, detail="Verify your email address first, then sign in again.")
    async with async_session() as session:
        known = (await session.execute(select(User.id).where(func.lower(User.email) == email.lower()))).scalars().first()
    return known or user_id


@router.get("/callback")
@router.get("/authorize")
async def callback(request: Request):
    """Handle Auth0 callback after login"""
    try:
        token = await oauth.login.authorize_access_token(request)
        
        # Get user info
        userinfo = token.get("userinfo", {})
        user_id = userinfo.get("sub")
        email = userinfo.get("email")
        name = userinfo.get("name")
        picture = userinfo.get("picture")
        if not user_id:
            raise HTTPException(status_code=400, detail="Authentication failed")

        if PROVIDER == "cognito":
            user_id = await _existing_account(user_id, email, userinfo.get("email_verified"))

        # Only the profile goes in the signed session cookie. The full token set is not
        # needed and can push the cookie past the 4 KB browser limit.
        request.session["user"] = {"userinfo": {"sub": user_id, "email": email, "name": name, "picture": picture}}

        # Save to database
        if user_id:
            try:
                async with async_session() as session:
                    result = await session.execute(
                        select(User).where(User.id == user_id)
                    )
                    user = result.scalar_one_or_none()
                    
                    # Only a confirmed address is stored, so nobody can sit on someone else's
                    confirmed = str(userinfo.get("email_verified")).lower() == "true"
                    stored = await free_email(session, user_id, email) if confirmed else (user.email if user else None)

                    if user:
                        # Update existing user
                        user.email = stored
                        user.name = name
                        user.picture = picture
                        user.last_active_at = datetime.utcnow()
                    else:
                        # Create new user
                        user = User(
                            id=user_id,
                            email=stored,
                            name=name,
                            picture=picture,
                            created_at=datetime.utcnow(),
                            updated_at=datetime.utcnow(),
                        )
                        session.add(user)
                    
                    await session.commit()
                    print(f"User saved to DB: {user_id}")
            except Exception as e:
                print(f"ERROR: Could not save user to DB: {e}")

        await audit.record(user_id, "login")

        frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3000")
        return RedirectResponse(url=f"{frontend_url}/dashboard")

    except HTTPException:
        raise
    except httpx.TransportError as e:
        return _sign_in_unavailable(e)
    except Exception as e:
        print("AUTH ERROR:", str(e))
        raise HTTPException(status_code=400, detail="Authentication failed")


@router.get("/logout")
async def logout(request: Request):
    """Logout user and clear session"""
    user = request.session.get("user", {})
    userinfo = user.get("userinfo", {})
    await audit.record(userinfo.get("sub"), "logout")
    request.session.clear()
    
    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3000")
    response = RedirectResponse(url=get_logout_url(frontend_url))
    response.delete_cookie(key="cpaa_user_id", path="/")  # set by older versions
    response.delete_cookie(key="session", path="/")
    return response


async def get_current_user_dep(request: Request) -> dict:
    """Dependency to require authentication. Returns the profile with a non-empty "sub"."""
    userinfo = (request.session.get("user") or {}).get("userinfo") or {}
    if not userinfo.get("sub"):
        raise HTTPException(status_code=401, detail="Not authenticated")
    return userinfo


@router.get("/me")
async def get_current_user(user: dict = Depends(get_current_user_dep)):
    """Get current authenticated user"""
    return {"user_id": user["sub"], "email": user.get("email"), "name": user.get("name"), "picture": user.get("picture")}
