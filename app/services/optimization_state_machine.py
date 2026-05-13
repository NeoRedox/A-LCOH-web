# app/services/optimization_state_machine.py
"""Explicit finite-state machine for OptimizationRun and SessionOptimizationRun.

Every status mutation MUST flow through this module. Direct writes to
.status elsewhere are a bug.

# Cyclomatic complexity: per-method documented
# Algorithmic complexity: O(1) per call (one UPDATE)
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import update

from app.db import async_session_factory
from app.models.enums import OptimizationErrorCode, OptimizationState
from app.models.optimization_run import OptimizationRun
from app.models.session_optimization import SessionOptimizationRun

_log = logging.getLogger("app.optimization")


class InvalidTransition(Exception):
    """Raised when a transition violates the state machine contract."""


# Allowed transitions for OptimizationRun (scenario-level, Module 1).
_RUN_EDGES: dict[OptimizationState, frozenset[OptimizationState]] = {
    OptimizationState.created:     frozenset({OptimizationState.validating, OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.validating:  frozenset({OptimizationState.meshing,    OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.meshing:     frozenset({OptimizationState.executing,  OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.executing:   frozenset({OptimizationState.selecting,  OptimizationState.partial, OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.selecting:   frozenset({OptimizationState.promoting,  OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.promoting:   frozenset({OptimizationState.completed,  OptimizationState.failed, OptimizationState.cancelled}),
}

# Session-level (Module 2) edges — includes session-only orchestration states.
_SESSION_EDGES: dict[OptimizationState, frozenset[OptimizationState]] = {
    OptimizationState.created:       frozenset({OptimizationState.validating,    OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.validating:    frozenset({OptimizationState.dispatching,   OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.dispatching:   frozenset({OptimizationState.orchestrating, OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.orchestrating: frozenset({OptimizationState.finalizing,    OptimizationState.partial, OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.finalizing:    frozenset({OptimizationState.completed,     OptimizationState.failed, OptimizationState.cancelled}),
}


class StateMachine:
    """Transition driver for optimization runs.

    # Cyclomatic complexity per method: documented inline.
    """

    async def transition(
        self,
        run_id: uuid.UUID,
        from_state: OptimizationState,
        to_state: OptimizationState,
        extra: dict[str, Any] | None = None,
        is_session_run: bool = False,
    ) -> None:
        """Atomically transition a run from from_state to to_state.

        # Cyclomatic complexity: 4
        # Algorithmic complexity: O(1)
        """
        edges = _SESSION_EDGES if is_session_run else _RUN_EDGES
        allowed = edges.get(from_state, frozenset())
        if to_state not in allowed:
            raise InvalidTransition(
                f"{from_state.value} -> {to_state.value} not allowed"
            )
        model = SessionOptimizationRun if is_session_run else OptimizationRun
        now = datetime.now(timezone.utc)
        values: dict[str, Any] = {
            "status": to_state.value,
            "state_entered_at": now,
        }
        if extra:
            values.update(extra)
        async with async_session_factory() as db:
            result = await db.execute(
                update(model)
                .where(model.id == run_id, model.status == from_state.value)
                .values(**values)
            )
            if result.rowcount == 0:
                raise InvalidTransition(
                    f"Run {run_id} not in state {from_state.value}"
                )
            await db.commit()
        _log.info(
            "[opt] run=%s state: %s → %s (extra=%s)",
            run_id, from_state.value, to_state.value, (extra or {}),
        )

    async def fail(
        self,
        run_id: uuid.UUID,
        from_state: OptimizationState,
        error_code: OptimizationErrorCode,
        details: dict[str, Any] | None = None,
        is_session_run: bool = False,
    ) -> None:
        """Transition to failed and persist error context.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        await self.transition(
            run_id, from_state, OptimizationState.failed,
            extra={
                "error_code": error_code.value,
                "error_details": details or {},
                "completed_at": datetime.now(timezone.utc),
            },
            is_session_run=is_session_run,
        )

    async def cancel(
        self,
        run_id: uuid.UUID,
        from_state: OptimizationState,
        is_session_run: bool = False,
    ) -> None:
        """Transition to cancelled.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        await self.transition(
            run_id, from_state, OptimizationState.cancelled,
            extra={"completed_at": datetime.now(timezone.utc)},
            is_session_run=is_session_run,
        )

    # ------------------------------------------------------------------
    # Synchronous variants for Celery workers.
    #
    # Celery workers are sync. Calling `asyncio.run(self.transition(...))`
    # multiple times inside the same worker triggers the
    # "got Future attached to a different loop" error because the asyncpg
    # pool of the global engine stays bound to the first event loop, which
    # is then closed. These variants use the shared sync engine
    # (_get_sync_session) and avoid asyncio entirely: a transition is just
    # a single UPDATE.
    # ------------------------------------------------------------------

    def transition_sync(
        self,
        run_id: uuid.UUID,
        from_state: OptimizationState,
        to_state: OptimizationState,
        extra: dict[str, Any] | None = None,
        is_session_run: bool = False,
    ) -> None:
        """Synchronous version of `transition` for Celery tasks.

        # Cyclomatic complexity: 4
        # Algorithmic complexity: O(1)
        """
        edges = _SESSION_EDGES if is_session_run else _RUN_EDGES
        allowed = edges.get(from_state, frozenset())
        if to_state not in allowed:
            raise InvalidTransition(
                f"{from_state.value} -> {to_state.value} not allowed"
            )
        model = SessionOptimizationRun if is_session_run else OptimizationRun
        now = datetime.now(timezone.utc)
        values: dict[str, Any] = {
            "status": to_state.value,
            "state_entered_at": now,
        }
        if extra:
            values.update(extra)

        from app.tasks._sync_db import _get_sync_session
        db = _get_sync_session()
        try:
            result = db.execute(
                update(model)
                .where(model.id == run_id, model.status == from_state.value)
                .values(**values)
            )
            if result.rowcount == 0:
                raise InvalidTransition(
                    f"Run {run_id} not in state {from_state.value}"
                )
            db.commit()
        finally:
            db.close()
        _log.info(
            "[opt] run=%s state: %s → %s (extra=%s)",
            run_id, from_state.value, to_state.value, (extra or {}),
        )

    def fail_sync(
        self,
        run_id: uuid.UUID,
        from_state: OptimizationState,
        error_code: OptimizationErrorCode,
        details: dict[str, Any] | None = None,
        is_session_run: bool = False,
    ) -> None:
        """Synchronous version of `fail` for Celery tasks.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        self.transition_sync(
            run_id, from_state, OptimizationState.failed,
            extra={
                "error_code": error_code.value,
                "error_details": details or {},
                "completed_at": datetime.now(timezone.utc),
            },
            is_session_run=is_session_run,
        )

    def cancel_sync(
        self,
        run_id: uuid.UUID,
        from_state: OptimizationState,
        is_session_run: bool = False,
    ) -> None:
        """Synchronous version of `cancel` for Celery tasks.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        self.transition_sync(
            run_id, from_state, OptimizationState.cancelled,
            extra={"completed_at": datetime.now(timezone.utc)},
            is_session_run=is_session_run,
        )
