# tests/test_watchdog_per_state_timeouts.py
"""Structural tests for per-state watchdog timeout checks.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import inspect


def test_watchdog_has_per_state_timeouts():
    """watchdog.py must reference per-state timeouts.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks import watchdog
    source = inspect.getsource(watchdog)
    assert "state_entered_at" in source
    assert "STATE_TIMEOUT" in source or "STATE_TIMEOUT" in source.upper()


def test_watchdog_timeout_settings_exist():
    """Settings must include opt_timeout_* fields.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.config import get_settings
    settings = get_settings()
    assert hasattr(settings, "opt_timeout_validating_s")
    assert hasattr(settings, "opt_timeout_executing_s")
    assert settings.opt_timeout_executing_s == 900  # 15 min default
    assert settings.opt_timeout_validating_s == 30


def test_watchdog_covers_new_fsm_states():
    """watchdog.py must check runs in new FSM states (validating, meshing, etc).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks import watchdog
    source = inspect.getsource(watchdog)
    assert "validating" in source
    assert "meshing" in source
    assert "executing" in source
