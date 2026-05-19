"""Unit + structural tests for progress-aware 'executing' watchdog.

Why: incident 2026-05-18 — run with 308/308 cases completed was killed by a
hard 900 s wallclock timeout 23 s before its finalize callback fired. The
old logic could not distinguish "stuck" from "long but progressing". The
new logic uses `_executing_has_stalled` to decide based on the most recent
case start/completion timestamp.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone


def test_long_running_with_recent_activity_is_not_stalled() -> None:
    """A run executing for an hour but with a case completed 30 s ago is healthy.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks.watchdog import _executing_has_stalled

    now = datetime(2026, 5, 18, 14, 0, 0, tzinfo=timezone.utc)
    state_entered_at = now - timedelta(hours=1)
    last_case_activity_at = now - timedelta(seconds=30)

    assert _executing_has_stalled(
        state_entered_at=state_entered_at,
        last_case_activity_at=last_case_activity_at,
        now=now,
        idle_timeout_s=300,
    ) is False


def test_truly_idle_run_is_stalled() -> None:
    """A run with no case activity for more than idle_timeout_s is stalled.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks.watchdog import _executing_has_stalled

    now = datetime(2026, 5, 18, 14, 0, 0, tzinfo=timezone.utc)
    state_entered_at = now - timedelta(minutes=20)
    last_case_activity_at = now - timedelta(minutes=10)

    assert _executing_has_stalled(
        state_entered_at=state_entered_at,
        last_case_activity_at=last_case_activity_at,
        now=now,
        idle_timeout_s=300,
    ) is True


def test_no_case_activity_yet_uses_state_entered_at() -> None:
    """Before any case has started, the clock counts from state_entered_at.

    A brand-new 'executing' run with no cases yet must be tolerated up to
    idle_timeout_s.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks.watchdog import _executing_has_stalled

    now = datetime(2026, 5, 18, 14, 0, 0, tzinfo=timezone.utc)
    state_entered_at_recent = now - timedelta(seconds=120)
    state_entered_at_old = now - timedelta(minutes=10)

    assert _executing_has_stalled(
        state_entered_at=state_entered_at_recent,
        last_case_activity_at=None,
        now=now,
        idle_timeout_s=300,
    ) is False

    assert _executing_has_stalled(
        state_entered_at=state_entered_at_old,
        last_case_activity_at=None,
        now=now,
        idle_timeout_s=300,
    ) is True


def test_watchdog_source_uses_progress_helpers() -> None:
    """Structural guard: _timeout_fsm_state_runs must consult progress helpers.

    Prevents accidental revert to the old hard wallclock-only logic.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks import watchdog
    src = inspect.getsource(watchdog._timeout_fsm_state_runs)
    assert "_executing_has_stalled" in src
    assert "_max_case_activity_at" in src
    assert 'state_str == "executing"' in src


def test_settings_has_executing_idle_timeout() -> None:
    """Config exposes opt_executing_idle_timeout_s with a sensible default.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.config import get_settings
    settings = get_settings()
    assert hasattr(settings, "opt_executing_idle_timeout_s")
    assert settings.opt_executing_idle_timeout_s == 300
