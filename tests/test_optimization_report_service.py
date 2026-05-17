"""Tests for app.services.optimization_report_service.

Uses a dedicated async engine fixture (fresh per test) to avoid asyncpg
"Future attached to a different loop" errors. The global async_session_factory
can be poisoned by test_billing_service.py which calls asyncio.run() in sync
tests — that closes a loop that the shared pool's connections were created in.
By creating a fresh engine per fixture invocation (same pattern as integration
tests), each test gets connections bound to the currently active loop.

Cyclomatic complexity: N/A (test module)
Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator

import pandas as pd
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.optimization_run import OptimizationRun
from app.models.scenario import Scenario
from app.models.user import User
from app.services.optimization_report_service import (
    OptimizationReportContext,
    get_promoting_run,
)


@pytest.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    """Provide a fresh async DB session bound to the current event loop.

    Creates a new engine per invocation so no connections leak between test
    functions even when prior tests closed their loops (e.g. asyncio.run()).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


async def _make_user_and_scenarios(db: AsyncSession) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Create user + 2 scenarios (parent + promoted). Return (user_id, parent_id, promoted_id).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    user = User(email=f"opt-rpt-{uuid.uuid4()}@example.com", password_hash="x")
    db.add(user)
    await db.flush()
    parent = Scenario(user_id=user.id, name="parent")
    db.add(parent)
    await db.flush()
    promoted = Scenario(user_id=user.id, name="optimum", parent_scenario_id=parent.id)
    db.add(promoted)
    await db.commit()
    return user.id, parent.id, promoted.id


async def test_get_promoting_run_returns_none_for_normal_scenario(db: AsyncSession) -> None:
    """get_promoting_run returns None when no completed run promotes the scenario.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    _user, parent_id, _promoted_id = await _make_user_and_scenarios(db)
    result = await get_promoting_run(db, parent_id)
    assert result is None


async def test_get_promoting_run_returns_run_for_promoted_scenario(db: AsyncSession) -> None:
    """get_promoting_run returns the completed run that set promoted_scenario_id.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    _user, parent_id, promoted_id = await _make_user_and_scenarios(db)
    run = OptimizationRun(
        scenario_id=parent_id,
        objective="min_lcoh",
        status="completed",
        promoted_scenario_id=promoted_id,
        completed_at=datetime.now(timezone.utc),
    )
    db.add(run)
    await db.commit()
    run_id = run.id

    result = await get_promoting_run(db, promoted_id)
    assert result is not None
    assert result.id == run_id


async def test_get_promoting_run_ignores_non_completed_runs(db: AsyncSession) -> None:
    """get_promoting_run ignores runs whose status is not 'completed'.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    _user, parent_id, promoted_id = await _make_user_and_scenarios(db)
    run = OptimizationRun(
        scenario_id=parent_id,
        objective="min_lcoh",
        status="failed",
        promoted_scenario_id=promoted_id,
    )
    db.add(run)
    await db.commit()

    result = await get_promoting_run(db, promoted_id)
    assert result is None


async def test_load_mesh_dataframe_returns_expected_columns(db: AsyncSession) -> None:
    """load_mesh_dataframe returns a flat DataFrame with completed cases only
    and the expected derived and extracted columns.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.models.optimization_run import OptimizationCase
    from app.services.optimization_report_service import load_mesh_dataframe

    _user, parent_id, promoted_id = await _make_user_and_scenarios(db)
    run = OptimizationRun(
        scenario_id=parent_id,
        objective="min_lcoh",
        status="completed",
        promoted_scenario_id=promoted_id,
        completed_at=datetime.now(timezone.utc),
    )
    db.add(run)
    await db.flush()
    cases = [
        OptimizationCase(
            run_id=run.id,
            membrane_name="Nafion 212",
            cathode_pressure_bar=30.0,
            n_stacks_per_train=5,
            n_trains=4,
            status="completed",
            lcoh_usd_per_kg=5.21,
            nav_musd=12.4,
            result_summary={
                "eol_hours": 22000,
                "eol_final_hfr": 0.065,
                "contributions": {
                    "electricity_LCOH_contribution": 1.91,
                    "CAPEX_LCOH_contribution": 2.81,
                    "stackreposition_LCOH_contribution": 1.97,
                    "OandM_LCOH_contribution": 0.52,
                },
            },
        ),
        OptimizationCase(
            run_id=run.id,
            membrane_name="Gore 80",
            cathode_pressure_bar=15.0,
            n_stacks_per_train=10,
            n_trains=2,
            status="failed",
            lcoh_usd_per_kg=None,
            nav_musd=None,
            result_summary=None,
        ),
    ]
    for c in cases:
        db.add(c)
    await db.commit()
    run_id = run.id

    df = await load_mesh_dataframe(db, run_id)

    # Only completed cases included
    assert len(df) == 1
    expected_cols = {
        "case_id", "status", "membrane_name", "cathode_pressure_bar",
        "n_stacks_per_train", "n_trains", "n_total_stacks",
        "lcoh_usd_per_kg", "nav_musd",
        "electricity_LCOH_contribution", "capex_LCOH_contribution",
        "replacement_LCOH_contribution", "om_LCOH_contribution",
        "eol_hours", "eol_final_hfr",
    }
    assert expected_cols.issubset(set(df.columns))
    row = df.iloc[0]
    assert row["membrane_name"] == "Nafion 212"
    assert row["n_total_stacks"] == 20
    assert row["electricity_LCOH_contribution"] == 1.91
    assert row["capex_LCOH_contribution"] == 2.81


