"""Job tracking service.

STATUS: NOT CURRENTLY USED (2026-03-10)
No code path creates or queries Job records. Step execution runs
synchronously via asyncio.to_thread() in wizard.py. Preserved for
future Celery worker migration.

Provides CRUD helpers for the ``jobs`` table, used to track
Celery task execution state alongside the web application.

Cyclomatic complexity: create_job = 1, update_job_status = 3
Algorithmic complexity: Included below each function.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import Job


async def create_job(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    step_id: uuid.UUID,
    job_type: str,
    celery_task_id: str | None = None,
) -> Job:
    """Create a job record.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)

    Args:
        db: Async database session.
        scenario_id: Parent scenario UUID.
        step_id: Associated step UUID.
        job_type: Free-form job type label (e.g. ``"run_step"``).
        celery_task_id: Optional Celery task ID for correlation.

    Returns:
        The newly created Job instance (flushed, not yet committed).
    """
    job = Job(
        scenario_id=scenario_id,
        step_id=step_id,
        job_type=job_type,
        celery_task_id=celery_task_id,
    )
    db.add(job)
    await db.flush()
    return job


async def update_job_status(
    db: AsyncSession,
    job_id: uuid.UUID,
    status: str,
    error_message: str | None = None,
    runtime_seconds: int | None = None,
) -> Job | None:
    """Update job status and optional metadata fields.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)

    Args:
        db: Async database session.
        job_id: UUID of the job to update.
        status: New status string (``"running"``, ``"succeeded"``,
            ``"failed"``, ``"canceled"``).
        error_message: Optional error description on failure.
        runtime_seconds: Optional total runtime in seconds.

    Returns:
        The updated Job, or None if not found.
    """
    stmt = select(Job).where(Job.id == job_id)
    result = await db.execute(stmt)
    job: Job | None = result.scalar_one_or_none()
    if job is None:
        return None

    job.status = status
    if status == "running":
        job.started_at = datetime.now(timezone.utc)
        job.attempts += 1
    elif status in ("succeeded", "failed", "canceled"):
        job.ended_at = datetime.now(timezone.utc)

    if error_message is not None:
        job.error_message = error_message
    if runtime_seconds is not None:
        job.runtime_seconds = runtime_seconds

    await db.flush()
    return job
