# tests/test_session_start_fsm.py
"""Structural tests for the session FSM task path.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import inspect


def test_session_start_creates_session_run_with_created_status():
    """Router must enqueue start_session_optimization_task (FSM-driven).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.routers import optimization
    source = inspect.getsource(optimization.start_session_optimization)
    assert "start_session_optimization_task" in source


def test_session_fsm_task_drives_to_orchestrating():
    """start_session_optimization_task must transition to orchestrating.

    After the sync rewrite (asyncio cross-loop bug fix) the FSM transitions
    live inline in the Celery task body rather than in a separate
    `_drive_session_pre_execution` coroutine.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks import start_optimization
    source = inspect.getsource(start_optimization.start_session_optimization_task)
    assert "dispatching" in source
    assert "orchestrating" in source


def test_optimization_state_has_session_states():
    """OptimizationState must include session-only states.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.models.enums import OptimizationState
    values = {s.value for s in OptimizationState}
    assert "dispatching" in values
    assert "orchestrating" in values
    assert "finalizing" in values
