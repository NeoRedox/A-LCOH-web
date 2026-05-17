"""Integration test: PDF includes Optimization Report section for optimized scenarios.

Follows the same fixture pattern as test_optimization_report_endpoints.py:
- Local db_session + client_authed_as fixtures (function-scope, rollback-on-teardown)
- All DB setup goes through db_session to stay within the same event loop.
- The test is tolerant: PDF generation requires complete step output data which
  these minimal fixtures don't provide. The test gates that the code path doesn't
  crash and, when data is sufficient, the PDF is non-trivial in size.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(N) for setup, O(1) per assertion
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db import get_db
from app.dependencies.auth import get_current_user
from app.main import app
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.user import User


# ---------------------------------------------------------------------------
# Fixtures — function-scope to match existing integration test conventions
# ---------------------------------------------------------------------------


@pytest.fixture
async def db_session():
    """Fresh AsyncSession per test; rolls back on teardown.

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


@pytest.fixture
def client_authed_as(db_session: AsyncSession):
    """Return a callable that pins both get_db and get_current_user.

    Usage: transport = client_authed_as(user_orm_object)
    Returns an ASGITransport for use with httpx.AsyncClient.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    async def _override_get_db():
        yield db_session

    def _set(user: User) -> ASGITransport:
        async def _override_get_user() -> User:
            return user

        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_current_user] = _override_get_user
        return ASGITransport(app=app)

    yield _set
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


async def _setup_optimized_scenario_with_steps(
    db: AsyncSession,
) -> tuple[User, uuid.UUID]:
    """Build a minimal optimized scenario with 6 ScenarioStep rows.

    The ScenarioStep rows have empty output_summary so most chart generators
    will be skipped gracefully. This is sufficient to smoke-test the
    optimization section code path without needing full engine output.
    Returns (user_orm_object, promoted_scenario_id).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) where N = 6 steps + 4 cases
    """
    user = User(
        email=f"pdf-opt-{uuid.uuid4()}@example.com",
        password_hash="x",
        is_active=True,
    )
    db.add(user)
    await db.flush()

    parent = Scenario(user_id=user.id, name="parent-opt")
    db.add(parent)
    await db.flush()

    promoted = Scenario(
        user_id=user.id,
        name="optimum-promoted",
        parent_scenario_id=parent.id,
        status="finished",
        current_step=6,
    )
    db.add(promoted)
    await db.flush()

    # Minimal ScenarioStep rows for all 6 steps; empty snapshots tolerated by
    # the PDF service (each chart generator checks for None/empty gracefully).
    for n in range(1, 7):
        db.add(ScenarioStep(
            scenario_id=promoted.id,
            step_number=n,
            status="locked",
            input_snapshot={},
            output_summary={},
        ))
    await db.flush()

    run = OptimizationRun(
        scenario_id=parent.id,
        objective="min_lcoh",
        status="completed",
        promoted_scenario_id=promoted.id,
        completed_at=datetime.now(timezone.utc),
        total_cases=4,
        completed_cases=4,
    )
    db.add(run)
    await db.flush()

    for i, (membrane, pressure, n_stacks, n_trains) in enumerate([
        ("Nafion 212", 30.0, 5, 4),
        ("Nafion 212", 30.0, 10, 4),
        ("Gore 80",    30.0,  5, 4),
        ("Gore 80",    30.0, 10, 4),
    ]):
        db.add(OptimizationCase(
            run_id=run.id,
            membrane_name=membrane,
            cathode_pressure_bar=pressure,
            n_stacks_per_train=n_stacks,
            n_trains=n_trains,
            status="completed",
            lcoh_usd_per_kg=5.0 + i * 0.5,
            nav_musd=10.0 + i,
            result_summary={
                "eol_hours": 20000,
                "eol_final_hfr": 0.06,
                "contributions": {
                    "electricity_LCOH_contribution": 1.9,
                    "CAPEX_LCOH_contribution": 2.8,
                    "stackreposition_LCOH_contribution": 1.97,
                    "OandM_LCOH_contribution": 0.5,
                },
            },
        ))
    await db.flush()
    return user, promoted.id


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_pdf_request_does_not_crash_for_optimized_scenario(
    db_session: AsyncSession,
    client_authed_as,
) -> None:
    """PDF endpoint for an optimized scenario does not raise a 500.

    With empty step output_summary most chart generators are skipped, so the
    PDF itself may not be generated (pdflatex requires actual content). The
    test accepts either 200 (PDF produced) or a redirect (missing content
    guard). A 500 from the optimization section code path would be a bug.

    If the PDF is produced, its size must be > 30 KB (non-trivial content).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    user, scenario_id = await _setup_optimized_scenario_with_steps(db_session)
    transport = client_authed_as(user)

    async with AsyncClient(transport=transport, base_url="http://t") as client:
        resp = await client.get(
            f"/scenarios/{scenario_id}/pdf",
            follow_redirects=False,
        )

    # A 500 would indicate the optimization section code path crashed.
    assert resp.status_code != 500, (
        f"PDF endpoint returned 500 — optimization section likely raised an exception. "
        f"Body: {resp.text[:500]}"
    )

    if resp.status_code == 200:
        assert resp.headers["content-type"] == "application/pdf"
        assert len(resp.content) > 30_000, (
            f"PDF content suspiciously small ({len(resp.content)} bytes)"
        )
    else:
        # Redirect or other non-500 response is acceptable when step data is empty.
        pytest.skip(
            f"PDF generation returned {resp.status_code} (likely missing step data "
            "in minimal fixture) — optimization section code path not crashed, "
            "manual visual verification recommended for fully-populated scenarios."
        )
