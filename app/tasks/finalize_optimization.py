"""Celery tasks for finalizing optimization runs.

finalize_optimization_run: picks best case, promotes to Scenario (Module 1)
                           or delegates to session finalize (Module 2).
finalize_session_optimization_run: picks global best across session sub-runs.

Cyclomatic complexity: finalize_optimization_run=8, finalize_session=3
Algorithmic complexity: O(1) per function (SQL queries do the work)
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session as SASession

from app.models.enums import OptimizationErrorCode, OptimizationState
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.session_optimization import SessionOptimizationRun
from app.services.optimization_state_machine import InvalidTransition, StateMachine
from app.tasks._sync_db import _get_sync_session
from app.worker import celery_app

logger = logging.getLogger(__name__)

_PARTIAL_FAILURE_THRESHOLD: float = 0.5


def _prune_case_result_summary(
    result_summary: dict | None,
) -> dict[str, Any]:
    """Slim result_summary by dropping bulky time-series arrays.

    Keeps all scalar KPIs (~30 fields) so the optimization mesh CSV export
    can match the refcode `scenarios_compilation.csv` (42 cols) and so the
    promoted-scenario report can reach lifetime/efficiency/water/EOL fields
    without re-running the engine.

    Drops: any value that is a list (chart_deg_*, chart_lt_*, chart_drift_*,
    chart_lcoh_*, table_*). The pruning is structural (drop-if-list) rather
    than allowlist-by-name so new chart series added in the future are
    dropped automatically without re-touching this function.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(K) where K is the number of top-level keys
    """
    rs = result_summary or {}
    pruned: dict[str, Any] = {}
    for key, value in rs.items():
        if isinstance(value, list):
            continue
        pruned[key] = value
    return pruned


@celery_app.task(name="finalize_optimization_run")
def finalize_optimization_run(run_id: str) -> None:
    """Finalize an optimization run: pick best, promote, clean up.

    Gates on "executing" state (FSM-driven runs) with backwards-compat fallback
    for legacy "running" state runs created before the FSM migration.

    Cyclomatic complexity: 8
    Algorithmic complexity: O(1)
    """
    run_uuid = uuid.UUID(run_id)
    db = _get_sync_session()
    sm = StateMachine()

    try:
        # Atomic idempotency gate via FSM: try to transition executing → selecting.
        # Falls back to legacy "running" → "selecting" for pre-migration runs.
        try:
            sm.transition_sync(
                run_uuid, OptimizationState.executing, OptimizationState.selecting,
            )
        except InvalidTransition:
            # Check if this is a legacy run still in "running" state
            legacy_rows = db.execute(
                update(OptimizationRun)
                .where(OptimizationRun.id == run_uuid, OptimizationRun.status == "running")
                .values(status="selecting")
            ).rowcount
            db.commit()
            if legacy_rows == 0:
                logger.info(
                    "Run %s not in executing or running state, skipping finalization", run_id,
                )
                return

        run: OptimizationRun = db.execute(
            select(OptimizationRun).where(OptimizationRun.id == run_uuid)
        ).scalar_one()

        if run.completed_cases == 0:
            sm.fail_sync(
                run_uuid, OptimizationState.selecting,
                OptimizationErrorCode.EXECUTION_ALL_FAILED, {},
            )
            db.refresh(run)
            _check_session_run_complete(db, run)
            return

        # Select best case
        if run.objective == "max_nav":
            order_col = OptimizationCase.nav_musd.desc()
        else:
            order_col = OptimizationCase.lcoh_usd_per_kg.asc()

        best_case: OptimizationCase | None = db.execute(
            select(OptimizationCase)
            .where(
                OptimizationCase.run_id == run_uuid,
                OptimizationCase.status == "completed",
            )
            .order_by(order_col)
            .limit(1)
        ).scalar_one_or_none()

        if best_case is None:
            sm.fail_sync(
                run_uuid, OptimizationState.selecting,
                OptimizationErrorCode.EXECUTION_ALL_FAILED, {},
            )
            db.refresh(run)
            _check_session_run_complete(db, run)
            return

        if run.failed_cases > run.total_cases * _PARTIAL_FAILURE_THRESHOLD:
            # Partial: enough failures that we downgrade, but a best case exists
            sm.transition_sync(
                run_uuid, OptimizationState.selecting, OptimizationState.partial,
                extra={"completed_at": datetime.now(timezone.utc)},
            )
            db.refresh(run)
            run.best_case_id = best_case.id
            db.commit()
            _check_session_run_complete(db, run)
            return

        sm.transition_sync(
            run_uuid, OptimizationState.selecting, OptimizationState.promoting,
        )

        run.best_case_id = best_case.id
        db.commit()

        # Module 1 standalone: promote immediately
        if run.session_run_id is None:
            try:
                parent = db.execute(
                    select(Scenario).where(Scenario.id == run.scenario_id)
                ).scalar_one()

                new_scenario = _promote_case_sync(db, best_case, parent)

                # Prune all cases of this run in place. The mesh data is kept
                # for the optimization report; only the heavy time-series
                # arrays are dropped.
                cases_to_prune = db.execute(
                    select(OptimizationCase).where(OptimizationCase.run_id == run_uuid)
                ).scalars().all()
                for case in cases_to_prune:
                    case.result_summary = _prune_case_result_summary(case.result_summary)
                # Commit BEFORE the FSM transition so transition_sync (which opens
                # its own session) can see the new scenario via FK. Otherwise the
                # promoted_scenario_id FK fails with ForeignKeyViolation.
                db.commit()

                sm.transition_sync(
                    run_uuid, OptimizationState.promoting, OptimizationState.completed,
                    extra={
                        "promoted_scenario_id": new_scenario.id,
                        "completed_at": datetime.now(timezone.utc),
                    },
                )
            except Exception as exc:
                sm.fail_sync(
                    run_uuid, OptimizationState.promoting,
                    OptimizationErrorCode.PROMOTION_FAILED, {"reason": str(exc)[:500]},
                )
                raise
        else:
            # Session-mode: promotion happens at session level (finalize_session_optimization_run)
            sm.transition_sync(
                run_uuid, OptimizationState.promoting, OptimizationState.completed,
                extra={"completed_at": datetime.now(timezone.utc)},
            )

        db.refresh(run)
        _check_session_run_complete(db, run)

    except Exception:
        logger.exception("Failed to finalize optimization run %s", run_id)
        db.rollback()
        try:
            db.execute(
                update(OptimizationRun)
                .where(OptimizationRun.id == run_uuid)
                .values(status="failed", completed_at=datetime.now(timezone.utc))
            )
            db.commit()
            # Ensure session-level counter is incremented even on finalization failure
            # so the session run is not stuck waiting forever.
            failed_run = db.execute(
                select(OptimizationRun).where(OptimizationRun.id == run_uuid)
            ).scalar_one_or_none()
            if failed_run:
                _check_session_run_complete(db, failed_run)
        except Exception:
            logger.exception("Failed to mark run %s as failed", run_id)
    finally:
        db.close()


def _promote_case_sync(
    db: SASession,
    case: OptimizationCase,
    parent: Scenario,
) -> Scenario:
    """Synchronous version of promote_case_to_scenario for Celery workers.

    Cyclomatic complexity: 7
    Algorithmic complexity: O(1)
    """
    parent_steps = {
        s.step_number: s
        for s in db.execute(
            select(ScenarioStep)
            .where(ScenarioStep.scenario_id == parent.id)
        ).scalars().all()
    }

    now = datetime.now(timezone.utc)
    result_summary = case.result_summary or {}

    new_scenario = Scenario(
        user_id=parent.user_id,
        session_id=parent.session_id,
        parent_scenario_id=parent.id,
        name=f"Optimum of '{parent.name}' - {case.membrane_name}, {case.cathode_pressure_bar} bar",
        status="finished",
        current_step=6,
        method_version=parent.method_version,
        final_lcoh_usd_per_kg=case.lcoh_usd_per_kg,
        finished_at=now,
    )
    db.add(new_scenario)
    db.flush()

    # Step 4 has no user inputs (engine-driven from step 3) but still has a
    # parent output_summary — copy it. Step 6 is a results-only placeholder.
    step_data = [
        (1, parent_steps.get(1), None),
        (2, parent_steps.get(2), {
            "membrane_name": case.membrane_name,
            "cathode_pressure_bar": float(case.cathode_pressure_bar),
        }),
        (3, parent_steps.get(3), {
            "n_stacks_per_train": case.n_stacks_per_train,
            "n_trains": case.n_trains,
        }),
        (4, parent_steps.get(4), None),
        (5, parent_steps.get(5), None),
        (6, None, None),
    ]

    # case.result_summary is the flat extracted step-5 output dict (from
    # output_extractor._extract_step5). It has no stage_N sub-dicts.
    # For steps 1-4 we copy the parent's output (geometry/design unchanged
    # except the optimized overrides). Step 5 gets the case's own KPI summary.
    step5_output: dict = result_summary  # flat: lcoh_usd_per_kg, contributions, etc.

    # All steps are marked "locked" so the wizard's green-tick + read-only
    # rendering applies. scenario.status == "finished" seals the wizard.
    for step_num, parent_step, input_overrides in step_data:
        base_inputs = (parent_step.input_snapshot or {}) if parent_step else None
        if input_overrides and base_inputs:
            inputs = {**base_inputs, **input_overrides}
        elif input_overrides:
            inputs = input_overrides
        else:
            inputs = base_inputs

        if step_num == 5:
            output = step5_output
        elif step_num == 6:
            output = None
        else:
            output = parent_step.output_summary if parent_step else None

        db.add(ScenarioStep(
            scenario_id=new_scenario.id,
            step_number=step_num,
            status="locked",
            input_snapshot=inputs,
            output_summary=output,
            committed_at=now,
        ))

    db.flush()
    return new_scenario


def _check_session_run_complete(db: SASession, run: OptimizationRun) -> None:
    """If this run belongs to a session optimization, check if all runs are done.

    Cyclomatic complexity: 3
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

    session_run = db.execute(
        select(SessionOptimizationRun)
        .where(SessionOptimizationRun.id == run.session_run_id)
    ).scalar_one()

    if session_run.runs_completed >= session_run.total_runs:
        finalize_session_optimization_run.delay(str(session_run.id))


