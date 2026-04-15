"""Structural tests for watchdog D1: orphaned pending case reconciliation.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations


def test_reconcile_helper_exists() -> None:
    """_reconcile_pending_without_task is importable and callable.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks.watchdog import _reconcile_pending_without_task  # noqa: PLC0415

    assert callable(_reconcile_pending_without_task)


def test_orphan_cutoff_constant_is_five() -> None:
    """_ORPHAN_CUTOFF_MIN constant equals 5 minutes.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks.watchdog import _ORPHAN_CUTOFF_MIN  # noqa: PLC0415

    assert _ORPHAN_CUTOFF_MIN == 5
