"""Unit tests for require_tier dependency."""
from __future__ import annotations

import inspect

from app.dependencies.billing import InsufficientTierError, require_tier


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
