"""EFTDD §3.7 — RBAC: auth dependency boundary tests.

Locks the contract of the two auth gates used everywhere in the app:
 - `get_current_user`: must extract a real user from `request.session`,
   else `AuthRedirectError`. Bad UUID / non-existent user must clear the
   session AND raise.
 - `require_admin`: must reject non-admins with HTTPException(403), pass
   admins through unchanged.

Tests run at the unit level (no HTTP, no event-loop pool surface) so
they live in the default suite, not gated by the `curl` marker.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.dependencies.admin import require_admin
from app.dependencies.auth import AuthRedirectError, get_current_user, get_optional_user
from app.models.user import User


pytestmark = pytest.mark.rbac


def _fake_request(session: dict | None = None) -> SimpleNamespace:
    """Build a minimal Request-like object with a mutable .session dict.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    session_dict = dict(session) if session else {}

    class _SessionProxy(dict):
        """# Cyclomatic complexity: 1"""
        def clear(self):
            super().clear()

    proxy = _SessionProxy(session_dict)
    return SimpleNamespace(session=proxy)


# ---------------------------------------------------------------------------
# get_current_user
# ---------------------------------------------------------------------------

async def test_get_current_user_no_session_raises_auth_redirect() -> None:
    """No `user_id` in session → AuthRedirectError. Locks the redirect
    semantics: anonymous → login screen, never 500.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    request = _fake_request(session={})
    db = MagicMock()
    with pytest.raises(AuthRedirectError):
        await get_current_user(request=request, db=db)


async def test_get_current_user_invalid_uuid_clears_session_and_raises() -> None:
    """Garbage UUID in session → session.clear() called + AuthRedirectError.
    Guards against a hostile / stale session payload silently leaking
    through to downstream queries.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    request = _fake_request(session={"user_id": "not-a-uuid"})
    db = MagicMock()
    with pytest.raises(AuthRedirectError):
        await get_current_user(request=request, db=db)
    assert "user_id" not in request.session


async def test_get_current_user_nonexistent_user_clears_session_and_raises(monkeypatch) -> None:
    """Valid UUID but user not in DB → session.clear() + AuthRedirectError.
    Critical: a deleted user must NOT carry a usable session forward.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    request = _fake_request(session={"user_id": str(uuid.uuid4())})
    db = MagicMock()
    monkeypatch.setattr(
        "app.dependencies.auth.get_user_by_id",
        AsyncMock(return_value=None),
    )
    with pytest.raises(AuthRedirectError):
        await get_current_user(request=request, db=db)
    assert "user_id" not in request.session


async def test_get_current_user_valid_session_returns_user(monkeypatch) -> None:
    """Happy path: valid uuid + user exists → returns the User. Locks
    the success-path return type.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    user_id = uuid.uuid4()
    fake_user = User(id=user_id, email="x@y.z", password_hash="h", is_active=True)
    request = _fake_request(session={"user_id": str(user_id)})
    db = MagicMock()
    monkeypatch.setattr(
        "app.dependencies.auth.get_user_by_id",
        AsyncMock(return_value=fake_user),
    )
    result = await get_current_user(request=request, db=db)
    assert result is fake_user


# ---------------------------------------------------------------------------
# get_optional_user
# ---------------------------------------------------------------------------

async def test_get_optional_user_no_session_returns_none() -> None:
    """Anonymous request → None, never raises. Locks the non-raising
    contract used by mixed public/private endpoints.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    request = _fake_request(session={})
    db = MagicMock()
    assert await get_optional_user(request=request, db=db) is None


async def test_get_optional_user_invalid_uuid_returns_none() -> None:
    """Bad UUID → None (no exception). Differs from `get_current_user`
    which raises and clears the session.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    request = _fake_request(session={"user_id": "garbage"})
    db = MagicMock()
    assert await get_optional_user(request=request, db=db) is None


# ---------------------------------------------------------------------------
# require_admin
# ---------------------------------------------------------------------------

async def test_require_admin_passes_admin_through() -> None:
    """Admin user is returned unchanged. Locks the pass-through contract
    so downstream code can rely on receiving a real User instance.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    admin = User(id=uuid.uuid4(), email="a@a.a", password_hash="h", is_active=True, is_admin=True)
    result = await require_admin(user=admin)
    assert result is admin


async def test_require_admin_rejects_non_admin_with_403() -> None:
    """Authenticated non-admin gets HTTPException(403) with the canonical
    message. Locks the status code so any future change is intentional
    (302 vs 403 changes the UX contract).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    regular = User(id=uuid.uuid4(), email="b@b.b", password_hash="h", is_active=True, is_admin=False)
    with pytest.raises(HTTPException) as excinfo:
        await require_admin(user=regular)
    assert excinfo.value.status_code == 403
    assert "Admin" in str(excinfo.value.detail)
