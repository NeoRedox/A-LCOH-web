"""Authentication routes.

Cyclomatic complexity annotations are included per function.
Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import sanitize_exception
from app.db import get_db
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User
from app.services.auth_service import authenticate_user, register_user
from app.services.email_service import send_password_reset_email

_logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])
templates = Jinja2Templates(directory="app/templates")

_SESSION_KEY = "user_id"
_RESET_TOKEN_TTL_HOURS = 1


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    """Render login form.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse("auth/login.html", {"request": request})


@router.post("/login", response_class=RedirectResponse, response_model=None)
async def login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    """Process login form.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    user = await authenticate_user(db, email, password)
    if user is None:
        return templates.TemplateResponse(
            "auth/login.html",
            {"request": request, "error": "Invalid email or password"},
            status_code=401,
        )

    await db.commit()
    request.session[_SESSION_KEY] = str(user.id)
    return RedirectResponse(url="/", status_code=303)


@router.get("/signup", response_class=HTMLResponse)
async def signup_page(request: Request) -> HTMLResponse:
    """Render signup form.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse("auth/signup.html", {"request": request})


@router.post("/signup", response_model=None)
async def signup(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    display_name: str = Form(None),
    db: AsyncSession = Depends(get_db),
):
    """Process signup form.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    try:
        user = await register_user(db, email, password, display_name)
        await db.commit()
        request.session[_SESSION_KEY] = str(user.id)
        return RedirectResponse(url="/", status_code=303)
    except Exception as exc:
        user_message, _ref = sanitize_exception(exc, _logger, context={"op": "signup"})
        return templates.TemplateResponse(
            "auth/signup.html",
            {"request": request, "error": user_message},
            status_code=400,
        )


@router.get("/forgot-password", response_class=HTMLResponse)
async def forgot_password_page(request: Request) -> HTMLResponse:
    """Render forgot-password form.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse("auth/forgot_password.html", {"request": request})


@router.post("/forgot-password", response_class=HTMLResponse)
async def forgot_password_submit(
    request: Request,
    email: str = Form(...),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Create a reset token and send email if the address exists.

    Always shows a success message regardless of whether the email exists
    to avoid leaking which addresses are registered.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    result = await db.execute(select(User).where(User.email == email.lower().strip()))
    user = result.scalars().first()

    if user:
        token = secrets.token_urlsafe(32)
        expires_at = datetime.now(timezone.utc) + timedelta(hours=_RESET_TOKEN_TTL_HOURS)
        db.add(PasswordResetToken(user_id=user.id, token=token, expires_at=expires_at))
        await db.commit()

        settings = request.app.state.settings if hasattr(request.app.state, "settings") else None
        from app.config import get_settings as _gs
        _settings = _gs()
        reset_url = f"{_settings.app_base_url}/auth/reset-password?token={token}"

        try:
            await send_password_reset_email(user.email, reset_url)
        except Exception:
            _logger.exception("Failed to send password reset email to %s", user.email)

    return templates.TemplateResponse(
        "auth/forgot_password.html",
        {"request": request, "sent": True},
    )


@router.get("/reset-password", response_class=HTMLResponse)
async def reset_password_page(
    request: Request,
    token: str,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Validate token and render the new-password form.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    result = await db.execute(
        select(PasswordResetToken).where(PasswordResetToken.token == token)
    )
    reset_token = result.scalars().first()

    now = datetime.now(timezone.utc)
    if not reset_token or reset_token.used or reset_token.expires_at < now:
        return templates.TemplateResponse(
            "auth/reset_password.html",
            {"request": request, "token": token, "invalid": True},
        )

    return templates.TemplateResponse(
        "auth/reset_password.html",
        {"request": request, "token": token},
    )


@router.post("/reset-password", response_model=None)
async def reset_password_submit(
    request: Request,
    token: str = Form(...),
    new_password: str = Form(...),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse | RedirectResponse:
    """Consume the token and update the user's password.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    result = await db.execute(
        select(PasswordResetToken).where(PasswordResetToken.token == token)
    )
    reset_token = result.scalars().first()

    now = datetime.now(timezone.utc)
    if not reset_token or reset_token.used or reset_token.expires_at < now:
        return templates.TemplateResponse(
            "auth/reset_password.html",
            {"request": request, "token": token, "invalid": True},
        )

    user_result = await db.execute(select(User).where(User.id == reset_token.user_id))
    user = user_result.scalars().first()

    user.password_hash = bcrypt.hashpw(
        new_password.encode("utf-8"), bcrypt.gensalt()
    ).decode("utf-8")
    reset_token.used = True
    await db.commit()

    return RedirectResponse(url="/auth/login?reset=1", status_code=303)


@router.post("/logout")
async def logout(request: Request) -> RedirectResponse:
    """Clear session and redirect to login.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    request.session.clear()
    return RedirectResponse(url="/auth/login", status_code=303)
