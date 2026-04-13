"""Authentication dependencies for FastAPI routes.

Cyclomatic complexity annotations are included per function.
Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

import uuid

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models.user import User
from app.services.auth_service import get_user_by_id

_SESSION_KEY = "user_id"
_LOGIN_URL = "/auth/login"


class AuthRedirectError(Exception):
    """Raised when a user is not authenticated and should be redirected to login.

    Handled by an exception handler registered in app.main.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """FastAPI dependency that extracts the current user from session.

    Raises AuthRedirectError if not authenticated — the exception handler
    in main.py converts this into a redirect to the login page.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    user_id_str = request.session.get(_SESSION_KEY)
    if user_id_str is None:
        raise AuthRedirectError()

    try:
        user_id = uuid.UUID(user_id_str)
    except (ValueError, TypeError):
        request.session.clear()
        raise AuthRedirectError()

    user = await get_user_by_id(db, user_id)
    if user is None:
        request.session.clear()
        raise AuthRedirectError()

    return user


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Same as get_current_user but returns None instead of raising.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    user_id_str = request.session.get(_SESSION_KEY)
    if user_id_str is None:
        return None

    try:
        user_id = uuid.UUID(user_id_str)
    except (ValueError, TypeError):
        return None

    return await get_user_by_id(db, user_id)
