"""Celery task: execute one optimization case (one point in the grid search).

Re-executes stages 1-5 with the case's membrane, pressure, and geometry
parameters. Results are stored as KPIs in the OptimizationCase row.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update

from app.engine.executor import StepExecutor
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario_step import ScenarioStep
from app.tasks._sync_db import _get_sync_session
from app.worker import celery_app

logger = logging.getLogger(__name__)

_MAX_ERROR_MESSAGE_LEN: int = 2000


@celery_app.task(
    bind=True,
    name="run_optimization_case",
    time_limit=300,
    soft_time_limit=270,
    max_retries=0,
)
def run_optimization_case(self, case_id: str) -> None:
    """Execute one optimization case: stages 1-5 with case-specific parameters.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(T) where T is simulation hours until EOL
    """
    from app.config import get_settings
    settings = get_settings()

    case_uuid = uuid.UUID(case_id)
    db = _get_sync_session()

    try:
        # Load case
        case: OptimizationCase = db.execute(
            select(OptimizationCase).where(OptimizationCase.id == case_uuid)
        ).scalar_one()

        if case.status == "cancelled":
            logger.info("Case %s was cancelled before execution; skipping", case_id)
            return

        case.status = "running"
        case.started_at = datetime.now(timezone.utc)
        db.commit()

        # Load parent scenario steps
        run: OptimizationRun = db.execute(
            select(OptimizationRun).where(OptimizationRun.id == case.run_id)
        ).scalar_one()

        parent_steps = {
            s.step_number: s
            for s in db.execute(
                select(ScenarioStep)
                .where(ScenarioStep.scenario_id == run.scenario_id)
            ).scalars().all()
        }

        # Build inputs: parent inputs with case overrides
        inputs_by_step = {}

        # Step 1: same as parent
        if parent_steps.get(1):
            inputs_by_step[1] = parent_steps[1].input_snapshot or {}

        # Step 2: override membrane and pressure
        step2_base = parent_steps[2].input_snapshot or {} if parent_steps.get(2) else {}
        inputs_by_step[2] = {
            **step2_base,
            "membrane_name": case.membrane_name,
            "cathode_pressure_bar": float(case.cathode_pressure_bar),
        }

        # Resolve catalyst/membrane DB data via the shared resolver (same logic as
        # the wizard). Without this, a user-created catalyst/membrane would fall to
        # the stage-2 CSV path and crash. Owner = the scenario's user; resolver
        # fails closed (raises) if a catalyst has no price -> surfaces as failed case.
        from app.models.scenario import Scenario
        from app.services import catalog_service as cs
        owner_id = db.execute(
            select(Scenario.user_id).where(Scenario.id == run.scenario_id)
        ).scalar_one()
        s2 = inputs_by_step[2]
        if s2.get("catalyst_name") and "_catalyst_db_data" not in s2:
            s2["_catalyst_db_data"] = cs.resolve_catalyst_engine_data_sync(
                db, s2["catalyst_name"], owner_id,
            )
        if s2.get("membrane_name") and "_membrane_db_data" not in s2:
            s2["_membrane_db_data"] = cs.resolve_membrane_engine_data_sync(
                db, s2["membrane_name"], owner_id,
            )

        # Step 3: override geometry
        step3_base = parent_steps[3].input_snapshot or {} if parent_steps.get(3) else {}
        inputs_by_step[3] = {
            **step3_base,
            "n_stacks_per_train": case.n_stacks_per_train,
            "n_trains": case.n_trains,
        }

        # Step 4 (CAPEX): no user-configurable inputs — executor reads from
        # CSV files at engine_base_path. Step 4 derives entirely from stage 3
        # geometry output, so no input_snapshot is needed here.

        # Step 5: same as parent
        if parent_steps.get(5):
            inputs_by_step[5] = parent_steps[5].input_snapshot or {}

        # Execute pipeline through step 5
        executor = StepExecutor(engine_base_path=settings.engine_base_path)
        result = executor.run_step(5, inputs_by_step)

        # Extract KPIs — output_summary is the flat extracted dict from
        # output_extractor._extract_step5(), not the raw engine dict.
        lcoh_value = result.output_summary.get("lcoh_usd_per_kg")
        nav_value = result.output_summary.get("net_actual_value_musd")

        # Store results + completed_at in one commit
        case.status = "completed"
        case.completed_at = datetime.now(timezone.utc)
        case.lcoh_usd_per_kg = lcoh_value
        case.nav_musd = nav_value
        case.result_summary = result.output_summary
        # Atomically increment completed_cases in the same commit
        db.execute(
            update(OptimizationRun)
            .where(OptimizationRun.id == case.run_id)
            .values(completed_cases=OptimizationRun.completed_cases + 1)
        )
        db.commit()

        # Check if run is complete
        run_refreshed: OptimizationRun = db.execute(
            select(OptimizationRun).where(OptimizationRun.id == case.run_id)
        ).scalar_one()

        if (run_refreshed.completed_cases + run_refreshed.failed_cases
                >= run_refreshed.total_cases):
            from app.tasks.finalize_optimization import finalize_optimization_run
            finalize_optimization_run.delay(str(run_refreshed.id))

    except Exception as exc:
        logger.exception("Optimization case %s failed", case_id)
        db.rollback()

        try:
            case_err = db.execute(
                select(OptimizationCase).where(OptimizationCase.id == case_uuid)
            ).scalar_one()
            case_err.status = "failed"
            case_err.error_message = str(exc)[:_MAX_ERROR_MESSAGE_LEN]
            db.commit()

            db.execute(
                update(OptimizationRun)
                .where(OptimizationRun.id == case_err.run_id)
                .values(failed_cases=OptimizationRun.failed_cases + 1)
            )
            db.commit()

            run_check = db.execute(
                select(OptimizationRun).where(OptimizationRun.id == case_err.run_id)
            ).scalar_one()
            if (run_check.completed_cases + run_check.failed_cases
                    >= run_check.total_cases):
                from app.tasks.finalize_optimization import finalize_optimization_run
                finalize_optimization_run.delay(str(run_check.id))
        except Exception:
            logger.exception("Failed to persist error state for case %s", case_id)

    finally:
        db.close()
