"""Authentication dependencies for FastAPI routes.

Cyclomatic complexity annotations are included per function.
"""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models.user import User
from app.services.auth_service import get_user_by_id

_SESSION_KEY = "user_id"


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """FastAPI dependency that extracts the current user from session.

    Raises HTTPException 401 if not authenticated.

    # Cyclomatic complexity: 4
    """
    user_id_str = request.session.get(_SESSION_KEY)
    if user_id_str is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    try:
        user_id = uuid.UUID(user_id_str)
    except (ValueError, TypeError):
        request.session.clear()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session",
        )

    user = await get_user_by_id(db, user_id)
    if user is None:
        request.session.clear()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    return user


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Same as get_current_user but returns None instead of raising.

    # Cyclomatic complexity: 3
    """
    user_id_str = request.session.get(_SESSION_KEY)
    if user_id_str is None:
        return None

    try:
        user_id = uuid.UUID(user_id_str)
    except (ValueError, TypeError):
        return None

    return await get_user_by_id(db, user_id)
