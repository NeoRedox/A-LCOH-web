"""Regression: the engine background task resolves catalyst/membrane DB data
itself, so a user catalyst works through EVERY launcher — including the step-3
commit autorun, which previously did not inject _catalyst_db_data and crashed
in stage 2's CSV fallback (KeyError: 0) for any user catalyst not in the CSV.

Reproduces Roberto's prod report (ref 5b564f03): step 4 CAPEX with "Establized Ru".

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(N) full pipeline per test
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.catalyst import Catalyst
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.user import User
from app.routers.wizard import _run_engine_background


@pytest.fixture
async def db_session():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as session:
        yield session
    await engine.dispose()


def _inputs(catalyst_name: str) -> dict[int, dict]:
    # NOTE: deliberately NO "_catalyst_db_data" — the background task must
    # resolve it from the DB itself (the bug was that the autorun did not).
    return {
        1: {"used_power_profile": "Generated", "power_profile_type": "Constant",
            "plant_design_capacity_kw": "3500", "generated_capacity_factor": "0.5",
            "electricity_price_usd_kwh": "0.05"},
        2: {"operating_temperature_C": "80", "membrane_name": "Nafion 115",
            "catalyst_name": catalyst_name, "initial_loading_mg_per_cm2": "2",
            "cathode_pressure_bar": "30", "add_recombination_catalyst": "Yes"},
        3: {"electrode_area_cm2": "1000", "n_cells_per_stack": "80",
            "n_stacks_per_train": "10", "n_trains": "1", "plant_pressure_target_bar": "100"},
    }


async def test_background_run_resolves_user_catalyst_without_preinjection(db_session) -> None:
    settings = get_settings()
    user = User(
        email=f"u-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=False,
    )
    db_session.add(user)
    await db_session.flush()

    cat = Catalyst(
        name=f"RuTest-{uuid.uuid4().hex[:8]}", exchange_current_298k=1e-9,
        hfr_growth_constant=6e-7, initial_loading=2.0, peak_dissolution=7.8e-3,
        contact_resistance=0.04, exchange_current_inf_60c=5e-4,
        potential_step_dissolution=7.8e-3, shutdown_degradation_factor=0.99,
        cost_usd_per_g=40.0, recycling_fraction=0.8, is_system=False, owner_id=user.id,
    )
    db_session.add(cat)
    scenario = Scenario(user_id=user.id, name="autorun-repro", status="draft")
    db_session.add(scenario)
    await db_session.flush()
    step4 = ScenarioStep(scenario_id=scenario.id, step_number=4, status="running")
    db_session.add(step4)
    # Commit: the background task uses its own session and must see these rows.
    await db_session.commit()

    # _run_engine_background uses the global async_session_factory engine. Under
    # asyncio_mode=auto each test gets a fresh event loop, so the global engine's
    # pool may still be bound to a previous test's (now closed) loop. Dispose it
    # so it rebinds to this test's loop.
    from app.db import engine as app_engine
    await app_engine.dispose()

    await _run_engine_background(
        scenario.id, 4, _inputs(cat.name), None, settings.engine_base_path,
    )

    row = (await db_session.execute(
        select(ScenarioStep).where(
            ScenarioStep.scenario_id == scenario.id, ScenarioStep.step_number == 4,
        )
    )).scalars().first()
    await db_session.refresh(row)
    assert row.status == "ready_to_commit", (
        f"step 4 should succeed for a user catalyst, got status={row.status!r} "
        f"error={row.error_message!r}"
    )
