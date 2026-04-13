"""Admin-only dependency for FastAPI routes.

Cyclomatic complexity: require_admin = 2
Algorithmic complexity: O(1)
"""
from __future__ import annotations

from fastapi import Depends, HTTPException

from app.dependencies.auth import get_current_user
from app.models.user import User


async def require_admin(user: User = Depends(get_current_user)) -> User:
    """FastAPI dependency that ensures the current user is an admin.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
