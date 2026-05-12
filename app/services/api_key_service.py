"""API key service — generate, hash, verify, revoke, list.

Tokens are 256 bits of entropy encoded as 64 hex chars, prefixed with
``alcoh_``.  Only ``sha256(token)`` is persisted.  The full token is
returned to the caller exactly once at creation.

# Cyclomatic complexity: see per-function annotations
# Algorithmic complexity: each DB call O(1) (indexed)
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.api_key import ApiKey

_TOKEN_PREFIX = "alcoh_"
_TOKEN_BYTES = 32  # → 64 hex chars


def _hash(token: str) -> str:
    """SHA-256 hex of the full token (including the ``alcoh_`` prefix).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(L)
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def create_api_key(
    db: AsyncSession, *, user_id: uuid.UUID, name: str,
    expires_at: Optional[datetime],
) -> tuple[ApiKey, str]:
    """Generate a new key, persist the hash, return (record, full_token).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    raw = secrets.token_hex(_TOKEN_BYTES)
    token = f"{_TOKEN_PREFIX}{raw}"
    rec = ApiKey(
        user_id=user_id,
        name=name,
        key_prefix=raw[:8],
        key_hash=_hash(token),
        expires_at=expires_at,
    )
    db.add(rec)
    await db.flush()
    return rec, token


async def verify_token(
    db: AsyncSession, token: str,
) -> Optional[ApiKey]:
    """Return the ApiKey row if token is valid, active, and not expired.

    Returns ``None`` for: empty/missing token, wrong prefix, unknown hash,
    revoked key, or expired key. Callers cannot distinguish the reason —
    this is intentional to avoid leaking auth state.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    if not token or not token.startswith(_TOKEN_PREFIX):
        return None
    now = datetime.now(timezone.utc)
    stmt = (
        select(ApiKey)
        .where(ApiKey.key_hash == _hash(token))
        .where(ApiKey.revoked_at.is_(None))
    )
    rec = (await db.execute(stmt)).scalar_one_or_none()
    if rec is None:
        return None
    if rec.expires_at is not None and rec.expires_at <= now:
        return None
    return rec


async def revoke_api_key(
    db: AsyncSession, *, key_id: uuid.UUID, user_id: uuid.UUID,
) -> bool:
    """Set ``revoked_at = now()`` on a key owned by user_id.
    Returns True if a row was actually updated.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    stmt = (
        update(ApiKey)
        .where(ApiKey.id == key_id, ApiKey.user_id == user_id,
               ApiKey.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
        .returning(ApiKey.id)
    )
    result = await db.execute(stmt)
    return result.first() is not None


async def list_user_api_keys(
    db: AsyncSession, *, user_id: uuid.UUID,
) -> list[ApiKey]:
    """All keys for user, newest first.  Includes revoked and expired
    rows; callers filter as needed (the UI hides revoked).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N)
    """
    stmt = (
        select(ApiKey)
        .where(ApiKey.user_id == user_id)
        .order_by(ApiKey.created_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def touch_last_used(db: AsyncSession, *, key_id: uuid.UUID) -> None:
    """Fire-and-forget update of ``last_used_at``.

    This function commits its own transaction. It is intended to be called
    from the API auth dependency where there is no surrounding business
    transaction to interfere with. Do NOT call from inside another
    transaction — your pending writes would be committed prematurely.

    Never raises: any DB error is swallowed and rolled back so the request
    path remains unaffected.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    try:
        await db.execute(
            update(ApiKey).where(ApiKey.id == key_id)
            .values(last_used_at=datetime.now(timezone.utc))
        )
        await db.commit()
    except Exception:
        await db.rollback()
