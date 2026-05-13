# app/tasks/start_optimization.py
"""Celery tasks that drive OptimizationRun through the FSM.

start_scenario_optimization_task: created→validating→meshing→executing (dispatches case tasks)
start_session_optimization_task: created→validating→dispatching→orchestrating (dispatches scenario tasks)

Cases are already created in DB by the router before enqueueing these tasks.

These tasks are fully synchronous: they only need to issue tiny UPDATE
queries and small SELECTs. The previous async implementation called
`asyncio.run(...)` once per task, which shared the module-level async
engine across event loops and triggered "got Future attached to a different
loop" errors after the first task in the worker process.

# Cyclomatic complexity: documented per function
# Algorithmic complexity: O(N) where N = number of cases/scenarios
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.models.enums import OptimizationErrorCode, OptimizationState
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.session_optimization import SessionOptimizationRun
from app.services.optimization_state_machine import InvalidTransition, StateMachine
from app.tasks._sync_db import _get_sync_session
from app.worker import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="start_scenario_optimization_task", bind=True)
def start_scenario_optimization_task(self, run_id: str) -> None:
    """Drive scenario run: created → validating → meshing → executing.

    Cases already exist in DB (created by the router). This task validates,
    acknowledges the meshing state, then dispatches per-case Celery tasks.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(N) where N = number of cases
    """
    from app.tasks.run_optimization_case import run_optimization_case

    run_uuid = uuid.UUID(run_id)
    sm = StateMachine()
    db = _get_sync_session()

    try:
        sm.transition_sync(
            run_uuid, OptimizationState.created, OptimizationState.validating,
        )

        run = db.get(OptimizationRun, run_uuid)
        if run is None:
            logger.error(
                "Run %s not found in start_scenario_optimization_task", run_id,
            )
            return

        sm.transition_sync(
            run_uuid, OptimizationState.validating, OptimizationState.meshing,
        )

        case_ids = [
            str(c.id) for c in db.execute(
                select(OptimizationCase).where(OptimizationCase.run_id == run_uuid)
            ).scalars().all()
        ]

        if not case_ids:
            sm.fail_sync(
                run_uuid, OptimizationState.meshing,
                OptimizationErrorCode.MESH_GENERATION_FAILED,
                {"reason": "No cases found in DB for this run"},
            )
            return

        sm.transition_sync(
            run_uuid, OptimizationState.meshing, OptimizationState.executing,
            extra={"started_at": datetime.now(timezone.utc)},
        )

        for case_id in case_ids:
            run_optimization_case.delay(case_id)

    except InvalidTransition as exc:
        logger.error("FSM transition error for run %s: %s", run_id, exc)
        raise
    except Exception as exc:
        logger.exception("Failed pre-execution for run %s", run_id)
        # Best-effort: fail the run from whatever state it's in, if non-terminal.
        try:
            current = db.get(OptimizationRun, run_uuid)
            if current and not OptimizationState(current.status).is_terminal():
                sm.fail_sync(
                    run_uuid, OptimizationState(current.status),
                    OptimizationErrorCode.INTERNAL_ERROR,
                    {"exc_type": type(exc).__name__, "reason": str(exc)[:500]},
                )
        except Exception:
            logger.exception("Failed to mark run %s as failed after pre-exec error", run_id)
        raise
    finally:
        db.close()


@celery_app.task(name="start_session_optimization_task", bind=True)
def start_session_optimization_task(self, session_run_id: str) -> None:
    """Drive session run: created → validating → dispatching → orchestrating.

    Dispatches per-scenario start tasks. Child OptimizationRun stubs must
    already exist in DB (created by the router).

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(S) where S = number of scenarios
    """
    session_run_uuid = uuid.UUID(session_run_id)
    sm = StateMachine()
    db = _get_sync_session()

    try:
        sm.transition_sync(
            session_run_uuid, OptimizationState.created, OptimizationState.validating,
            is_session_run=True,
        )

        sm.transition_sync(
            session_run_uuid, OptimizationState.validating, OptimizationState.dispatching,
            is_session_run=True,
        )

        run_ids = [
            str(rid) for (rid,) in db.execute(
                select(OptimizationRun.id).where(
                    OptimizationRun.session_run_id == session_run_uuid
                )
            ).all()
        ]

        if not run_ids:
            sm.fail_sync(
                session_run_uuid, OptimizationState.dispatching,
                OptimizationErrorCode.INTERNAL_ERROR,
                {"reason": "No child runs found for session run"},
                is_session_run=True,
            )
            return

        for child_run_id in run_ids:
            start_scenario_optimization_task.delay(child_run_id)

        sm.transition_sync(
            session_run_uuid, OptimizationState.dispatching, OptimizationState.orchestrating,
            is_session_run=True,
        )

    except InvalidTransition as exc:
        logger.error("FSM transition error for session run %s: %s", session_run_id, exc)
        raise
    except Exception as exc:
        logger.exception("Failed pre-execution for session run %s", session_run_id)
        try:
            sr = db.get(SessionOptimizationRun, session_run_uuid)
            if sr and not OptimizationState(sr.status).is_terminal():
                sm.fail_sync(
                    session_run_uuid, OptimizationState(sr.status),
                    OptimizationErrorCode.INTERNAL_ERROR,
                    {"exc_type": type(exc).__name__, "reason": str(exc)[:500]},
                    is_session_run=True,
                )
        except Exception:
            logger.exception(
                "Failed to mark session run %s as failed after pre-exec error",
                session_run_id,
            )
        raise
    finally:
        db.close()
