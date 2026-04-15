"""Unit tests for require_tier dependency factory.

Structural tests are preserved; behavioral tests added below.
"""
from __future__ import annotations

import inspect
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.dependencies.billing import InsufficientTierError, require_tier


# ---------------------------------------------------------------------------
# Structural tests (preserved)
# ---------------------------------------------------------------------------


def test_require_tier_returns_callable() -> None:
    """require_tier('pro') returns a callable dependency."""
    dep = require_tier("pro")
    assert callable(dep)


def test_insufficient_tier_error_is_exception() -> None:
    """InsufficientTierError is an Exception subclass."""
    assert issubclass(InsufficientTierError, Exception)


def test_insufficient_tier_error_stores_slug() -> None:
    """InsufficientTierError stores the required slug."""
    exc = InsufficientTierError("pro")
    assert exc.required_slug == "pro"


def test_require_tier_dependency_is_async() -> None:
    """The dependency function returned by require_tier is async."""
    dep = require_tier("pro")
    assert inspect.iscoroutinefunction(dep)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_db(required_tier_mock, user_tier_mock) -> AsyncMock:
    """Build a db mock whose execute() returns results for tier queries.

    The dependency calls db.execute() once (for the required tier slug).
    Then it calls get_user_active_tier(db, user.id) which calls db.execute()
    a second time internally.

    We mock get_user_active_tier at the module level instead of stacking db
    results, so db.execute only needs to handle the required-tier lookup.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = required_tier_mock
    db.execute.return_value = result
    return db


def _make_user() -> MagicMock:
    """Return a minimal User mock with is_admin=False.

    Explicitly set is_admin=False so the admin bypass in require_tier does
    not short-circuit tier enforcement tests.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    user = MagicMock()
    user.id = uuid.uuid4()
    user.is_admin = False
    return user


# ---------------------------------------------------------------------------
# Behavioral tests
# ---------------------------------------------------------------------------


async def test_require_tier_passes_when_user_rank_meets_minimum() -> None:
    """require_tier returns the user when user_rank >= required_tier.rank."""
    required_tier = MagicMock()
    required_tier.rank = 2

    user_tier = MagicMock()
    user_tier.rank = 3  # user exceeds required rank

    user = _make_user()
    db = _make_db(required_tier_mock=required_tier, user_tier_mock=user_tier)

    dependency = require_tier("pro")

    request = MagicMock()
    request.state.is_simulating = False  # prevent admin-simulation path

    with patch(
        "app.dependencies.billing.get_user_active_tier",
        new=AsyncMock(return_value=user_tier),
    ):
        result = await dependency(request=request, db=db, user=user)

    assert result is user


async def test_require_tier_raises_when_user_rank_below_minimum() -> None:
    """require_tier raises InsufficientTierError when user_rank < required_tier.rank."""
    required_tier = MagicMock()
    required_tier.rank = 5

    user_tier = MagicMock()
    user_tier.rank = 1  # user rank is too low

    user = _make_user()
    db = _make_db(required_tier_mock=required_tier, user_tier_mock=user_tier)

    dependency = require_tier("enterprise")

    request = MagicMock()
    request.state.is_simulating = False  # prevent admin-simulation path

    with patch(
        "app.dependencies.billing.get_user_active_tier",
        new=AsyncMock(return_value=user_tier),
    ):
        with pytest.raises(InsufficientTierError) as exc_info:
            await dependency(request=request, db=db, user=user)

    assert exc_info.value.required_slug == "enterprise"


async def test_require_tier_fails_open_when_slug_not_in_db() -> None:
    """require_tier returns the user (fails open) when required tier slug not found."""
    # db.execute returns no tier for unknown slug
    db = _make_db(required_tier_mock=None, user_tier_mock=None)

    user = _make_user()
    dependency = require_tier("nonexistent_slug")

    # get_user_active_tier should NOT be called when required tier is missing
    with patch(
        "app.dependencies.billing.get_user_active_tier",
        new=AsyncMock(side_effect=AssertionError("should not be called")),
    ):
        result = await dependency(request=MagicMock(), db=db, user=user)

    assert result is user
