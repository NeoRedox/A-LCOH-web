"""Authentication service.

Handles user registration, authentication, and session management.
Uses bcrypt for password hashing and itsdangerous for session tokens.

Cyclomatic complexity annotations are included per function.
Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

import bcrypt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


async def register_user(
    db: AsyncSession,
    email: str,
    password: str,
    display_name: str | None = None,
) -> User:
    """Register a new user with hashed password.

    Raises ValueError if email already exists.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    stmt = select(User).where(User.email == email)
    result = await db.execute(stmt)
    existing = result.scalar_one_or_none()
    if existing is not None:
        # Imported here to avoid a circular import at module load time.
        from app.core.errors import UserFacingError
        raise UserFacingError("This email is already registered. Please log in instead.")

    password_hash = bcrypt.hashpw(
        password.encode("utf-8"), bcrypt.gensalt()
    ).decode("utf-8")

    user = User(
        email=email,
        password_hash=password_hash,
        display_name=display_name,
    )
    db.add(user)
    await db.flush()
    return user


async def authenticate_user(
    db: AsyncSession,
    email: str,
    password: str,
) -> User | None:
    """Authenticate a user by email and password.

    Returns User if credentials are valid, None otherwise.
    Updates last_login_at on successful authentication.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    stmt = select(User).where(User.email == email, User.is_active == True)  # noqa: E712
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None:
        return None

    if not bcrypt.checkpw(
        password.encode("utf-8"), user.password_hash.encode("utf-8")
    ):
        return None

    user.last_login_at = datetime.now(timezone.utc)
    await db.flush()
    return user


async def get_user_by_id(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> User | None:
    """Get user by ID.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    stmt = select(User).where(User.id == user_id, User.is_active == True)  # noqa: E712
    result = await db.execute(stmt)
    return result.scalar_one_or_none()
