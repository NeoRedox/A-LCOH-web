"""Tests for CRUD services.

Validates function signatures and module structure.
Integration tests (with live DB) will run inside Docker container.
"""
from __future__ import annotations

import inspect

from app.services import scenario_service, step_service


def test_scenario_service_has_required_functions() -> None:
    """Verify all required async functions exist in scenario_service.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(R) where R is the number of required functions
    """
    required = [
        "create_scenario",
        "get_scenario",
        "list_user_scenarios",
        "create_session",
        "list_user_sessions",
    ]
    for fn_name in required:
        fn = getattr(scenario_service, fn_name)
        assert callable(fn)
        assert inspect.iscoroutinefunction(fn)


def test_step_service_has_required_functions() -> None:
    """Verify all required async functions exist in step_service.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(R) where R is the number of required functions
    """
    required = [
        "get_step",
        "save_input_draft",
        "update_step_status",
        "commit_step",
        "invalidate_subsequent_steps",
    ]
    for fn_name in required:
        fn = getattr(step_service, fn_name)
        assert callable(fn)
        assert inspect.iscoroutinefunction(fn)


def test_create_scenario_signature() -> None:
    """Validate create_scenario accepts the expected parameters.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    sig = inspect.signature(scenario_service.create_scenario)
    params = list(sig.parameters.keys())
    assert "db" in params
    assert "user_id" in params
    assert "session_id" in params


def test_get_scenario_signature() -> None:
    """Validate get_scenario accepts the expected parameters.

    Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    sig = inspect.signature(scenario_service.get_scenario)
    params = list(sig.parameters.keys())
    assert "db" in params
    assert "scenario_id" in params


def test_list_user_scenarios_signature() -> None:
    """Validate list_user_scenarios accepts the expected parameters.

    Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    sig = inspect.signature(scenario_service.list_user_scenarios)
    params = list(sig.parameters.keys())
    assert "db" in params
    assert "user_id" in params
    assert "session_id" in params


def test_create_session_signature() -> None:
    """Validate create_session accepts the expected parameters.

    Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    sig = inspect.signature(scenario_service.create_session)
    params = list(sig.parameters.keys())
    assert "db" in params
    assert "user_id" in params
    assert "name" in params


def test_list_user_sessions_signature() -> None:
    """Validate list_user_sessions accepts the expected parameters.

    Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    sig = inspect.signature(scenario_service.list_user_sessions)
    params = list(sig.parameters.keys())
    assert "db" in params
    assert "user_id" in params


def test_get_step_signature() -> None:
    """Validate get_step accepts the expected parameters.

    Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    sig = inspect.signature(step_service.get_step)
    params = list(sig.parameters.keys())
    assert "db" in params
    assert "scenario_id" in params
    assert "step_number" in params


def test_save_input_draft_signature() -> None:
    """Validate save_input_draft accepts the expected parameters.

    Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    sig = inspect.signature(step_service.save_input_draft)
    params = list(sig.parameters.keys())
    assert "db" in params
    assert "scenario_id" in params
    assert "step_number" in params
    assert "input_draft" in params


def test_update_step_status_signature() -> None:
    """Validate update_step_status accepts the expected parameters.

    Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    sig = inspect.signature(step_service.update_step_status)
    params = list(sig.parameters.keys())
    assert "db" in params
    assert "scenario_id" in params
    assert "step_number" in params
    assert "status" in params
    assert "kwargs" in params


def test_commit_step_signature() -> None:
    """Validate commit_step accepts the expected parameters.

    Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    sig = inspect.signature(step_service.commit_step)
    params = list(sig.parameters.keys())
    assert "db" in params
    assert "scenario_id" in params
    assert "step_number" in params


def test_invalidate_subsequent_steps_signature() -> None:
    """Validate invalidate_subsequent_steps accepts the expected parameters.

    Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    sig = inspect.signature(step_service.invalidate_subsequent_steps)
    params = list(sig.parameters.keys())
    assert "db" in params
    assert "scenario_id" in params
    assert "from_step" in params
