"""Structural tests for D2: self-calibrating recompute_avg_case_seconds task.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations


def test_recompute_task_exists() -> None:
    """recompute_avg_case_seconds is importable and callable.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.tasks.metrics import recompute_avg_case_seconds  # noqa: PLC0415

    assert callable(recompute_avg_case_seconds)


def test_beat_schedule_includes_recompute() -> None:
    """Celery beat_schedule contains an entry for recompute_avg_case_seconds.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is the number of beat schedule entries
    """
    from app.worker import celery_app  # noqa: PLC0415

    schedule = celery_app.conf.beat_schedule
    task_names = [entry["task"] for entry in schedule.values()]
    assert "recompute_avg_case_seconds" in task_names
