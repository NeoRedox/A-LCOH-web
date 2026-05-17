"""Integration tests for optimization report PNG endpoints.

Follows the same pattern as test_api_keys_router.py:
- Local db_session fixture (own engine, rollback-on-teardown)
- client_authed_as fixture overriding get_current_user + get_db on the main app
- All data setup goes through db_session (no async_session_factory) to stay
  within the same event loop and avoid asyncpg pool/loop mismatch errors.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(N) for setup, O(1) per assertion
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db import get_db
from app.dependencies.auth import get_current_user
from app.main import app
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario import Scenario
from app.models.subscription import Subscription
from app.models.tier import Tier
from app.models.user import User


# ---------------------------------------------------------------------------
# Fixtures — function-scope to avoid event-loop conflicts (matches all other
# integration tests in this directory, which omit loop_scope=module).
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
def client_authed_as(db_session):
    """Return a callable that pins both get_db and get_current_user and yields
    an ASGITransport.  Clears dependency overrides on teardown.

    Pattern mirrors test_api_keys_router.py.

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
# Helpers
# ---------------------------------------------------------------------------


async def _setup_optimized_scenario(db: AsyncSession) -> tuple[User, uuid.UUID]:
    """Build user + parent scenario + promoted scenario + completed run + 4 cases
    using an existing session.  Flushes (does not commit) so the objects are
    visible through the same session used by the overridden get_db dependency.
    Returns (user_orm_object, promoted_scenario_id).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N = number of mesh cases inserted
    """
    user = User(
        email=f"opt-e-{uuid.uuid4()}@example.com",
        password_hash="x",
        is_active=True,
    )
    db.add(user)
    await db.flush()

    parent = Scenario(user_id=user.id, name="parent")
    db.add(parent)
    await db.flush()

    promoted = Scenario(
        user_id=user.id,
        name="optimum",
        parent_scenario_id=parent.id,
        status="finished",
    )
    db.add(promoted)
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
        ("Gore 80",    30.0, 5, 4),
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


