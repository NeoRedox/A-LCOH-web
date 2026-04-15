# tests/test_finalize_fsm.py
"""Structural tests that finalize_optimization uses FSM transitions.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import inspect


def test_finalize_task_uses_sm_transitions():
    """finalize_optimization_run must import and use StateMachine.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks import finalize_optimization
    source = inspect.getsource(finalize_optimization)
    assert "StateMachine" in source
    assert "selecting" in source
    assert "promoting" in source


def test_finalize_handles_executing_state():
    """finalize_optimization_run must gate on executing state (new FSM name for running).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks import finalize_optimization
    source = inspect.getsource(finalize_optimization)
    assert "executing" in source
