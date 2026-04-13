"""Tests for auth module structure."""
from __future__ import annotations

import inspect


def test_auth_service_functions() -> None:
    """Verify auth service exposes expected async functions.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.services.auth_service import (
        authenticate_user,
        get_user_by_id,
        register_user,
    )

    assert inspect.iscoroutinefunction(register_user)
    assert inspect.iscoroutinefunction(authenticate_user)
    assert inspect.iscoroutinefunction(get_user_by_id)


def test_auth_dependency_functions() -> None:
    """Verify auth dependencies expose expected async functions.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.dependencies.auth import get_current_user, get_optional_user

    assert inspect.iscoroutinefunction(get_current_user)
    assert inspect.iscoroutinefunction(get_optional_user)


def test_auth_redirect_error_exists() -> None:
    """Verify AuthRedirectError exception class exists for login redirects.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.dependencies.auth import AuthRedirectError

    assert issubclass(AuthRedirectError, Exception)


def test_auth_router_exists() -> None:
    """Verify auth router declares expected routes.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.routers.auth import router

    route_paths = [r.path for r in router.routes]
    assert "/auth/login" in route_paths
    assert "/auth/signup" in route_paths
    assert "/auth/logout" in route_paths