async def test_optimization_chart_png_returns_image(
    db_session, client_authed_as,
) -> None:
    """GET /scenarios/{id}/optimization-charts/voxel_3d.png returns PNG + cache headers.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    user, scenario_id = await _setup_optimized_scenario(db_session)
    transport = client_authed_as(user)

    async with AsyncClient(transport=transport, base_url="http://t") as c:
        resp = await c.get(f"/scenarios/{scenario_id}/optimization-charts/voxel_3d.png")

    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "image/png"
    cache_control = resp.headers.get("cache-control", "")
    assert "max-age=31536000" in cache_control, f"cache-control={cache_control!r}"
    assert resp.headers.get("etag"), "ETag header missing"
    assert len(resp.content) > 1000, "PNG content suspiciously small"


async def test_optimization_chart_png_404_for_normal_scenario(
    db_session, client_authed_as,
) -> None:
    """Non-optimized scenario returns 404 for chart endpoints.

    Uses db_session (same fixture engine as client_authed_as) to avoid
    cross-event-loop issues when mixing async_session_factory with
    function-scoped event loops.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    user = User(
        email=f"normal-{uuid.uuid4()}@example.com",
        password_hash="x",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    sc = Scenario(user_id=user.id, name="normal")
    db_session.add(sc)
    await db_session.flush()

    transport = client_authed_as(user)
    async with AsyncClient(transport=transport, base_url="http://t") as c:
        resp = await c.get(f"/scenarios/{sc.id}/optimization-charts/voxel_3d.png")

    assert resp.status_code == 404, resp.text


async def test_optimization_chart_png_404_for_unknown_chart_name(
    db_session, client_authed_as,
) -> None:
    """Unknown chart name returns 404 before any DB lookup.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    # Use a bare UUID — the chart_name guard fires before get_scenario is called,
    # so no DB setup is required for this test path.
    fake_scenario_id = uuid.uuid4()
    user = User(
        email=f"u-{uuid.uuid4()}@example.com",
        password_hash="x",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    transport = client_authed_as(user)

    async with AsyncClient(transport=transport, base_url="http://t") as c:
        resp = await c.get(
            f"/scenarios/{fake_scenario_id}/optimization-charts/nonexistent_chart.png"
        )

    assert resp.status_code == 404, resp.text


async def test_optimization_mesh_csv_free_tier_redirects(
    db_session, client_authed_as,
) -> None:
    """Free tier (no active subscription) hits 303 redirect with premium upsell query param.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    user, scenario_id = await _setup_optimized_scenario(db_session)
    transport = client_authed_as(user)

    async with AsyncClient(transport=transport, base_url="http://t") as c:
        resp = await c.get(
            f"/scenarios/{scenario_id}/optimization-mesh.csv",
            follow_redirects=False,
        )

    assert resp.status_code == 303, resp.text
    assert "error=premium_required" in resp.headers["location"]


async def test_optimization_mesh_csv_paid_returns_csv(
    db_session, client_authed_as,
) -> None:
    """Active paid subscription downloads CSV with expected columns and row count.

    Builds a paid tier + active subscription inline (no external fixture needed)
    following the same session-flush pattern as the rest of this file.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N = mesh cases in the run
    """
    user, scenario_id = await _setup_optimized_scenario(db_session)

    # Build a non-free Tier and an active Subscription for this user so that
    # get_user_active_tier returns a non-None result with slug != "free".
    paid_tier = Tier(
        slug="pro",
        name="Pro",
        price_usd_month=29.0,
        rank=10,
        is_active=True,
    )
    db_session.add(paid_tier)
    await db_session.flush()

    subscription = Subscription(
        user_id=user.id,
        tier_id=paid_tier.id,
        status="active",
        current_period_end=datetime.now(timezone.utc) + timedelta(days=30),
    )
    db_session.add(subscription)
    await db_session.flush()

    transport = client_authed_as(user)

    async with AsyncClient(transport=transport, base_url="http://t") as c:
        resp = await c.get(f"/scenarios/{scenario_id}/optimization-mesh.csv")

    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    body = resp.text
    first_line = body.splitlines()[0]
    for col in [
        "case_id",
        "membrane_name",
        "cathode_pressure_bar",
        "n_stacks_per_train",
        "n_trains",
        "n_total_stacks",
        "lcoh_usd_per_kg",
        "nav_musd",
        "electricity_LCOH_contribution",
    ]:
        assert col in first_line, f"Expected column {col!r} in CSV header: {first_line!r}"
    # 4 cases + header row
    assert len(body.splitlines()) == 5, f"Expected 5 lines (header + 4 cases), got {len(body.splitlines())}"


async def test_csv_zip_includes_optimization_folder(
    db_session, client_authed_as,
) -> None:
    """Paid + optimized scenario -> CSV ZIP has optimization/ folder with 3 files.

    Verifies that download_csvs_zip appends mesh_points.csv, run_summary.csv and
    top_5_comparison.csv under an ``optimization/`` prefix when the scenario was
    promoted from a completed optimization run.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N = mesh cases in the run
    """
    import io
    import zipfile

    user, scenario_id = await _setup_optimized_scenario(db_session)

    # Build a non-free Tier + active Subscription so get_user_active_tier
    # returns slug != "free" (mirrors test_optimization_mesh_csv_paid_returns_csv).
    paid_tier = Tier(
        slug="pro",
        name="Pro",
        price_usd_month=29.0,
        rank=10,
        is_active=True,
    )
    db_session.add(paid_tier)
    await db_session.flush()

    sub = Subscription(
        user_id=user.id,
        tier_id=paid_tier.id,
        status="active",
        current_period_end=datetime.now(timezone.utc) + timedelta(days=30),
    )
    db_session.add(sub)
    await db_session.flush()

    transport = client_authed_as(user)

    async with AsyncClient(transport=transport, base_url="http://t") as c:
        resp = await c.get(f"/scenarios/{scenario_id}/csvs")

    assert resp.status_code == 200, resp.text
    zf = zipfile.ZipFile(io.BytesIO(resp.content))
    names = zf.namelist()
    assert "optimization/mesh_points.csv" in names, f"mesh_points.csv missing; zip contains: {names}"
    assert "optimization/run_summary.csv" in names, f"run_summary.csv missing; zip contains: {names}"
    assert "optimization/top_5_comparison.csv" in names, f"top_5_comparison.csv missing; zip contains: {names}"


# ---------------------------------------------------------------------------
# Step 6 rendering tests (Task 12)
# ---------------------------------------------------------------------------


async def _setup_step6_scenario(
    db: AsyncSession,
    *,
    include_optimization: bool,
) -> tuple[User, uuid.UUID]:
    """Build a minimal scenario whose step 6 is viewable.

    Creates user + scenario + 6 ScenarioStep rows (step 6 with status='locked').
    When include_optimization is True, also adds an OptimizationRun + 4 cases
    that promote this scenario.  Returns (user_orm_object, scenario_id).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) where N = number of steps + optional cases
    """
    from app.models.scenario_step import ScenarioStep

    user = User(
        email=f"s6-{uuid.uuid4()}@example.com",
        password_hash="x",
        is_active=True,
    )
    db.add(user)
    await db.flush()

    scenario = Scenario(
        user_id=user.id,
        name="step6-test",
        status="finished",
        current_step=6,
    )
    db.add(scenario)
    await db.flush()

    # Create all 6 step rows so get_step(db, scenario.id, 6) does not return None.
    for n in range(1, 7):
        db.add(ScenarioStep(
            scenario_id=scenario.id,
            step_number=n,
            status="locked",
            input_snapshot={},
            output_summary={},
        ))
    await db.flush()

    if include_optimization:
        # OptimizationRun belonging to scenario itself (scenario IS the promoted one).
        parent = Scenario(user_id=user.id, name="parent-for-opt")
        db.add(parent)
        await db.flush()

        run = OptimizationRun(
            scenario_id=parent.id,
            objective="min_lcoh",
            status="completed",
            promoted_scenario_id=scenario.id,
            completed_at=datetime(2026, 5, 17, tzinfo=None),
            total_cases=4,
            completed_cases=4,
        )
        db.add(run)
        await db.flush()

        for i, (membrane, pressure, n_stacks, n_trains) in enumerate([
            ("Nafion 212", 30.0, 5, 4),
            ("Nafion 212", 30.0, 10, 4),
            ("Gore 80",    30.0, 5, 4),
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

    return user, scenario.id


async def test_step6_renders_optimization_section_when_optimized(
    db_session, client_authed_as,
) -> None:
    """Optimized scenario step 6 contains the 3 optimization cards + mesh data script tag.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    user, scenario_id = await _setup_step6_scenario(db_session, include_optimization=True)
    transport = client_authed_as(user)

    async with AsyncClient(transport=transport, base_url="http://t") as c:
        resp = await c.get(f"/scenarios/{scenario_id}/steps/6")

    assert resp.status_code == 200, resp.text
    html = resp.text
    assert "Optimization Report" in html, "Optimization Report heading not found"
    assert 'id="optimization-plotly-3d"' in html, "Plotly 3D container div not found"
    assert "Top" in html, "Top-N card heading not found"
    # Verify the mesh data JSON is embedded for Plotly
    assert 'id="optimization-mesh-data"' in html, "Mesh data script tag not found"
    # Verify at least one plotly script tag appears
    assert "plotly" in html.lower(), "Plotly script reference not found"


async def test_step6_normal_scenario_has_no_optimization_section(
    db_session, client_authed_as,
) -> None:
    """Normal (non-optimized) scenario step 6 does NOT render optimization markers.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    user, scenario_id = await _setup_step6_scenario(db_session, include_optimization=False)
    transport = client_authed_as(user)

    async with AsyncClient(transport=transport, base_url="http://t") as c:
        resp = await c.get(f"/scenarios/{scenario_id}/steps/6")

    # If the page rendered (200), optimization markers must be absent.
    if resp.status_code == 200:
        assert "Optimization Report" not in resp.text, \
            "Optimization Report section appeared in non-optimized scenario"
        assert 'id="optimization-plotly-3d"' not in resp.text, \
            "Plotly 3D container appeared in non-optimized scenario"
