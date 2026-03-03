"""Authentication routes.

Cyclomatic complexity annotations are included per function.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.services.auth_service import authenticate_user, register_user

router = APIRouter(prefix="/auth", tags=["auth"])
templates = Jinja2Templates(directory="app/templates")

_SESSION_KEY = "user_id"


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    """Render login form.

    # Cyclomatic complexity: 1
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
    """
    try:
        user = await register_user(db, email, password, display_name)
        await db.commit()
        request.session[_SESSION_KEY] = str(user.id)
        return RedirectResponse(url="/", status_code=303)
    except ValueError as exc:
        return templates.TemplateResponse(
            "auth/signup.html",
            {"request": request, "error": str(exc)},
            status_code=400,
        )


@router.post("/logout")
async def logout(request: Request) -> RedirectResponse:
    """Clear session and redirect to login.

    # Cyclomatic complexity: 1
    """
    request.session.clear()
    return RedirectResponse(url="/auth/login", status_code=303)
