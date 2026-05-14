# tests/test_scenario_start_fsm.py
"""Structural tests for the scenario FSM task path.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import inspect


def test_scenario_start_creates_run_with_created_status():
    """Router must set status='created' not 'running'.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.routers import optimization
    source = inspect.getsource(optimization.start_scenario_optimization)
    # Must use created state, not running
    assert "'created'" in source or '"created"' in source


def test_scenario_start_enqueues_fsm_task():
    """Router must enqueue start_scenario_optimization_task.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.routers import optimization
    source = inspect.getsource(optimization.start_scenario_optimization)
    assert "start_scenario_optimization_task" in source


def test_scenario_fsm_task_drives_to_executing():
    """Task start_scenario_optimization_task must transition through all pre-execution states.

    After the sync rewrite (asyncio cross-loop bug fix) the FSM transitions
    live inline in the Celery task body rather than in a separate
    `_drive_scenario_pre_execution` coroutine.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks import start_optimization
    source = inspect.getsource(start_optimization.start_scenario_optimization_task)
    assert "validating" in source
    assert "meshing" in source
    assert "executing" in source