@celery_app.task(name="finalize_session_optimization_run")
def finalize_session_optimization_run(session_run_id: str) -> None:
    """Finalize a session optimization: pick global best, promote, clean up.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(N) where N is number of sub-runs
    """
    session_run_uuid = uuid.UUID(session_run_id)
    db = _get_sync_session()

    try:
        # Atomic idempotency gate: guards against duplicate dispatch from
        # concurrent _check_session_run_complete calls.
        # Note: router sets status="running" immediately, never stays "pending".
        rows_updated = db.execute(
            update(SessionOptimizationRun)
            .where(
                SessionOptimizationRun.id == session_run_uuid,
                SessionOptimizationRun.status == "running",
            )
            .values(status="finalizing")
        ).rowcount
        db.commit()

        if rows_updated == 0:
            logger.info(
                "Session run %s already finalized or finalizing, skipping",
                session_run_id,
            )
            return

        session_run = db.execute(
            select(SessionOptimizationRun)
            .where(SessionOptimizationRun.id == session_run_uuid)
        ).scalar_one()

        sub_runs = list(db.execute(
            select(OptimizationRun)
            .where(OptimizationRun.session_run_id == session_run_uuid)
        ).scalars().all())

        best_case_ids = [r.best_case_id for r in sub_runs if r.best_case_id]
        if not best_case_ids:
            session_run.status = "failed"
            session_run.completed_at = datetime.now(timezone.utc)
            db.commit()
            return

        if session_run.objective == "max_nav":
            order_col = OptimizationCase.nav_musd.desc()
        else:
            order_col = OptimizationCase.lcoh_usd_per_kg.asc()

        global_best = db.execute(
            select(OptimizationCase)
            .where(OptimizationCase.id.in_(best_case_ids))
            .order_by(order_col)
            .limit(1)
        ).scalar_one()

        best_run = db.execute(
            select(OptimizationRun).where(OptimizationRun.id == global_best.run_id)
        ).scalar_one()

        parent = db.execute(
            select(Scenario).where(Scenario.id == best_run.scenario_id)
        ).scalar_one()

        new_scenario = _promote_case_sync(db, global_best, parent)
        session_run.best_promoted_scenario_id = new_scenario.id

        # Prune all cases of all sub-runs in place. Mesh data preserved for
        # the optimization report; heavy time-series arrays dropped.
        sub_run_ids = [r.id for r in sub_runs]
        all_cases = db.execute(
            select(OptimizationCase)
            .where(OptimizationCase.run_id.in_(sub_run_ids))
        ).scalars().all()
        for case in all_cases:
            case.result_summary = _prune_case_result_summary(case.result_summary)

        session_run.status = "completed"
        session_run.completed_at = datetime.now(timezone.utc)
        db.commit()

    except Exception:
        logger.exception(
            "Failed to finalize session optimization run %s", session_run_id,
        )
        db.rollback()
        try:
            db.execute(
                update(SessionOptimizationRun)
                .where(SessionOptimizationRun.id == session_run_uuid)
                .values(status="failed", completed_at=datetime.now(timezone.utc))
            )
            db.commit()
        except Exception:
            logger.exception(
                "Failed to mark session run %s as failed", session_run_id,
            )
    finally:
        db.close()
