# app/tasks/start_optimization.py
"""Celery tasks that drive OptimizationRun through the FSM.

start_scenario_optimization_task: created→validating→meshing→executing (dispatches case tasks)
start_session_optimization_task: created→validating→dispatching→orchestrating (dispatches scenario tasks)

Cases are already created in DB by the router before enqueueing these tasks.

# Cyclomatic complexity: documented per function
# Algorithmic complexity: O(N) where N = number of cases/scenarios
"""
from __future__ import annotations

import asyncio
import logging
import uuid

from app.worker import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="start_scenario_optimization_task", bind=True)
def start_scenario_optimization_task(self, run_id: str) -> None:
    """Drive scenario run: created → validating → meshing → executing.

    Cases already exist in DB (created by the router). This task validates,
    acknowledges the meshing state, then dispatches per-case Celery tasks.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N = number of cases
    """
    asyncio.run(_drive_scenario_pre_execution(uuid.UUID(run_id)))


async def _drive_scenario_pre_execution(run_id: uuid.UUID) -> None:
    """Async implementation: drives FSM and dispatches case tasks.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(N) where N = number of cases
    """
    from datetime import datetime, timezone

    from sqlalchemy import select

    from app.db import async_session_factory
    from app.models.enums import OptimizationErrorCode, OptimizationState
    from app.models.optimization_run import OptimizationCase, OptimizationRun
    from app.services.optimization_state_machine import InvalidTransition, StateMachine
    from app.tasks.run_optimization_case import run_optimization_case

    sm = StateMachine()
    try:
        # created → validating (defense-in-depth: lightweight check)
        await sm.transition(run_id, OptimizationState.created, OptimizationState.validating)

        # Load run to check config
        async with async_session_factory() as db:
            run = await db.get(OptimizationRun, run_id)
            if run is None:
                logger.error("Run %s not found in _drive_scenario_pre_execution", run_id)
                return

            # validating → meshing (cases already in DB, acknowledge the state)
            await sm.transition(run_id, OptimizationState.validating, OptimizationState.meshing)

            # Load cases
            res = await db.execute(
                select(OptimizationCase).where(OptimizationCase.run_id == run_id)
            )
            cases = list(res.scalars().all())
            case_ids = [str(c.id) for c in cases]

        if not case_ids:
            await sm.fail(
                run_id, OptimizationState.meshing,
                OptimizationErrorCode.MESH_GENERATION_FAILED,
                {"reason": "No cases found in DB for this run"},
            )
            return

        # meshing → executing
        await sm.transition(
            run_id, OptimizationState.meshing, OptimizationState.executing,
            extra={"started_at": datetime.now(timezone.utc)},
        )

        # Dispatch per-case tasks
        for case_id in case_ids:
            run_optimization_case.delay(case_id)

    except InvalidTransition as exc:
        logger.error("FSM transition error for run %s: %s", run_id, exc)
        # Don't re-fail a run that's already failed/cancelled
        raise
    except Exception as exc:
        logger.exception("Failed pre-execution for run %s", run_id)
        # Read current state to fail correctly
        from app.db import async_session_factory
        from app.models.enums import OptimizationErrorCode, OptimizationState
        from app.models.optimization_run import OptimizationRun
        from app.services.optimization_state_machine import StateMachine

        sm2 = StateMachine()
        async with async_session_factory() as db:
            run = await db.get(OptimizationRun, run_id)
            if run and not OptimizationState(run.status).is_terminal():
                await sm2.fail(
                    run_id, OptimizationState(run.status),
                    OptimizationErrorCode.INTERNAL_ERROR,
                    {"exc_type": type(exc).__name__, "reason": str(exc)[:500]},
                )
        raise


@celery_app.task(name="start_session_optimization_task", bind=True)
def start_session_optimization_task(self, session_run_id: str) -> None:
    """Drive session run: created → validating → dispatching → orchestrating.

    Dispatches per-scenario start tasks. Child OptimizationRun stubs must
    already exist in DB (created by the router).

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(S) where S = number of scenarios
    """
    asyncio.run(_drive_session_pre_execution(uuid.UUID(session_run_id)))


async def _drive_session_pre_execution(session_run_id: uuid.UUID) -> None:
    """Async implementation: transitions session FSM and dispatches scenario tasks.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(S) where S = number of scenarios
    """
    from sqlalchemy import select

    from app.db import async_session_factory
    from app.models.enums import OptimizationErrorCode, OptimizationState
    from app.models.optimization_run import OptimizationRun
    from app.services.optimization_state_machine import InvalidTransition, StateMachine

    sm = StateMachine()
    try:
        # created → validating
        await sm.transition(
            session_run_id, OptimizationState.created, OptimizationState.validating,
            is_session_run=True,
        )

        # validating → dispatching
        await sm.transition(
            session_run_id, OptimizationState.validating, OptimizationState.dispatching,
            is_session_run=True,
        )

        # Load child run IDs
        async with async_session_factory() as db:
            res = await db.execute(
                select(OptimizationRun.id).where(
                    OptimizationRun.session_run_id == session_run_id
                )
            )
            run_ids = [str(r[0]) for r in res.fetchall()]

        if not run_ids:
            await sm.fail(
                session_run_id, OptimizationState.dispatching,
                OptimizationErrorCode.INTERNAL_ERROR,
                {"reason": "No child runs found for session run"},
                is_session_run=True,
            )
            return

        # Dispatch per-scenario tasks
        for run_id in run_ids:
            start_scenario_optimization_task.delay(run_id)

        # dispatching → orchestrating
        await sm.transition(
            session_run_id, OptimizationState.dispatching, OptimizationState.orchestrating,
            is_session_run=True,
        )

    except InvalidTransition as exc:
        logger.error("FSM transition error for session run %s: %s", session_run_id, exc)
        raise
    except Exception as exc:
        logger.exception("Failed pre-execution for session run %s", session_run_id)
        from app.db import async_session_factory
        from app.models.enums import OptimizationErrorCode, OptimizationState
        from app.models.session_optimization import SessionOptimizationRun
        from app.services.optimization_state_machine import StateMachine

        sm2 = StateMachine()
        async with async_session_factory() as db:
            sr = await db.get(SessionOptimizationRun, session_run_id)
            if sr and not OptimizationState(sr.status).is_terminal():
                await sm2.fail(
                    session_run_id, OptimizationState(sr.status),
                    OptimizationErrorCode.INTERNAL_ERROR,
                    {"exc_type": type(exc).__name__, "reason": str(exc)[:500]},
                    is_session_run=True,
                )
        raise
