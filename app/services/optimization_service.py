"""CRUD service for optimization entities.

Async functions operating on AsyncSession — caller commits/rolls back.

Cyclomatic complexity: documented per function
Algorithmic complexity: documented per function
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.session_optimization import SessionOptimizationRun
from app.services.mesh_generator import MeshPoint, OptimizationConfig


async def create_optimization_run(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    config: OptimizationConfig,
    mesh_points: list[MeshPoint],
    session_run_id: uuid.UUID | None = None,
) -> tuple[OptimizationRun, list[OptimizationCase]]:
    """Create an OptimizationRun with its OptimizationCases.

    Returns (run, cases) so callers can dispatch Celery tasks without
    triggering a lazy load on run.cases (illegal in async sessions).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is len(mesh_points)
    """
    run = OptimizationRun(
        scenario_id=scenario_id,
        session_run_id=session_run_id,
        objective=config.objective,
        config=config.to_dict(),
        total_cases=len(mesh_points),
    )
    db.add(run)
    await db.flush()

    cases = [
        OptimizationCase(
            run_id=run.id,
            membrane_name=mp.membrane_name,
            cathode_pressure_bar=mp.cathode_pressure_bar,
            n_stacks_per_train=mp.n_stacks_per_train,
            n_trains=mp.n_trains,
        )
        for mp in mesh_points
    ]
    db.add_all(cases)
    await db.flush()

    return run, cases


async def select_best_case(
    db: AsyncSession,
    run_id: uuid.UUID,
    objective: str,
) -> OptimizationCase | None:
    """Select the best completed case for a run.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1) — single SQL query with ORDER BY + LIMIT 1
    """
    if objective == "max_nav":
        order_col = OptimizationCase.nav_musd.desc()
    else:
        order_col = OptimizationCase.lcoh_usd_per_kg.asc()

    stmt = (
        select(OptimizationCase)
        .where(
            OptimizationCase.run_id == run_id,
            OptimizationCase.status == "completed",
        )
        .order_by(order_col)
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def increment_completed(
    db: AsyncSession,
    run_id: uuid.UUID,
) -> tuple[int, int, int]:
    """Atomically increment completed_cases and return (completed, failed, total).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    stmt = (
        update(OptimizationRun)
        .where(OptimizationRun.id == run_id)
        .values(completed_cases=OptimizationRun.completed_cases + 1)
        .returning(
            OptimizationRun.completed_cases,
            OptimizationRun.failed_cases,
            OptimizationRun.total_cases,
        )
    )
    result = await db.execute(stmt)
    return result.one()


async def increment_failed(
    db: AsyncSession,
    run_id: uuid.UUID,
) -> tuple[int, int, int]:
    """Atomically increment failed_cases and return (completed, failed, total).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    stmt = (
        update(OptimizationRun)
        .where(OptimizationRun.id == run_id)
        .values(failed_cases=OptimizationRun.failed_cases + 1)
        .returning(
            OptimizationRun.completed_cases,
            OptimizationRun.failed_cases,
            OptimizationRun.total_cases,
        )
    )
    result = await db.execute(stmt)
    return result.one()


async def promote_case_to_scenario(
    db: AsyncSession,
    case: OptimizationCase,
    parent: Scenario,
) -> Scenario:
    """Promote a winning OptimizationCase to a real Scenario with ScenarioSteps.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    stmt = (
        select(ScenarioStep)
        .where(ScenarioStep.scenario_id == parent.id)
        .order_by(ScenarioStep.step_number)
    )
    result = await db.execute(stmt)
    parent_steps = {s.step_number: s for s in result.scalars().all()}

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
    await db.flush()

    # Steps 1-6 are all sealed ("locked"): the wizard's green-tick + read-only
    # rendering keys off step.status == "locked" and scenario.status == "finished".
    # Step 4 has no user inputs (engine-driven from step 3); step 6 is a results
    # placeholder so it carries no input_snapshot.
    p1 = parent_steps.get(1)
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=1, status="locked",
        input_snapshot=p1.input_snapshot if p1 else None,
        output_summary=p1.output_summary if p1 else None,
        committed_at=now,
    ))

    # result_summary is the flat extracted step-5 output dict (from
    # output_extractor._extract_step5). It has no stage_N sub-dicts.
    # Steps 2-4 copy the parent's output. Step 5 gets the case's KPI summary.
    p2 = parent_steps.get(2)
    step2_inputs = {**(p2.input_snapshot or {}),
        "membrane_name": case.membrane_name,
        "cathode_pressure_bar": float(case.cathode_pressure_bar),
    }
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=2, status="locked",
        input_snapshot=step2_inputs,
        output_summary=p2.output_summary if p2 else None,
        committed_at=now,
    ))

    p3 = parent_steps.get(3)
    step3_inputs = {**(p3.input_snapshot or {}),
        "n_stacks_per_train": case.n_stacks_per_train,
        "n_trains": case.n_trains,
    }
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=3, status="locked",
        input_snapshot=step3_inputs,
        output_summary=p3.output_summary if p3 else None,
        committed_at=now,
    ))

    p4 = parent_steps.get(4)
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=4, status="locked",
        output_summary=p4.output_summary if p4 else None,
        committed_at=now,
    ))

    p5 = parent_steps.get(5)
    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=5, status="locked",
        input_snapshot=p5.input_snapshot if p5 else None,
        output_summary=result_summary,
        committed_at=now,
    ))

    db.add(ScenarioStep(
        scenario_id=new_scenario.id, step_number=6, status="locked",
        committed_at=now,
    ))

    await db.flush()
    return new_scenario


async def get_optimization_run(
    db: AsyncSession,
    run_id: uuid.UUID,
) -> OptimizationRun | None:
    """Get an OptimizationRun by ID with cases eagerly loaded.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    stmt = (
        select(OptimizationRun)
        .options(
            selectinload(OptimizationRun.cases),
            selectinload(OptimizationRun.scenario),
        )
        .where(OptimizationRun.id == run_id)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def create_session_optimization_run(
    db: AsyncSession,
    session_id: uuid.UUID,
    config: OptimizationConfig,
    scenario_count: int,
) -> SessionOptimizationRun:
    """Create a SessionOptimizationRun.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    session_run = SessionOptimizationRun(
        session_id=session_id,
        objective=config.objective,
        config=config.to_dict(),
        total_runs=scenario_count,
    )
    db.add(session_run)
    await db.flush()
    return session_run
