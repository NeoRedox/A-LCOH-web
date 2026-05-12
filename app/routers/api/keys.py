"""/api/v1/keys — create/list/revoke (session auth).

Uses session auth because the user creates keys from the web UI;
authenticating with a key to create a key is a bootstrap problem.

# Cyclomatic complexity: see per-function annotations
# Algorithmic complexity: O(N) for list (N = keys per user)
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.schemas.api_v1.responses import (
    ApiKeyCreatedResponse,
    ApiKeyResponse,
)
from app.services import api_key_service

router = APIRouter(tags=["api-keys"])


class _CreateKeyPayload(BaseModel):
    name: str
    expires_at: Optional[datetime] = None


@router.post(
    "/keys",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiKeyCreatedResponse,
)
async def create_key(
    payload: _CreateKeyPayload = Body(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApiKeyCreatedResponse:
    """Generate a new key. Returns the full token EXACTLY ONCE.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    rec, token = await api_key_service.create_api_key(
        db,
        user_id=user.id,
        name=payload.name,
        expires_at=payload.expires_at,
    )
    await db.commit()
    return ApiKeyCreatedResponse(
        id=rec.id,
        name=rec.name,
        key_prefix=rec.key_prefix,
        created_at=rec.created_at,
        last_used_at=rec.last_used_at,
        expires_at=rec.expires_at,
        token=token,
    )


@router.get("/keys", response_model=list[ApiKeyResponse])
async def list_keys(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ApiKeyResponse]:
    """List current user's ACTIVE (non-revoked) keys.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N)
    """
    rows = await api_key_service.list_user_api_keys(db, user_id=user.id)
    return [
        ApiKeyResponse(
            id=r.id,
            name=r.name,
            key_prefix=r.key_prefix,
            created_at=r.created_at,
            last_used_at=r.last_used_at,
            expires_at=r.expires_at,
        )
        for r in rows
        if r.revoked_at is None
    ]


@router.delete(
    "/keys/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
async def revoke_key(
    key_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Revoke a key. 404 if key doesn't belong to user.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    ok = await api_key_service.revoke_api_key(
        db, key_id=key_id, user_id=user.id,
    )
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Key not found")
    await db.commit()
