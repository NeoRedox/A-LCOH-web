"""Unit tests for billing service."""
from __future__ import annotations

import inspect

from app.services.billing_service import (
    cancel_subscription,
    create_checkout,
    get_user_active_tier,
)


def test_billing_service_functions_are_async() -> None:
    """All billing service functions are async."""
    assert inspect.iscoroutinefunction(create_checkout)
    assert inspect.iscoroutinefunction(get_user_active_tier)
    assert inspect.iscoroutinefunction(cancel_subscription)