async def test_load_mesh_dataframe_empty_for_unknown_run(db: AsyncSession) -> None:
    """load_mesh_dataframe returns an empty DataFrame for a non-existent run_id.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.optimization_report_service import load_mesh_dataframe
    df = await load_mesh_dataframe(db, uuid.uuid4())
    assert df.empty


def test_select_top_n_min_lcoh():
    """select_top_n returns N rows sorted ascending by lcoh_usd_per_kg.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N log N)
    """
    from app.services.optimization_report_service import select_top_n
    df = pd.DataFrame([
        {"case_id": "a", "lcoh_usd_per_kg": 5.5, "nav_musd": 10.0},
        {"case_id": "b", "lcoh_usd_per_kg": 4.2, "nav_musd": 14.0},
        {"case_id": "c", "lcoh_usd_per_kg": 6.8, "nav_musd": 8.0},
        {"case_id": "d", "lcoh_usd_per_kg": 3.1, "nav_musd": 18.0},
    ])
    top = select_top_n(df, n=3, objective="min_lcoh")
    assert list(top["case_id"]) == ["d", "b", "a"]


def test_select_top_n_max_nav():
    """select_top_n returns N rows sorted descending by nav_musd.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N log N)
    """
    from app.services.optimization_report_service import select_top_n
    df = pd.DataFrame([
        {"case_id": "a", "lcoh_usd_per_kg": 5.5, "nav_musd": 10.0},
        {"case_id": "b", "lcoh_usd_per_kg": 4.2, "nav_musd": 14.0},
        {"case_id": "c", "lcoh_usd_per_kg": 6.8, "nav_musd": 8.0},
    ])
    top = select_top_n(df, n=2, objective="max_nav")
    assert list(top["case_id"]) == ["b", "a"]


def test_select_top_n_handles_nan_values():
    """select_top_n excludes rows where the ranking column is NaN/None.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N log N)
    """
    from app.services.optimization_report_service import select_top_n
    df = pd.DataFrame([
        {"case_id": "a", "lcoh_usd_per_kg": 5.5, "nav_musd": None},
        {"case_id": "b", "lcoh_usd_per_kg": None, "nav_musd": 14.0},
        {"case_id": "c", "lcoh_usd_per_kg": 4.2, "nav_musd": 10.0},
    ])
    top = select_top_n(df, n=5, objective="min_lcoh")
    assert list(top["case_id"]) == ["c", "a"]  # NaN/None excluded


def test_select_top_n_empty_df_returns_empty():
    """select_top_n returns the empty DataFrame unchanged when input is empty.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.optimization_report_service import select_top_n
    df = pd.DataFrame()
    top = select_top_n(df, n=5, objective="min_lcoh")
    assert top.empty


async def test_build_report_context_returns_none_for_normal_scenario(db: AsyncSession) -> None:
    """build_report_context returns None when no completed OptimizationRun promotes the scenario.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.optimization_report_service import build_report_context
    _user, parent_id, _promoted_id = await _make_user_and_scenarios(db)
    ctx = await build_report_context(db, parent_id)
    assert ctx is None


async def test_build_report_context_returns_legacy_for_zero_cases(db: AsyncSession) -> None:
    """build_report_context returns is_legacy=True and empty DataFrames when a
    promoting run exists but has zero completed OptimizationCase rows.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.optimization_report_service import build_report_context
    _user, parent_id, promoted_id = await _make_user_and_scenarios(db)
    run = OptimizationRun(
        scenario_id=parent_id, objective="min_lcoh", status="completed",
        promoted_scenario_id=promoted_id,
        completed_at=datetime.now(timezone.utc),
    )
    db.add(run)
    await db.commit()
    ctx = await build_report_context(db, promoted_id)
    assert ctx is not None
    assert ctx.is_legacy is True
    assert ctx.mesh_df.empty
    assert ctx.top_n.empty
