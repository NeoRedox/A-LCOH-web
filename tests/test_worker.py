"""Tests for Celery worker configuration.

Structural tests only — no live broker or database required.
"""
from __future__ import annotations


def test_celery_app_exists() -> None:
    """Verify the Celery app is importable and correctly named."""
    from app.worker import celery_app

    assert celery_app.main == "lcoh_worker"


def test_run_step_task_registered() -> None:
    """Verify the run_step_task is registered with the expected name."""
    from app.tasks.run_step import run_step_task

    assert run_step_task.name == "run_step_task"
