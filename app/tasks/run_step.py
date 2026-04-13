"""Celery task for executing simulation steps.

STATUS: NOT CURRENTLY USED (2026-03-10)
Step execution currently runs synchronously in the web process via
asyncio.to_thread() in app/routers/wizard.py:run_step().
This Celery-based approach is preserved for future migration to
async worker execution when step runtimes exceed web request timeouts.

Celery workers use synchronous SQLAlchemy (not async) since Celery
does not natively support asyncio event loops.

Cyclomatic complexity: run_step_task = 5
Algorithmic complexity: O(N) where N is the number of steps in the scenario
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session as SASession, sessionmaker

from app.config import get_settings
from app.engine.executor import StepExecutor
from app.models.scenario_step import ScenarioStep
from app.worker import celery_app

logger = logging.getLogger(__name__)

_settings = get_settings()

# Celery workers use synchronous SQLAlchemy — derive sync URL from async one.
_sync_url: str = _settings.database_url.replace(
    "postgresql+asyncpg", "postgresql+psycopg2"
)

# Lazy-initialised engine and session factory.  Created on first use so
# that importing this module does not require psycopg2 at import time
# (the web container only needs asyncpg).
_sync_engine = None
_SyncSession: sessionmaker[SASession] | None = None


def _get_sync_session() -> SASession:
    """Return a new synchronous DB session, lazily creating the engine.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    global _sync_engine, _SyncSession
    if _SyncSession is None:
        _sync_engine = create_engine(_sync_url)
        _SyncSession = sessionmaker(bind=_sync_engine)
    return _SyncSession()


@celery_app.task(bind=True, name="run_step_task", max_retries=3, default_retry_delay=10)
def run_step_task(self, scenario_id: str, step_number: int) -> dict:  # type: ignore[type-arg]
    """Execute a simulation step in a Celery worker.

    Cyclomatic complexity: 6
    Algorithmic complexity: O(N) where N is the number of steps in the scenario

    Args:
        scenario_id: UUID string of the scenario.
        step_number: Which step to execute (1-6).

    Returns:
        Dict with status and output_summary.

    Raises:
        Exception: Re-raised after persisting the error to the DB.
    """
    scenario_uuid: uuid.UUID = uuid.UUID(scenario_id)
    db: SASession = _get_sync_session()

    try:
        # Mark step as running
        step: ScenarioStep = db.execute(
            select(ScenarioStep).where(
                ScenarioStep.scenario_id == scenario_uuid,
                ScenarioStep.step_number == step_number,
            )
        ).scalar_one()

        step.status = "running"
        step.started_at = datetime.now(timezone.utc)
        db.commit()

        # Collect committed inputs from prior steps
        all_steps: list[ScenarioStep] = list(
            db.execute(
                select(ScenarioStep).where(
                    ScenarioStep.scenario_id == scenario_uuid,
                )
            ).scalars().all()
        )

        inputs_by_step: dict[int, dict] = {}  # type: ignore[type-arg]
        for s in all_steps:
            if s.step_number < step_number and s.committed_at is not None:
                inputs_by_step[s.step_number] = s.input_snapshot or {}
        inputs_by_step[step_number] = step.input_draft or {}

        # Execute the engine
        executor = StepExecutor(engine_base_path=_settings.engine_base_path)
        result = executor.run_step(step_number, inputs_by_step)
        output_summary: dict = result.output_summary  # type: ignore[type-arg]

        # Persist success
        step.status = "ready_to_commit"
        step.output_summary = output_summary
        step.ended_at = datetime.now(timezone.utc)
        db.commit()

        return {"status": "success", "output_summary": output_summary}

    except Exception as exc:
        logger.exception(
            "Step %d failed for scenario %s", step_number, scenario_id
        )
        db.rollback()

        # Retry transient errors with exponential backoff
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=10 * (self.request.retries + 1))

        # Final failure — persist error state
        step_err: ScenarioStep = db.execute(
            select(ScenarioStep).where(
                ScenarioStep.scenario_id == scenario_uuid,
                ScenarioStep.step_number == step_number,
            )
        ).scalar_one()
        step_err.status = "error"
        step_err.error_message = str(exc)
        step_err.ended_at = datetime.now(timezone.utc)
        db.commit()
        raise
    finally:
        db.close()
