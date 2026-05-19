"""Journey test (EFTDD §3.6): real engine pipeline → artifact persistence → ZIP contents.

Simulates Pablo's full happy-path flow:
  1. Create a scenario with steps 1-6 placeholders.
  2. Run the real `StepExecutor.run_step()` for each of steps 1-6 (skipping
     step 4 which has no user inputs but executes implicitly via target_step).
  3. Persist every artifact via `save_artifact` exactly as the wizard router
     does (lines 181-186 of `app/routers/wizard.py`).
  4. Enumerate current artifacts via `load_all_current_artifacts` — this is
     the same view the ZIP-builder uses to assemble the user download.
  5. Assert every CSV/JSON artifact the engine *should* produce is present.

The test is gated on the `journey` marker (excluded from the default suite)
because the real engine runs stage 5 for an electrolyzer lifetime (1 year
in this test → ≤8760 hourly iterations) and takes 5–30 seconds.

Catches: the dedup-by-`artifact_type` bug fixed earlier in the session
(silently dropped `polarization_curve.parquet` + `step_5/modeling_data.parquet`
from the ZIP). Any future regression that hides artifacts from
`load_all_current_artifacts` will surface here.

# Cyclomatic complexity: test fn = 4
# Algorithmic complexity: O(T) where T is stage-5 simulation hours
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.engine.executor import StepExecutor
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.user import User
from app.services.artifact_service import (
    load_all_current_artifacts,
    save_artifact,
)


pytestmark = pytest.mark.journey


_ENGINE_PATH: str = os.environ.get("LCOH_ENGINE_BASE_PATH", "/app/base_refcode")
# Every file the engine pipeline is contracted to produce on the happy path.
# Adding/removing entries here forces a conversation about user impact —
# users see exactly this list inside the downloaded ZIP.
_EXPECTED_ARTIFACTS: dict[int, set[str]] = {
    1: {"operation_data.parquet"},
    2: {"polarization_curve.parquet", "crossover_curve.parquet"},
    3: {"modeling_data.parquet", "bop_streams.json"},
    4: set(),
    5: {"modeling_data.parquet", "lcoh_yearly.parquet"},
    6: {"scenario_results.json"},
}


def _happy_path_inputs() -> dict[int, dict[str, Any]]:
    """Minimal valid input set for a 6-step PV scenario.

    Stage-5 lifetime is intentionally short (1 year) so the journey
    completes within tens of seconds; the EOL boundary detection is
    covered separately by `tests/engine/test_stage5_eol_detection.py`.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return {
        1: {
            "used_power_profile": "Generated",
            "power_profile_type": "PV",
            "plant_design_capacity_kw": 5_000.0,
            "generated_capacity_factor": 0.30,
            "electricity_price_usd_kwh": 0.05,
        },
        2: {
            "operating_temperature_C": 60.0,
            "membrane_name": "Nafion 117",
            "catalyst_name": "Iridium",
            "initial_loading_mg_per_cm2": 1.0,
            "cathode_pressure_bar": 30.0,
            "add_recombination_catalyst": "No",
        },
        3: {
            "electrode_area_cm2": 600.0,
            "n_cells_per_stack": 100,
            "n_stacks_per_train": 4,
            "n_trains": 2,
            "plant_pressure_target_bar": 30.0,
        },
        4: {},
        5: {
            # economics() references LCOH_df.loc[1] for the second-year
            # electricity consumption — lifetime must be ≥ 2.
            "electrolyzer_lifetime_years": 2,
            "stack_replacement_downtime_h": 48,
            "selling_price_hydrogen_USD_per_kg": 10.0,
            "discount_rate": 0.08,
            # Tight degradation tolerance forces the EOL loop to exit
            # within a few simulation days so the journey completes fast.
            "efficiency_degradation_percentage_of_EOL": 0.001,
        },
        6: {},
    }


@pytest.fixture
async def db_session():
    """Isolated DB session that rolls back on teardown.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    Maker = async_sessionmaker(engine, expire_on_commit=False)
    async with Maker() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


async def _provision_scenario(db) -> tuple[Scenario, dict[int, ScenarioStep]]:
    """Create user + scenario + 6 step rows.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    user = User(
        email=f"journey-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=False,
    )
    db.add(user)
    await db.flush()

    scenario = Scenario(user_id=user.id, name="journey-full-pipeline")
    db.add(scenario)
    await db.flush()

    steps: dict[int, ScenarioStep] = {}
    for n in range(1, 7):
        step = ScenarioStep(scenario_id=scenario.id, step_number=n, status="ready_to_commit")
        db.add(step)
        await db.flush()
        steps[n] = step
    return scenario, steps


async def test_full_pipeline_artifacts_all_reach_zip(db_session) -> None:
    """End-to-end: run real executor for steps 1-6 and verify every
    expected artifact reaches `load_all_current_artifacts` (the same
    source the wizard's ZIP-builder reads from).

    Filesystem isolation: the test container sets
    `LCOH_ARTIFACTS_PATH=/tmp/test-artifacts` so writes never reach the
    real data volume. Each scenario uuid makes per-test paths unique.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(T) where T is stage-5 simulation hours
    """
    scenario, steps = await _provision_scenario(db_session)
    inputs = _happy_path_inputs()
    executor = StepExecutor(_ENGINE_PATH)

    # Run each step's executor + persist every produced artifact.
    for step_number in range(1, 7):
        result = executor.run_step(step_number, inputs)
        for filename, data in result.artifacts.items():
            artifact_type = (
                filename.rsplit(".", 1)[-1] if "." in filename else "bin"
            )
            await save_artifact(
                db_session, scenario.id, steps[step_number].id, step_number,
                filename, data, artifact_type=artifact_type,
            )
        steps[step_number].status = "locked"
        steps[step_number].output_summary = result.output_summary
    await db_session.flush()

    # The view the ZIP-builder consumes.
    current = await load_all_current_artifacts(db_session, scenario.id)
    seen: dict[int, set[str]] = {n: set() for n in range(1, 7)}
    for artifact, step_n, _data in current:
        seen[step_n].add(Path(artifact.file_path).name)

    for step_number, expected in _EXPECTED_ARTIFACTS.items():
        missing = expected - seen[step_number]
        assert not missing, (
            f"Step {step_number} missing artifacts from the ZIP view: {missing}. "
            f"Current set: {seen[step_number]}"
        )
