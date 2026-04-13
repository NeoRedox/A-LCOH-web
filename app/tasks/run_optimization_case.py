"""Celery task: execute one optimization case (one point in the grid search).

Re-executes stages 1-5 with the case's membrane, pressure, and geometry
parameters. Results are stored as KPIs in the OptimizationCase row.

Cyclomatic complexity: run_optimization_case = 4
Algorithmic complexity: O(T) where T is simulation hours until EOL
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session as SASession

from app.config import get_settings
from app.engine.executor import StepExecutor
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario_step import ScenarioStep
from app.worker import celery_app

logger = logging.getLogger(__name__)

_settings = get_settings()
_sync_url: str = _settings.database_url.replace(
    "postgresql+asyncpg", "postgresql+psycopg2",
)

_sync_engine = None
_SyncSession = None


def _get_sync_session() -> SASession:
    """Return a synchronous DB session for Celery workers.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    global _sync_engine, _SyncSession
    if _SyncSession is None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        _sync_engine = create_engine(_sync_url)
        _SyncSession = sessionmaker(bind=_sync_engine)
    return _SyncSession()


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
    case_uuid = uuid.UUID(case_id)
    db = _get_sync_session()

    try:
        # Load case
        case: OptimizationCase = db.execute(
            select(OptimizationCase).where(OptimizationCase.id == case_uuid)
        ).scalar_one()

        case.status = "running"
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

        # Step 3: override geometry
        step3_base = parent_steps[3].input_snapshot or {} if parent_steps.get(3) else {}
        inputs_by_step[3] = {
            **step3_base,
            "n_stacks_per_train": case.n_stacks_per_train,
            "n_trains": case.n_trains,
        }

        # Step 5: same as parent
        if parent_steps.get(5):
            inputs_by_step[5] = parent_steps[5].input_snapshot or {}

        # Execute pipeline through step 5
        executor = StepExecutor(engine_base_path=_settings.engine_base_path)
        result = executor.run_step(5, inputs_by_step)

        # Extract KPIs
        lcoh_calc = result.output_summary.get("LCOH_calculation", {})
        lcoh_value = lcoh_calc.get("LCOH_USD_per_kg")
        nav_value = lcoh_calc.get("NAV_MUSD")

        # Store results
        case.status = "completed"
        case.lcoh_usd_per_kg = lcoh_value
        case.nav_musd = nav_value
        case.result_summary = result.output_summary
        db.commit()

        # Atomically increment completed_cases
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
            case_err.error_message = str(exc)[:2000]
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
