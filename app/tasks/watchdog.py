"""Celery Beat periodic task: detect and recover stuck optimization runs.

Handles four legacy failure modes:
  1. Crashed before mesh generation  → total_cases=0 after 10 min
  2. Finalize task silently dropped  → all cases done, status still 'running'
  3. Worker died mid-run             → started > 60 min ago, cases still pending
  4. Cases orphaned pending          → run started > 5 min ago, cases never dispatched

Session-level mirrors of modes 2–3 are also covered.

Additionally handles FSM-state per-state timeouts (mode 5):
  5. Run or session run stuck in a specific FSM state longer than its
     configured timeout → marked STATE_TIMEOUT via StateMachine.fail().

Cyclomatic complexity: watchdog_stuck_runs=8
Algorithmic complexity: O(R) where R is the number of active optimization runs
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session as SASession

from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.session_optimization import SessionOptimizationRun
from app.tasks._sync_db import _get_sync_session
from app.worker import celery_app

logger = logging.getLogger(__name__)

# Timeouts for each failure mode
_NO_CASES_TIMEOUT_MIN: int = 10
_RUN_TIMEOUT_MIN: int = 60
_SESSION_TIMEOUT_MIN: int = 90
_ORPHAN_CUTOFF_MIN: int = 5


@celery_app.task(name="watchdog_stuck_runs")
def watchdog_stuck_runs() -> None:
    """Scan for stuck optimization runs and recover or fail them.

    Cyclomatic complexity: 8
    Algorithmic complexity: O(R) where R is number of active runs
    """
    db = _get_sync_session()
    try:
        now = datetime.now(timezone.utc)
        no_cases_cutoff = now - timedelta(minutes=_NO_CASES_TIMEOUT_MIN)
        run_cutoff = now - timedelta(minutes=_RUN_TIMEOUT_MIN)
        session_cutoff = now - timedelta(minutes=_SESSION_TIMEOUT_MIN)
        orphan_cutoff = now - timedelta(minutes=_ORPHAN_CUTOFF_MIN)

        _timeout_fsm_state_runs(db, now)
        _timeout_fsm_state_session_runs(db, now)
        _recover_zero_case_runs(db, now, no_cases_cutoff)
        _recover_completable_runs(db)
        _timeout_stalled_runs(db, now, run_cutoff)
        _recover_completable_session_runs(db)
        _timeout_stalled_session_runs(db, now, session_cutoff)
        _reconcile_pending_without_task(db, orphan_cutoff)

    except Exception:
        logger.exception("Watchdog task encountered an unhandled exception")
        db.rollback()
    finally:
        db.close()


def _timeout_fsm_state_runs(db: SASession, now: datetime) -> None:
    """Mark OptimizationRun rows that exceeded their per-state FSM timeout.

    Uses state_entered_at column added by the guardrails migration.
    Falls back gracefully for rows where state_entered_at is NULL.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(R)
    """
    import asyncio

    from app.config import get_settings
    from app.models.enums import OptimizationErrorCode, OptimizationState
    from app.services.optimization_state_machine import StateMachine

    settings = get_settings()
    STATE_TIMEOUTS: dict[str, int] = {
        "validating": settings.opt_timeout_validating_s,
        "meshing":    settings.opt_timeout_meshing_s,
        "executing":  settings.opt_timeout_executing_s,
        "selecting":  settings.opt_timeout_selecting_s,
        "promoting":  settings.opt_timeout_promoting_s,
    }

    sm = StateMachine()

    for state_str, timeout_s in STATE_TIMEOUTS.items():
        cutoff = now - timedelta(seconds=timeout_s)
        stuck = db.execute(
            select(OptimizationRun).where(
                OptimizationRun.status == state_str,
                OptimizationRun.state_entered_at.isnot(None),
                OptimizationRun.state_entered_at < cutoff,
            )
        ).scalars().all()

        for run in stuck:
            logger.warning(
                "Watchdog: run %s stuck in state '%s' for > %ds — marking STATE_TIMEOUT",
                run.id, state_str, timeout_s,
            )
            try:
                asyncio.run(sm.fail(
                    run.id,
                    from_state=OptimizationState(state_str),
                    error_code=OptimizationErrorCode.STATE_TIMEOUT,
                    details={"state": state_str, "timeout_seconds": timeout_s},
                ))
            except Exception:
                logger.exception("Failed to fail run %s via SM", run.id)


def _timeout_fsm_state_session_runs(db: SASession, now: datetime) -> None:
    """Mark SessionOptimizationRun rows that exceeded their per-state FSM timeout.

    Uses state_entered_at column added by the guardrails migration.
    Falls back gracefully for rows where state_entered_at is NULL.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(S)
    """
    import asyncio

    from app.config import get_settings
    from app.models.enums import OptimizationErrorCode, OptimizationState
    from app.services.optimization_state_machine import StateMachine

    settings = get_settings()
    STATE_TIMEOUTS: dict[str, int] = {
        "dispatching":   settings.opt_timeout_dispatching_s,
        "orchestrating": settings.opt_timeout_orchestrating_s,
        "finalizing":    settings.opt_timeout_finalizing_s,
    }

    sm = StateMachine()

    for state_str, timeout_s in STATE_TIMEOUTS.items():
        cutoff = now - timedelta(seconds=timeout_s)
        stuck = db.execute(
            select(SessionOptimizationRun).where(
                SessionOptimizationRun.status == state_str,
                SessionOptimizationRun.state_entered_at.isnot(None),
                SessionOptimizationRun.state_entered_at < cutoff,
            )
        ).scalars().all()

        for sr in stuck:
            logger.warning(
                "Watchdog: session run %s stuck in state '%s' for > %ds — marking STATE_TIMEOUT",
                sr.id, state_str, timeout_s,
            )
            try:
                asyncio.run(sm.fail(
                    sr.id,
                    from_state=OptimizationState(state_str),
                    error_code=OptimizationErrorCode.STATE_TIMEOUT,
                    details={"state": state_str, "timeout_seconds": timeout_s},
                    is_session_run=True,
                ))
            except Exception:
                logger.exception("Failed to fail session run %s via SM", sr.id)


def _recover_zero_case_runs(
    db: SASession, now: datetime, cutoff: datetime,
) -> None:
    """Mark runs that never generated any cases (died at mesh generation).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(R)
    """
    stuck = db.execute(
        select(OptimizationRun).where(
            OptimizationRun.status == "running",
            OptimizationRun.total_cases == 0,
            OptimizationRun.started_at < cutoff,
        )
    ).scalars().all()

    for run in stuck:
        logger.warning(
            "Watchdog: run %s has total_cases=0 after %d min — marking failed",
            run.id, _NO_CASES_TIMEOUT_MIN,
        )
        db.execute(
            update(OptimizationRun)
            .where(OptimizationRun.id == run.id)
            .values(status="failed", completed_at=now)
        )
        db.commit()
        _bump_session_counter(db, run)


def _recover_completable_runs(db: SASession) -> None:
    """Re-trigger finalize for runs whose cases all finished but finalize didn't run.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(R)
    """
    stuck = db.execute(
        select(OptimizationRun).where(
            OptimizationRun.status == "running",
            OptimizationRun.total_cases > 0,
            OptimizationRun.completed_cases + OptimizationRun.failed_cases
            >= OptimizationRun.total_cases,
        )
    ).scalars().all()

    for run in stuck:
        logger.warning(
            "Watchdog: run %s all %d cases done but not finalized — retriggering",
            run.id, run.total_cases,
        )
        # Import locally to avoid circular import at module load time
        from app.tasks.finalize_optimization import finalize_optimization_run
        finalize_optimization_run.delay(str(run.id))


def _timeout_stalled_runs(
    db: SASession, now: datetime, cutoff: datetime,
) -> None:
    """Mark runs that have been 'running' or 'finalizing' beyond the timeout.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(R)
    """
    stuck = db.execute(
        select(OptimizationRun).where(
            OptimizationRun.status.in_(["running", "finalizing"]),
            OptimizationRun.total_cases > 0,
            OptimizationRun.completed_cases + OptimizationRun.failed_cases
            < OptimizationRun.total_cases,
            OptimizationRun.started_at < cutoff,
        )
    ).scalars().all()

    for run in stuck:
        logger.warning(
            "Watchdog: run %s timed out after %d min (%d/%d cases done) — marking failed",
            run.id, _RUN_TIMEOUT_MIN, run.completed_cases + run.failed_cases, run.total_cases,
        )
        db.execute(
            update(OptimizationRun)
            .where(OptimizationRun.id == run.id)
            .values(status="failed", completed_at=now)
        )
        db.commit()
        _bump_session_counter(db, run)


def _recover_completable_session_runs(db: SASession) -> None:
    """Re-trigger session finalize for session runs whose sub-runs all finished.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(S)
    """
    stuck = db.execute(
        select(SessionOptimizationRun).where(
            SessionOptimizationRun.status == "running",
            SessionOptimizationRun.total_runs > 0,
            SessionOptimizationRun.runs_completed >= SessionOptimizationRun.total_runs,
        )
    ).scalars().all()

    for sr in stuck:
        logger.warning(
            "Watchdog: session run %s all %d sub-runs done but not finalized — retriggering",
            sr.id, sr.total_runs,
        )
        from app.tasks.finalize_optimization import finalize_session_optimization_run
        finalize_session_optimization_run.delay(str(sr.id))


def _timeout_stalled_session_runs(
    db: SASession, now: datetime, cutoff: datetime,
) -> None:
    """Mark session runs that have exceeded the session timeout.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(S)
    """
    stuck = db.execute(
        select(SessionOptimizationRun).where(
            SessionOptimizationRun.status.in_(["running", "finalizing"]),
            SessionOptimizationRun.started_at < cutoff,
        )
    ).scalars().all()

    for sr in stuck:
        logger.warning(
            "Watchdog: session run %s timed out after %d min — marking failed",
            sr.id, _SESSION_TIMEOUT_MIN,
        )
        db.execute(
            update(SessionOptimizationRun)
            .where(SessionOptimizationRun.id == sr.id)
            .values(status="failed", completed_at=now)
        )
        db.commit()


def _reconcile_pending_without_task(db: SASession, cutoff: datetime) -> None:
    """Re-dispatch cases that are still pending long after their parent run started.

    Finds OptimizationCase rows with status='pending' whose parent
    OptimizationRun.started_at < cutoff, meaning the run started but those
    cases were never picked up (e.g. worker died before or during dispatch).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(C) where C is the number of orphaned pending cases
    """
    # Import locally to avoid circular import at module load time
    from app.tasks.run_optimization_case import run_optimization_case

    orphans = db.execute(
        select(OptimizationCase)
        .join(OptimizationRun, OptimizationCase.run_id == OptimizationRun.id)
        .where(
            OptimizationCase.status == "pending",
            OptimizationRun.started_at < cutoff,
        )
    ).scalars().all()

    for case in orphans:
        logger.warning(
            "Watchdog: case %s orphaned pending — re-dispatching", case.id,
        )
        result = run_optimization_case.apply_async((str(case.id),))
        case.celery_task_id = result.id
        db.commit()


def _bump_session_counter(db: SASession, run: OptimizationRun) -> None:
    """Increment session run counter if this run belongs to a session.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if run.session_run_id is None:
        return
    db.execute(
        update(SessionOptimizationRun)
        .where(SessionOptimizationRun.id == run.session_run_id)
        .values(runs_completed=SessionOptimizationRun.runs_completed + 1)
    )
    db.commit()
