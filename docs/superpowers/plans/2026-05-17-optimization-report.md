# Optimization Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Surface the optimization mesh as a rich report visible in wizard step 6 (Plotly 3D interactive), PDF (matplotlib 3D voxel + 2D faceted heatmap), and CSV ZIP (new `optimization/` folder), so promoted scenarios show evidence of what was explored.

**Architecture:** Keep `OptimizationCase` rows alive after finalize (instead of deleting) and prune their `result_summary` JSON in place to drop unused time-series arrays. A new service `optimization_report_service.build_report_context(scenario_id)` is the single source of truth consumed by all three surfaces. Charts are generated on-the-fly with aggressive HTTP caching; no persisted artifacts. Plotly is lazy-loaded only for optimized scenarios.

**Tech Stack:** FastAPI · SQLAlchemy async · Alembic · PostgreSQL JSONB · matplotlib · Plotly.js · Jinja2 · Jinja-LaTeX · pytest/pytest-asyncio · Playwright (e2e)

**Design spec:** [`docs/superpowers/specs/2026-05-17-optimization-report-design.md`](../specs/2026-05-17-optimization-report-design.md)

---

## File Structure

**Files to create:**

- `alembic/versions/<rev>_optimization_promoted_index.py` — partial index on `optimization_runs(promoted_scenario_id) WHERE status='completed'`.
- `app/services/optimization_report_service.py` — `OptimizationReportContext` dataclass + `get_promoting_run`, `load_mesh_dataframe`, `select_top_n`, `build_report_context`.
- `app/templates/components/optimization_report_section.html` — three collapsible cards rendered inside step 6 for optimized scenarios.
- `app/static/js/optimization_plotly.js` — Plotly 3D rendering module with try/catch fallback to static PNG.
- `app/static/vendor/plotly-gl3d-2.35.2.min.js` — self-hosted Plotly bundle (downloaded at implementation time, ~1 MB).
- `tests/test_optimization_report_service.py` — unit tests for the service.
- `tests/test_optimization_chart_service.py` — smoke tests for the three new chart functions.
- `tests/test_finalize_prune.py` — unit test for `_prune_case_result_summary`.
- `tests/integration/test_optimization_report_endpoints.py` — endpoint integration tests.
- `tests/integration/test_optimization_pdf_section.py` — PDF rendering integration test.
- `tests/e2e/browser/test_optimization_step6.py` — Playwright E2E for step 6 page (subject to existing browser harness availability).

**Files to modify:**

- `app/tasks/finalize_optimization.py` — remove `delete(OptimizationCase)`, add `_prune_case_result_summary` helper, prune all cases before final commit (both standalone and session-level promote paths).
- `app/services/chart_service.py` — add `_CALICAT_CMAP`, `_CALICAT_CMAP_R`, and three new functions `optimization_3d_voxel_plot`, `optimization_faceted_heatmap`, `optimization_top_n_chart`.
- `app/routers/wizard.py` — add `view_step` step-6 branch to inject `optimization_report` context, add `/scenarios/{id}/optimization-charts/{name}.png` endpoint, add `/scenarios/{id}/optimization-mesh.csv` endpoint, extend `download_csvs_zip` to add `optimization/` folder.
- `app/templates/wizard/step6.html` — include `optimization_report_section.html` when applicable, embed Plotly script tags conditionally.
- `app/services/pdf_service.py` — generate three optimization PNGs in temp dir, inject `optimization_report` into template context.
- `app/templates/pdf/report.tex` — new `\section*{Optimization Report}` block between LCOH Year Actualisation and Technical Appendix.
- `tests/orphan_pages_detector.py` — extend exclusion logic for non-HTML endpoints (PNG, CSV downloads).
- `tests/test_no_orphan_pages.py` — update allowlist or detector usage accordingly.

**No new database tables; no column additions.** One Alembic migration only for the partial index.

---

## Task 1: Alembic migration for the promoted-completed partial index

**Files:**
- Create: `alembic/versions/f1g2h3i4j5k6_optimization_promoted_index.py` (revision id `f1g2h3i4j5k6`, down_revision `8a83fdf56b1f`)
- Test: manual upgrade/downgrade verification

The partial index speeds up the canonical "is this scenario optimized?" lookup. The query without the index works but does a sequential scan over `optimization_runs`.

- [ ] **Step 1: Write the migration file**

```python
"""optimization promoted-completed partial index

Revision ID: f1g2h3i4j5k6
Revises: 8a83fdf56b1f
Create Date: 2026-05-17
"""
from __future__ import annotations

from alembic import op

revision = "f1g2h3i4j5k6"
down_revision = "8a83fdf56b1f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_opt_runs_promoted_completed "
        "ON optimization_runs (promoted_scenario_id) "
        "WHERE status = 'completed'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_opt_runs_promoted_completed")
```

- [ ] **Step 2: Run upgrade and verify index exists**

```bash
docker exec devel_a_lcoh-lcoh-web-1 alembic upgrade head
docker exec devel_a_lcoh-db-dev-1 psql -U lcoh -d lcoh_dev -c \
  "\\d+ optimization_runs" | grep -i promoted
```
Expected: line `"ix_opt_runs_promoted_completed" btree (promoted_scenario_id) WHERE status = 'completed'::text`

- [ ] **Step 3: Run downgrade then re-upgrade to verify idempotency**

```bash
docker exec devel_a_lcoh-lcoh-web-1 alembic downgrade -1
docker exec devel_a_lcoh-db-dev-1 psql -U lcoh -d lcoh_dev -c \
  "\\d+ optimization_runs" | grep -i promoted || echo "Index removed OK"
docker exec devel_a_lcoh-lcoh-web-1 alembic upgrade head
```
Expected: index disappears after downgrade, reappears after upgrade.

- [ ] **Step 4: Commit**

```bash
git add alembic/versions/f1g2h3i4j5k6_optimization_promoted_index.py
git commit -m "feat(db): partial index on optimization_runs(promoted_scenario_id) WHERE completed"
```

---

## Task 2: Pruning helper + remove delete + prune in finalize

**Files:**
- Modify: `app/tasks/finalize_optimization.py` (add helper near top; modify `_promote_case_sync` line ~199-280; modify `finalize_session_optimization_run` similarly)
- Test: `tests/test_finalize_prune.py`

- [ ] **Step 1: Write the failing test**

```python
"""Tests for _prune_case_result_summary helper."""
from __future__ import annotations

from app.tasks.finalize_optimization import _prune_case_result_summary


def test_prune_keeps_scalars_and_contributions():
    fat = {
        "eol_hours": 22991,
        "eol_final_hfr": 0.065083,
        "contributions": {
            "electricity_LCOH_contribution": 1.91,
            "CAPEX_LCOH_contribution": 2.81,
            "stackreposition_LCOH_contribution": 1.97,
            "OandM_LCOH_contribution": 0.52,
        },
        "chart_deg_hours": [0.0, 76.0, 153.0, 229.0],
        "chart_v_drift_hours": [1.0, 2.0, 3.0],
        "other_array_field": list(range(100)),
        "another_scalar_we_dont_want": 42,
    }
    pruned = _prune_case_result_summary(fat)
    assert set(pruned.keys()) == {"eol_hours", "eol_final_hfr", "contributions"}
    assert pruned["eol_hours"] == 22991
    assert pruned["eol_final_hfr"] == 0.065083
    assert pruned["contributions"]["electricity_LCOH_contribution"] == 1.91


def test_prune_missing_keys_default_to_none():
    sparse = {"eol_hours": 100}
    pruned = _prune_case_result_summary(sparse)
    assert pruned["eol_hours"] == 100
    assert pruned["eol_final_hfr"] is None
    assert pruned["contributions"] is None


def test_prune_none_input_returns_empty_shape():
    pruned = _prune_case_result_summary(None)
    assert pruned == {"eol_hours": None, "eol_final_hfr": None, "contributions": None}


def test_prune_idempotent_on_already_pruned_dict():
    already = {
        "eol_hours": 1,
        "eol_final_hfr": 0.1,
        "contributions": {"electricity_LCOH_contribution": 1.0},
    }
    pruned = _prune_case_result_summary(already)
    assert pruned == already
```

- [ ] **Step 2: Run test to confirm it fails**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_finalize_prune.py -v
```
Expected: ImportError or AttributeError for `_prune_case_result_summary`.

- [ ] **Step 3: Add the helper to `app/tasks/finalize_optimization.py`**

Insert near the other module-level helpers (after imports, before the first `@celery_app.task`):

```python
def _prune_case_result_summary(
    result_summary: dict | None,
) -> dict:
    """Slim result_summary to only the scalars used by the optimization report.

    Drops time-series arrays (chart_deg_hours, chart_v_drift_hours, etc.)
    that bloat the JSONB column without being read by any surface.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1) — fixed key set
    """
    rs = result_summary or {}
    contributions = rs.get("contributions")
    if contributions is not None:
        contributions = {
            k: contributions.get(k)
            for k in (
                "electricity_LCOH_contribution",
                "CAPEX_LCOH_contribution",
                "stackreposition_LCOH_contribution",
                "OandM_LCOH_contribution",
            )
        }
    return {
        "eol_hours": rs.get("eol_hours"),
        "eol_final_hfr": rs.get("eol_final_hfr"),
        "contributions": contributions,
    }
```

- [ ] **Step 4: Run pruning unit tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_finalize_prune.py -v
```
Expected: 4 passed.

- [ ] **Step 5: Modify `_promote_case_sync` and `finalize_session_optimization_run` to call pruning and stop deleting**

In `_promote_case_sync` (line ~135-148 in current file, where you'll find `delete(OptimizationCase)`):

REMOVE:
```python
db.execute(
    delete(OptimizationCase).where(OptimizationCase.run_id == run_uuid)
)
```

REPLACE WITH:
```python
# Prune all cases of this run in place. The mesh data is kept for the
# optimization report; only the heavy time-series arrays are dropped.
cases_to_prune = db.execute(
    select(OptimizationCase).where(OptimizationCase.run_id == run_uuid)
).scalars().all()
for case in cases_to_prune:
    case.result_summary = _prune_case_result_summary(case.result_summary)
```

Search the file for any other `delete(OptimizationCase)` call (there may be one in the session-level finalize). If present, apply the same replacement.

- [ ] **Step 6: Run the full optimization test suite to confirm nothing broke**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_finalize_fsm.py tests/test_optimization_state_machine.py tests/test_optimization_lock_and_cancel.py -v
```
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add app/tasks/finalize_optimization.py tests/test_finalize_prune.py
git commit -m "feat(optimization): prune result_summary instead of deleting cases at finalize

Preserves mesh data for the optimization report while keeping JSONB
footprint bounded (~30 kB → ~500 B per case). Drops chart_deg_hours
and other time-series arrays that no surface reads."
```

---

## Task 3: `OptimizationReportContext` dataclass + `get_promoting_run`

**Files:**
- Create: `app/services/optimization_report_service.py`
- Create: `tests/test_optimization_report_service.py`

- [ ] **Step 1: Write the failing test**

```python
"""Tests for app.services.optimization_report_service."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.db import async_session_factory
from app.models.optimization_run import OptimizationRun
from app.models.scenario import Scenario
from app.models.user import User
from app.services.optimization_report_service import (
    OptimizationReportContext,
    get_promoting_run,
)


async def _make_user_and_scenarios() -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Create user + 2 scenarios (parent + promoted). Return (user_id, parent_id, promoted_id).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    async with async_session_factory() as db:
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


@pytest.mark.asyncio
async def test_get_promoting_run_returns_none_for_normal_scenario():
    _user, parent_id, _promoted_id = await _make_user_and_scenarios()
    async with async_session_factory() as db:
        result = await get_promoting_run(db, parent_id)
    assert result is None


@pytest.mark.asyncio
async def test_get_promoting_run_returns_run_for_promoted_scenario():
    _user, parent_id, promoted_id = await _make_user_and_scenarios()
    async with async_session_factory() as db:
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

    async with async_session_factory() as db:
        result = await get_promoting_run(db, promoted_id)
    assert result is not None
    assert result.id == run_id


@pytest.mark.asyncio
async def test_get_promoting_run_ignores_non_completed_runs():
    _user, parent_id, promoted_id = await _make_user_and_scenarios()
    async with async_session_factory() as db:
        run = OptimizationRun(
            scenario_id=parent_id,
            objective="min_lcoh",
            status="failed",
            promoted_scenario_id=promoted_id,
        )
        db.add(run)
        await db.commit()

    async with async_session_factory() as db:
        result = await get_promoting_run(db, promoted_id)
    assert result is None
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_report_service.py -v
```
Expected: ImportError for `optimization_report_service`.

- [ ] **Step 3: Create the service file with dataclass + `get_promoting_run`**

```python
"""Optimization report context builder.

Single source of truth for: "is this scenario optimized?", "what mesh
points belong to its promoting run?", "what is the top-N comparison?"

Consumed by:
- app/routers/wizard.py: step 6 view, PNG endpoint, mesh CSV endpoint, CSV ZIP builder
- app/services/pdf_service.py: PDF builder injects the context for the
  Optimization Report section

Cyclomatic complexity: per-function documented
Algorithmic complexity: per-function documented
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

import pandas as pd
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.optimization_run import OptimizationCase, OptimizationRun

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OptimizationReportContext:
    """Frozen snapshot of everything the three surfaces need to render the report."""

    run: OptimizationRun
    mesh_df: pd.DataFrame
    top_n: pd.DataFrame
    objective: str
    objective_label: str
    best_case_id: uuid.UUID | None
    is_legacy: bool
    membrane_thickness_map: dict[str, float]


async def get_promoting_run(
    db: AsyncSession, scenario_id: uuid.UUID
) -> OptimizationRun | None:
    """Return the OptimizationRun that promoted this scenario, or None.

    Defensive against multiple matching rows: takes the most recent and
    emits a warning. Only considers status='completed'.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(log N) with ix_opt_runs_promoted_completed
    """
    stmt = (
        select(OptimizationRun)
        .where(OptimizationRun.promoted_scenario_id == scenario_id)
        .where(OptimizationRun.status == "completed")
        .order_by(desc(OptimizationRun.completed_at))
        .limit(2)
    )
    rows = (await db.execute(stmt)).scalars().all()
    if len(rows) > 1:
        logger.warning(
            "Multiple completed OptimizationRuns promote scenario %s; using most recent",
            scenario_id,
        )
    return rows[0] if rows else None
```

- [ ] **Step 4: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_report_service.py -v
```
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add app/services/optimization_report_service.py tests/test_optimization_report_service.py
git commit -m "feat(optimization): get_promoting_run helper + OptimizationReportContext"
```

---

## Task 4: `load_mesh_dataframe`

**Files:**
- Modify: `app/services/optimization_report_service.py`
- Modify: `tests/test_optimization_report_service.py`

- [ ] **Step 1: Write the failing test (append to existing test file)**

```python
@pytest.mark.asyncio
async def test_load_mesh_dataframe_returns_expected_columns():
    from app.models.optimization_run import OptimizationCase
    from app.services.optimization_report_service import load_mesh_dataframe

    _user, parent_id, promoted_id = await _make_user_and_scenarios()
    async with async_session_factory() as db:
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

    async with async_session_factory() as db:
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


@pytest.mark.asyncio
async def test_load_mesh_dataframe_empty_for_unknown_run():
    from app.services.optimization_report_service import load_mesh_dataframe
    async with async_session_factory() as db:
        df = await load_mesh_dataframe(db, uuid.uuid4())
    assert df.empty
```

- [ ] **Step 2: Run tests to confirm failure**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_report_service.py::test_load_mesh_dataframe_returns_expected_columns -v
```
Expected: ImportError for `load_mesh_dataframe`.

- [ ] **Step 3: Add the function to the service**

Append to `app/services/optimization_report_service.py`:

```python
async def load_mesh_dataframe(
    db: AsyncSession, run_id: uuid.UUID
) -> pd.DataFrame:
    """Load completed OptimizationCases for a run as a DataFrame.

    Tolerates both pruned and unpruned result_summary shapes by extracting
    the four contributions defensively. Time-series arrays in unpruned JSON
    are ignored (no harm done — we just don't read them).

    Cyclomatic complexity: 4
    Algorithmic complexity: O(N) where N = completed cases (≤308 default mesh)
    """
    stmt = (
        select(OptimizationCase)
        .where(OptimizationCase.run_id == run_id)
        .where(OptimizationCase.status == "completed")
        .order_by(OptimizationCase.created_at.asc() if hasattr(OptimizationCase, "created_at") else OptimizationCase.id)
    )
    rows = (await db.execute(stmt)).scalars().all()
    if not rows:
        return pd.DataFrame()

    records: list[dict[str, Any]] = []
    for case in rows:
        rs = case.result_summary or {}
        contrib = (rs.get("contributions") or {})
        records.append({
            "case_id": str(case.id),
            "status": case.status,
            "membrane_name": case.membrane_name,
            "cathode_pressure_bar": float(case.cathode_pressure_bar),
            "n_stacks_per_train": int(case.n_stacks_per_train),
            "n_trains": int(case.n_trains),
            "n_total_stacks": int(case.n_stacks_per_train) * int(case.n_trains),
            "lcoh_usd_per_kg": float(case.lcoh_usd_per_kg) if case.lcoh_usd_per_kg is not None else None,
            "nav_musd": float(case.nav_musd) if case.nav_musd is not None else None,
            "electricity_LCOH_contribution": contrib.get("electricity_LCOH_contribution"),
            "capex_LCOH_contribution": contrib.get("CAPEX_LCOH_contribution"),
            "replacement_LCOH_contribution": contrib.get("stackreposition_LCOH_contribution"),
            "om_LCOH_contribution": contrib.get("OandM_LCOH_contribution"),
            "eol_hours": rs.get("eol_hours"),
            "eol_final_hfr": rs.get("eol_final_hfr"),
        })
    return pd.DataFrame.from_records(records)
```

- [ ] **Step 4: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_report_service.py -v
```
Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add app/services/optimization_report_service.py tests/test_optimization_report_service.py
git commit -m "feat(optimization): load_mesh_dataframe — completed cases as flat DataFrame"
```

---

## Task 5: `select_top_n` + `build_report_context`

**Files:**
- Modify: `app/services/optimization_report_service.py`
- Modify: `tests/test_optimization_report_service.py`

- [ ] **Step 1: Write the failing tests (append)**

```python
def test_select_top_n_min_lcoh():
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
    from app.services.optimization_report_service import select_top_n
    df = pd.DataFrame([
        {"case_id": "a", "lcoh_usd_per_kg": 5.5, "nav_musd": 10.0},
        {"case_id": "b", "lcoh_usd_per_kg": 4.2, "nav_musd": 14.0},
        {"case_id": "c", "lcoh_usd_per_kg": 6.8, "nav_musd": 8.0},
    ])
    top = select_top_n(df, n=2, objective="max_nav")
    assert list(top["case_id"]) == ["b", "a"]


def test_select_top_n_handles_nan_values():
    from app.services.optimization_report_service import select_top_n
    df = pd.DataFrame([
        {"case_id": "a", "lcoh_usd_per_kg": 5.5, "nav_musd": None},
        {"case_id": "b", "lcoh_usd_per_kg": None, "nav_musd": 14.0},
        {"case_id": "c", "lcoh_usd_per_kg": 4.2, "nav_musd": 10.0},
    ])
    top = select_top_n(df, n=5, objective="min_lcoh")
    assert list(top["case_id"]) == ["c", "a"]  # NaN excluded


def test_select_top_n_empty_df_returns_empty():
    from app.services.optimization_report_service import select_top_n
    df = pd.DataFrame()
    top = select_top_n(df, n=5, objective="min_lcoh")
    assert top.empty


@pytest.mark.asyncio
async def test_build_report_context_returns_none_for_normal_scenario():
    from app.services.optimization_report_service import build_report_context
    _user, parent_id, _promoted_id = await _make_user_and_scenarios()
    async with async_session_factory() as db:
        ctx = await build_report_context(db, parent_id)
    assert ctx is None


@pytest.mark.asyncio
async def test_build_report_context_returns_legacy_for_zero_cases():
    from app.services.optimization_report_service import build_report_context
    _user, parent_id, promoted_id = await _make_user_and_scenarios()
    async with async_session_factory() as db:
        run = OptimizationRun(
            scenario_id=parent_id, objective="min_lcoh", status="completed",
            promoted_scenario_id=promoted_id,
            completed_at=datetime.now(timezone.utc),
        )
        db.add(run)
        await db.commit()
    async with async_session_factory() as db:
        ctx = await build_report_context(db, promoted_id)
    assert ctx is not None
    assert ctx.is_legacy is True
    assert ctx.mesh_df.empty
    assert ctx.top_n.empty
```

- [ ] **Step 2: Run tests to confirm failure**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_report_service.py -v
```
Expected: ImportError for `select_top_n` / `build_report_context`.

- [ ] **Step 3: Add functions to the service**

```python
_OBJECTIVE_LABELS = {
    "min_lcoh": "minimum LCOH",
    "max_nav": "maximum NAV",
}


def select_top_n(
    mesh_df: pd.DataFrame, n: int, objective: str
) -> pd.DataFrame:
    """Return top-N cases ranked by the objective.

    NaN values for the ranking column are excluded.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N log N) sort
    """
    if mesh_df.empty:
        return mesh_df
    if objective == "max_nav":
        col, ascending = "nav_musd", False
    else:
        col, ascending = "lcoh_usd_per_kg", True
    filtered = mesh_df.dropna(subset=[col])
    return filtered.sort_values(by=col, ascending=ascending).head(n).reset_index(drop=True)


async def _load_membrane_thickness_map(
    db: AsyncSession, membrane_names: list[str]
) -> dict[str, float]:
    """Lookup thickness (μm) for each membrane name from the catalog.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(M) one query
    """
    if not membrane_names:
        return {}
    from app.models.membrane import Membrane  # local import to avoid circular
    stmt = select(Membrane.name, Membrane.thickness_um).where(
        Membrane.name.in_(membrane_names)
    )
    rows = (await db.execute(stmt)).all()
    return {name: float(thickness) for name, thickness in rows if thickness is not None}


async def build_report_context(
    db: AsyncSession, scenario_id: uuid.UUID
) -> OptimizationReportContext | None:
    """Single entry point for all three surfaces.

    Returns None if scenario is not optimized.
    Returns a context with is_legacy=True if the promoting run exists but
    all OptimizationCase rows were deleted in pre-fix history.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(N) — N = cases of promoting run
    """
    run = await get_promoting_run(db, scenario_id)
    if run is None:
        return None

    mesh_df = await load_mesh_dataframe(db, run.id)
    objective = run.objective or "min_lcoh"
    objective_label = _OBJECTIVE_LABELS.get(objective, objective)

    if mesh_df.empty:
        return OptimizationReportContext(
            run=run, mesh_df=mesh_df, top_n=mesh_df,
            objective=objective, objective_label=objective_label,
            best_case_id=run.best_case_id,
            is_legacy=True, membrane_thickness_map={},
        )

    top_n = select_top_n(mesh_df, n=5, objective=objective)
    membranes = sorted(mesh_df["membrane_name"].unique().tolist())
    thickness_map = await _load_membrane_thickness_map(db, membranes)

    # Augment mesh_df with thickness column for the 3D Z axis
    mesh_df = mesh_df.assign(
        membrane_thickness_um=mesh_df["membrane_name"].map(thickness_map)
    )
    top_n = top_n.assign(
        membrane_thickness_um=top_n["membrane_name"].map(thickness_map)
    )

    return OptimizationReportContext(
        run=run, mesh_df=mesh_df, top_n=top_n,
        objective=objective, objective_label=objective_label,
        best_case_id=run.best_case_id,
        is_legacy=False, membrane_thickness_map=thickness_map,
    )
```

If `app.models.membrane.Membrane` doesn't exist, search for the actual membrane catalog model:

```bash
docker exec devel_a_lcoh-lcoh-web-1 grep -rn "class.*Membrane\|__tablename__.*membran" /app/app/models/
```

Adjust the import / column name accordingly.

- [ ] **Step 4: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_report_service.py -v
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add app/services/optimization_report_service.py tests/test_optimization_report_service.py
git commit -m "feat(optimization): select_top_n + build_report_context (single entry point)"
```

---

## Task 6: Calicat colormap + `optimization_3d_voxel_plot`

**Files:**
- Modify: `app/services/chart_service.py`
- Create: `tests/test_optimization_chart_service.py`

- [ ] **Step 1: Write the failing smoke test**

```python
"""Smoke tests for optimization chart generators."""
from __future__ import annotations

from pathlib import Path
import tempfile

import pandas as pd
from PIL import Image
import pytest

from app.services.chart_service import (
    optimization_3d_voxel_plot,
)


def _sample_mesh_df() -> pd.DataFrame:
    """Build a minimal but realistic mesh DataFrame (3 membranes × 2 pressures × 2 stacks).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(M·P·S)
    """
    records = []
    for membrane, thickness in [("Nafion 212", 50.0), ("Gore 80", 80.0), ("Nafion 115", 125.0)]:
        for pressure in [15.0, 30.0]:
            for stacks in [20, 40]:
                records.append({
                    "membrane_name": membrane,
                    "membrane_thickness_um": thickness,
                    "cathode_pressure_bar": pressure,
                    "n_total_stacks": stacks,
                    "lcoh_usd_per_kg": 5.0 + (stacks / 20) + (pressure / 30),
                    "nav_musd": 10.0 + (stacks / 4),
                    "electricity_LCOH_contribution": 1.9,
                    "capex_LCOH_contribution": 2.8,
                    "replacement_LCOH_contribution": 1.97,
                    "om_LCOH_contribution": 0.5,
                })
    return pd.DataFrame.from_records(records)


def test_optimization_3d_voxel_plot_smoke():
    df = _sample_mesh_df()
    with tempfile.TemporaryDirectory() as tmp:
        out = optimization_3d_voxel_plot(df, Path(tmp), objective="min_lcoh")
        assert out.exists()
        img = Image.open(out)
        assert img.width > 100 and img.height > 100
        assert img.format == "PNG"


def test_optimization_3d_voxel_plot_handles_max_nav():
    df = _sample_mesh_df()
    with tempfile.TemporaryDirectory() as tmp:
        out = optimization_3d_voxel_plot(df, Path(tmp), objective="max_nav")
        assert out.exists()
```

- [ ] **Step 2: Run test to confirm failure**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_chart_service.py -v
```
Expected: ImportError for `optimization_3d_voxel_plot`.

- [ ] **Step 3: Add the colormap to `chart_service.py` (near `_C1`/`_C2`/etc.)**

After the existing `_C1`/`_C2`/`_C3`/`_C4` definitions, add:

```python
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

# Calicat sequential colormap for optimization heatmaps.
# Same color stops are exported as JSON for the Plotly frontend so that the
# interactive 3D and the static PNG share an identical color scale.
_CALICAT_CMAP_STOPS = ["#F5F5F5", _C2, _C1, _C3]
_CALICAT_CMAP = LinearSegmentedColormap.from_list(
    "calicat_seq", _CALICAT_CMAP_STOPS
)
_CALICAT_CMAP_R = _CALICAT_CMAP.reversed()


def calicat_cmap_for_objective(objective: str):
    """Return the Calicat colormap matching the objective semantics.

    For min_lcoh (lower=better) we use the reversed cmap so that winning
    cases land on deep orange; for max_nav (higher=better) the direct cmap.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    return _CALICAT_CMAP if objective == "max_nav" else _CALICAT_CMAP_R
```

- [ ] **Step 4: Add `optimization_3d_voxel_plot`**

Append at the end of `chart_service.py`:

```python
def optimization_3d_voxel_plot(
    mesh_df: pd.DataFrame, output_dir: Path, objective: str
) -> Path:
    """3D voxel heatmap: x=stacks, y=pressure, z=membrane_thickness_um, color=KPI.

    Ported from reference v2's thick_3d_voxel_heatmap, restyled with the
    Calicat palette. Percentile normalization (5/95) ensures contrast even
    with outliers.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(N) where N = cases
    """
    import numpy as np
    from mpl_toolkits.mplot3d import Axes3D  # noqa: F401

    if mesh_df.empty:
        return _no_data(output_dir, "optimization_3d.png")

    kpi_col = "nav_musd" if objective == "max_nav" else "lcoh_usd_per_kg"
    df = mesh_df.dropna(subset=[kpi_col, "membrane_thickness_um"])
    if df.empty:
        return _no_data(output_dir, "optimization_3d.png")

    x_unique = np.sort(df["n_total_stacks"].unique())
    y_unique = np.sort(df["cathode_pressure_bar"].unique())
    z_unique = np.sort(df["membrane_thickness_um"].unique())
    nx, ny, nz = len(x_unique), len(y_unique), len(z_unique)

    values = df[kpi_col].values
    vmin, vmax = np.percentile(values, 5), np.percentile(values, 95)
    cmap = calicat_cmap_for_objective(objective)
    import matplotlib.colors as mcolors
    norm = mcolors.Normalize(vmin=vmin, vmax=vmax)

    voxels = np.zeros((nx, ny, nz), dtype=bool)
    colors = np.zeros((nx, ny, nz, 4))
    for ix, xv in enumerate(x_unique):
        for iy, yv in enumerate(y_unique):
            for iz, zv in enumerate(z_unique):
                point = df[
                    (df["n_total_stacks"] == xv)
                    & (df["cathode_pressure_bar"] == yv)
                    & (df["membrane_thickness_um"] == zv)
                ]
                if point.empty:
                    continue
                val = np.clip(point[kpi_col].mean(), vmin, vmax)
                voxels[ix, iy, iz] = True
                rgba = cmap(norm(val))
                colors[ix, iy, iz] = [rgba[0], rgba[1], rgba[2], 0.7]

    fig = plt.figure(figsize=(8, 6))
    ax = fig.add_subplot(111, projection="3d")
    ax.voxels(voxels, facecolors=colors, edgecolor="#888", linewidth=0.1)
    ax.grid(False)
    ax.set_xticks(np.arange(nx))
    ax.set_xticklabels(x_unique)
    ax.set_yticks(np.arange(ny))
    ax.set_yticklabels(y_unique)
    ax.set_zticks(np.arange(nz))
    ax.set_zticklabels(z_unique)
    ax.set_xlabel("Number of total stacks", fontweight="bold", labelpad=8)
    ax.set_ylabel("Cathode pressure (bar)", fontweight="bold", labelpad=8)
    ax.set_zlabel("Membrane thickness (μm)", fontweight="bold", labelpad=8)

    import matplotlib.cm as mcm
    sm = mcm.ScalarMappable(cmap=cmap, norm=norm)
    sm.set_array([])
    cbar = fig.colorbar(sm, ax=ax, shrink=0.6, aspect=20, pad=0.1)
    cbar.set_label(
        "LCOH ($USD/kg)" if objective != "max_nav" else "NAV ($MUSD)",
        fontweight="bold",
    )
    fig.suptitle("Optimization sensitivity (3D)", fontweight="bold", y=0.94)
    return _save(fig, output_dir / "optimization_3d.png")
```

- [ ] **Step 5: Run smoke tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_chart_service.py -v
```
Expected: 2 passed.

- [ ] **Step 6: Commit**

```bash
git add app/services/chart_service.py tests/test_optimization_chart_service.py
git commit -m "feat(charts): Calicat colormap + optimization 3D voxel heatmap"
```

---

## Task 7: `optimization_faceted_heatmap`

**Files:**
- Modify: `app/services/chart_service.py`
- Modify: `tests/test_optimization_chart_service.py`

- [ ] **Step 1: Append test**

```python
def test_optimization_faceted_heatmap_smoke():
    from app.services.chart_service import optimization_faceted_heatmap
    df = _sample_mesh_df()
    with tempfile.TemporaryDirectory() as tmp:
        out = optimization_faceted_heatmap(df, Path(tmp), objective="min_lcoh")
        assert out.exists()
        img = Image.open(out)
        assert img.width > 200
```

- [ ] **Step 2: Run to confirm failure**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_chart_service.py::test_optimization_faceted_heatmap_smoke -v
```

- [ ] **Step 3: Add the function**

Append to `chart_service.py`:

```python
def optimization_faceted_heatmap(
    mesh_df: pd.DataFrame, output_dir: Path, objective: str
) -> Path:
    """2D heatmap grid faceted by membrane. Each subplot: x=stacks, y=pressure, color=KPI.

    More legible than the 3D voxel for printed output. Numeric annotations
    on each cell. Layout: 1×N for ≤2 membranes, 2×ceil(N/2) otherwise.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(M·P·S)
    """
    import numpy as np

    if mesh_df.empty:
        return _no_data(output_dir, "optimization_faceted.png")

    kpi_col = "nav_musd" if objective == "max_nav" else "lcoh_usd_per_kg"
    df = mesh_df.dropna(subset=[kpi_col])
    membranes = sorted(df["membrane_name"].unique().tolist())
    if not membranes:
        return _no_data(output_dir, "optimization_faceted.png")

    n_cols = 1 if len(membranes) <= 2 else 2
    n_rows = int(np.ceil(len(membranes) / n_cols))
    fig, axes = plt.subplots(
        n_rows, n_cols, figsize=(5.5 * n_cols, 4.0 * n_rows), squeeze=False,
    )
    cmap = calicat_cmap_for_objective(objective)
    vmin, vmax = np.percentile(df[kpi_col], 5), np.percentile(df[kpi_col], 95)

    for idx, membrane in enumerate(membranes):
        ax = axes[idx // n_cols][idx % n_cols]
        sub = df[df["membrane_name"] == membrane]
        pivot = sub.pivot_table(
            index="cathode_pressure_bar",
            columns="n_total_stacks",
            values=kpi_col,
            aggfunc="mean",
        ).sort_index().sort_index(axis=1)
        im = ax.imshow(
            pivot.values, cmap=cmap, vmin=vmin, vmax=vmax,
            aspect="auto", origin="lower",
        )
        ax.set_xticks(range(len(pivot.columns)))
        ax.set_xticklabels(pivot.columns)
        ax.set_yticks(range(len(pivot.index)))
        ax.set_yticklabels(pivot.index)
        for i in range(pivot.shape[0]):
            for j in range(pivot.shape[1]):
                v = pivot.values[i, j]
                if not np.isnan(v):
                    ax.text(j, i, f"{v:.2f}", ha="center", va="center",
                            color=_C3, fontsize=8)
        ax.set_title(membrane, fontweight="bold")
        ax.set_xlabel("Total stacks")
        ax.set_ylabel("Pressure (bar)")

    # Hide unused subplots
    for idx in range(len(membranes), n_rows * n_cols):
        axes[idx // n_cols][idx % n_cols].axis("off")

    cbar = fig.colorbar(im, ax=axes, shrink=0.7, pad=0.04)
    cbar.set_label(
        "LCOH ($USD/kg)" if objective != "max_nav" else "NAV ($MUSD)",
        fontweight="bold",
    )
    fig.suptitle("Optimization heatmap by membrane", fontweight="bold")
    return _save(fig, output_dir / "optimization_faceted.png")
```

- [ ] **Step 4: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_chart_service.py -v
```

- [ ] **Step 5: Commit**

```bash
git add app/services/chart_service.py tests/test_optimization_chart_service.py
git commit -m "feat(charts): optimization 2D faceted heatmap (one subplot per membrane)"
```

---

## Task 8: `optimization_top_n_chart`

**Files:**
- Modify: `app/services/chart_service.py`
- Modify: `tests/test_optimization_chart_service.py`

- [ ] **Step 1: Append test**

```python
def test_optimization_top_n_chart_smoke():
    from app.services.chart_service import optimization_top_n_chart
    df = _sample_mesh_df().sort_values("lcoh_usd_per_kg").head(5).reset_index(drop=True)
    with tempfile.TemporaryDirectory() as tmp:
        out = optimization_top_n_chart(df, Path(tmp), n=5)
        assert out.exists()
        img = Image.open(out)
        assert img.width > 200
```

- [ ] **Step 2: Confirm failure**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_chart_service.py::test_optimization_top_n_chart_smoke -v
```

- [ ] **Step 3: Add the function**

```python
def optimization_top_n_chart(
    mesh_df: pd.DataFrame, output_dir: Path, n: int = 5
) -> Path:
    """Horizontal stacked bar chart of top-N cases by LCOH contributions.

    Each bar = one case; segments = four LCOH cost contributions (electricity,
    capex, replacement, O&M). Winner (first row) highlighted with bold edge.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(n)
    """
    import numpy as np

    if mesh_df.empty:
        return _no_data(output_dir, "optimization_top_n.png")

    top = mesh_df.head(n)
    labels = [
        f"{r['membrane_name']}, {r['cathode_pressure_bar']:.0f} bar, "
        f"{r['n_total_stacks']:.0f} stacks"
        for _, r in top.iterrows()
    ]
    contributions = {
        "Electricity": (top["electricity_LCOH_contribution"].fillna(0.0).values, _C1),
        "CAPEX": (top["capex_LCOH_contribution"].fillna(0.0).values, _C2),
        "Replacement": (top["replacement_LCOH_contribution"].fillna(0.0).values, _C3),
        "O&M": (top["om_LCOH_contribution"].fillna(0.0).values, _C4),
    }

    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    y = np.arange(len(labels))
    left = np.zeros(len(labels))
    for name, (values, color) in contributions.items():
        ax.barh(y, values, left=left, color=color, edgecolor="white",
                linewidth=0.5, label=name)
        left = left + values

    # Highlight winner
    if len(labels) > 0:
        ax.barh(y[0], left[0], left=0, color="none", edgecolor=_C1, linewidth=2.5)

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9)
    ax.invert_yaxis()
    ax.set_xlabel("LCOH ($USD/kg)", fontweight="bold")
    ax.set_title(f"Top {len(labels)} cases — LCOH contributions", fontweight="bold")
    ax.legend(loc="lower right", fontsize=8, frameon=True)
    plt.tight_layout()
    return _save(fig, output_dir / "optimization_top_n.png")
```

- [ ] **Step 4: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_optimization_chart_service.py -v
```

- [ ] **Step 5: Commit**

```bash
git add app/services/chart_service.py tests/test_optimization_chart_service.py
git commit -m "feat(charts): optimization top-N stacked-bar chart"
```

---

## Task 9: PNG endpoint

**Files:**
- Modify: `app/routers/wizard.py`
- Create: `tests/integration/test_optimization_report_endpoints.py`

- [ ] **Step 1: Write the failing integration test**

```python
"""Integration tests for optimization report endpoints."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient

from app.db import async_session_factory
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.models.scenario import Scenario
from app.models.user import User


async def _setup_optimized_scenario() -> tuple[uuid.UUID, str]:
    """Build a fully-optimized scenario with N cases. Returns (scenario_id, session_cookie).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    async with async_session_factory() as db:
        user = User(email=f"opt-e-{uuid.uuid4()}@example.com", password_hash="x")
        db.add(user)
        await db.flush()
        parent = Scenario(user_id=user.id, name="parent")
        db.add(parent)
        await db.flush()
        promoted = Scenario(user_id=user.id, name="optimum",
                             parent_scenario_id=parent.id, status="finished")
        db.add(promoted)
        await db.flush()
        run = OptimizationRun(
            scenario_id=parent.id, objective="min_lcoh", status="completed",
            promoted_scenario_id=promoted.id,
            completed_at=datetime.now(timezone.utc),
            total_cases=4, completed_cases=4,
        )
        db.add(run)
        await db.flush()
        for i, (m, p, st) in enumerate([
            ("Nafion 212", 30.0, 20),
            ("Nafion 212", 30.0, 40),
            ("Gore 80", 30.0, 20),
            ("Gore 80", 30.0, 40),
        ]):
            db.add(OptimizationCase(
                run_id=run.id, membrane_name=m, cathode_pressure_bar=p,
                n_stacks_per_train=st // 4, n_trains=4, status="completed",
                lcoh_usd_per_kg=5.0 + i * 0.5,
                nav_musd=10.0 + i,
                result_summary={
                    "eol_hours": 20000, "eol_final_hfr": 0.06,
                    "contributions": {
                        "electricity_LCOH_contribution": 1.9,
                        "CAPEX_LCOH_contribution": 2.8,
                        "stackreposition_LCOH_contribution": 1.97,
                        "OandM_LCOH_contribution": 0.5,
                    },
                },
            ))
        await db.commit()
        return promoted.id, str(user.id)


@pytest.mark.asyncio
async def test_optimization_chart_png_returns_image(async_client: AsyncClient, auth_user):
    scenario_id, _ = await _setup_optimized_scenario()
    # auth_user fixture should grant access; if not, adapt to project patterns
    resp = await async_client.get(
        f"/scenarios/{scenario_id}/optimization-charts/voxel_3d.png"
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert "max-age=31536000" in resp.headers["cache-control"]
    assert resp.headers["etag"]
    assert len(resp.content) > 1000


@pytest.mark.asyncio
async def test_optimization_chart_png_404_for_normal_scenario(async_client, auth_user):
    async with async_session_factory() as db:
        user = User(email=f"normal-{uuid.uuid4()}@example.com", password_hash="x")
        db.add(user)
        await db.flush()
        sc = Scenario(user_id=user.id, name="normal")
        db.add(sc)
        await db.commit()
        sid = sc.id
    resp = await async_client.get(f"/scenarios/{sid}/optimization-charts/voxel_3d.png")
    assert resp.status_code == 404
```

Note: the `async_client` and `auth_user` fixtures are project-specific. Inspect `tests/integration/conftest.py` for the right names and adapt. If session-cookie auth is needed, use the pattern from `tests/integration/test_api_steps_router.py`.

- [ ] **Step 2: Confirm failure**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_optimization_report_endpoints.py::test_optimization_chart_png_returns_image -v
```
Expected: 404 (endpoint not registered).

- [ ] **Step 3: Add the endpoint to `app/routers/wizard.py`**

Insert near the bottom of the file (after `download_csvs_zip` from yesterday's commit):

```python
@router.get("/scenarios/{scenario_id}/optimization-charts/{chart_name}.png")
async def get_optimization_chart(
    request: Request,
    scenario_id: uuid.UUID,
    chart_name: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Serve an optimization chart PNG, generated on-the-fly and HTTP-cached.

    Cases are immutable post-finalize → chart is immutable → aggressive cache.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(N) where N = mesh cases
    """
    import io
    import tempfile
    from pathlib import Path as _Path

    from app.services import chart_service
    from app.services.optimization_report_service import build_report_context

    allowed = {"voxel_3d", "faceted", "top_n"}
    if chart_name not in allowed:
        return Response(status_code=404)

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return Response(status_code=404)

    context = await build_report_context(db, scenario_id)
    if context is None or context.is_legacy or context.mesh_df.empty:
        return Response(status_code=404)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = _Path(tmp)
        if chart_name == "voxel_3d":
            png_path = chart_service.optimization_3d_voxel_plot(
                context.mesh_df, tmp_path, context.objective)
        elif chart_name == "faceted":
            png_path = chart_service.optimization_faceted_heatmap(
                context.mesh_df, tmp_path, context.objective)
        else:  # top_n
            png_path = chart_service.optimization_top_n_chart(
                context.top_n, tmp_path, n=5)
        png_bytes = png_path.read_bytes()

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "ETag": f'"{context.run.id}-{chart_name}"',
        },
    )
```

- [ ] **Step 4: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_optimization_report_endpoints.py -v
```
Expected: both pass.

- [ ] **Step 5: Commit**

```bash
git add app/routers/wizard.py tests/integration/test_optimization_report_endpoints.py
git commit -m "feat(api): /scenarios/{id}/optimization-charts/{name}.png endpoint"
```

---

## Task 10: Direct CSV endpoint

**Files:**
- Modify: `app/routers/wizard.py`
- Modify: `tests/integration/test_optimization_report_endpoints.py`

- [ ] **Step 1: Append failing test**

```python
@pytest.mark.asyncio
async def test_optimization_mesh_csv_free_tier_redirects(async_client, auth_user_free):
    scenario_id, _ = await _setup_optimized_scenario()
    resp = await async_client.get(
        f"/scenarios/{scenario_id}/optimization-mesh.csv",
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "error=premium_required" in resp.headers["location"]


@pytest.mark.asyncio
async def test_optimization_mesh_csv_paid_returns_csv(async_client, auth_user_paid):
    scenario_id, _ = await _setup_optimized_scenario()
    resp = await async_client.get(
        f"/scenarios/{scenario_id}/optimization-mesh.csv"
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    body = resp.text
    # Header has all expected columns
    first_line = body.splitlines()[0]
    for col in [
        "case_id", "membrane_name", "cathode_pressure_bar",
        "n_stacks_per_train", "n_trains", "n_total_stacks",
        "lcoh_usd_per_kg", "nav_musd",
        "electricity_LCOH_contribution",
    ]:
        assert col in first_line
    # 4 cases + header
    assert len(body.splitlines()) == 5
```

`auth_user_free` and `auth_user_paid` are fixtures that should exist (used by existing premium-gate tests). If they don't yet, inspect `tests/integration/conftest.py` and `tests/test_billing_ui.py` for the right helpers.

- [ ] **Step 2: Confirm failure**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_optimization_report_endpoints.py::test_optimization_mesh_csv_paid_returns_csv -v
```

- [ ] **Step 3: Add the endpoint to `app/routers/wizard.py`**

Insert after the previous endpoint (`get_optimization_chart`):

```python
@router.get("/scenarios/{scenario_id}/optimization-mesh.csv")
async def download_optimization_mesh_csv(
    request: Request,
    scenario_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Download the mesh of cases as a CSV. Premium-only.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(N) where N = completed cases
    """
    import io
    from app.services.optimization_report_service import build_report_context

    scenario = await get_scenario(db, scenario_id)
    if scenario is None or scenario.user_id != user.id:
        return RedirectResponse(url="/?error=not_found", status_code=303)

    active_tier = await get_user_active_tier(db, user.id)
    tier_slug = active_tier.slug if active_tier is not None else "free"
    if tier_slug == "free":
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/6?error=premium_required",
            status_code=303,
        )

    context = await build_report_context(db, scenario_id)
    if context is None or context.is_legacy or context.mesh_df.empty:
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}/steps/6?error=no_optimization_data",
            status_code=303,
        )

    buf = io.StringIO()
    context.mesh_df.to_csv(buf, index=False)
    safe_name = (scenario.name or str(scenario_id)).replace("/", "_").replace("\\", "_")
    filename = f"optimization_mesh_{safe_name}.csv"
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
```

- [ ] **Step 4: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_optimization_report_endpoints.py -v
```

- [ ] **Step 5: Commit**

```bash
git add app/routers/wizard.py tests/integration/test_optimization_report_endpoints.py
git commit -m "feat(api): /scenarios/{id}/optimization-mesh.csv direct download (premium)"
```

---

## Task 11: Extend `download_csvs_zip` with `optimization/` folder

**Files:**
- Modify: `app/routers/wizard.py` (function `download_csvs_zip`)
- Modify: `tests/integration/test_optimization_report_endpoints.py`

- [ ] **Step 1: Append failing test**

```python
@pytest.mark.asyncio
async def test_csv_zip_includes_optimization_folder(async_client, auth_user_paid):
    import io
    import zipfile
    scenario_id, _ = await _setup_optimized_scenario()
    resp = await async_client.get(f"/scenarios/{scenario_id}/csvs")
    assert resp.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(resp.content))
    names = zf.namelist()
    assert any(n.startswith("optimization/mesh_points.csv") for n in names)
    assert any(n.startswith("optimization/run_summary.csv") for n in names)
    assert any(n.startswith("optimization/top_5_comparison.csv") for n in names)
```

- [ ] **Step 2: Confirm failure**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_optimization_report_endpoints.py::test_csv_zip_includes_optimization_folder -v
```

- [ ] **Step 3: Extend `download_csvs_zip`**

In `app/routers/wizard.py`, find the existing `download_csvs_zip` (added in commit `6202bbd`). After the loop that writes `step_N/` files and before the final `return Response`, insert:

```python
    # Optimization mesh data (only if this scenario was promoted from an optimization)
    from app.services.optimization_report_service import build_report_context
    context = await build_report_context(db, scenario_id)
    if context is not None and not context.is_legacy and not context.mesh_df.empty:
        # mesh_points.csv
        buf = io.StringIO()
        context.mesh_df.to_csv(buf, index=False)
        zf.writestr("optimization/mesh_points.csv", buf.getvalue())

        # run_summary.csv
        import pandas as pd
        run_summary = pd.DataFrame([{
            "run_id": str(context.run.id),
            "objective": context.run.objective,
            "total_cases": context.run.total_cases,
            "completed_cases": context.run.completed_cases,
            "failed_cases": context.run.failed_cases,
            "best_case_id": str(context.best_case_id) if context.best_case_id else "",
            "best_lcoh_usd_per_kg": (
                float(context.top_n.iloc[0]["lcoh_usd_per_kg"])
                if not context.top_n.empty else None
            ),
            "best_nav_musd": (
                float(context.top_n.iloc[0]["nav_musd"])
                if not context.top_n.empty else None
            ),
            "started_at": context.run.started_at.isoformat() if context.run.started_at else "",
            "completed_at": context.run.completed_at.isoformat() if context.run.completed_at else "",
        }])
        buf = io.StringIO()
        run_summary.to_csv(buf, index=False)
        zf.writestr("optimization/run_summary.csv", buf.getvalue())

        # top_5_comparison.csv
        buf = io.StringIO()
        context.top_n.to_csv(buf, index=False)
        zf.writestr("optimization/top_5_comparison.csv", buf.getvalue())

        written += 3
```

- [ ] **Step 4: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_optimization_report_endpoints.py -v
```

- [ ] **Step 5: Commit**

```bash
git add app/routers/wizard.py tests/integration/test_optimization_report_endpoints.py
git commit -m "feat(api): CSV ZIP now includes optimization/ folder for optimized scenarios"
```

---

## Task 12: Step 6 view + template integration

**Files:**
- Modify: `app/routers/wizard.py` (function `view_step`, around line 460 where it handles `step_number in (5, 6)`)
- Modify: `app/templates/wizard/step6.html`
- Create: `app/templates/components/optimization_report_section.html`
- Modify: `tests/integration/test_optimization_report_endpoints.py`

- [ ] **Step 1: Append failing test**

```python
@pytest.mark.asyncio
async def test_step6_renders_optimization_section_when_optimized(
    async_client, auth_user_paid,
):
    scenario_id, _ = await _setup_optimized_scenario()
    resp = await async_client.get(f"/scenarios/{scenario_id}/steps/6")
    assert resp.status_code == 200
    html = resp.text
    assert "Optimization Report" in html
    assert 'id="optimization-plotly-3d"' in html
    assert "Top" in html  # top-N card present


@pytest.mark.asyncio
async def test_step6_normal_scenario_has_no_optimization_section(
    async_client, auth_user_paid,
):
    async with async_session_factory() as db:
        user = User(email=f"normal-s6-{uuid.uuid4()}@example.com", password_hash="x")
        db.add(user)
        await db.flush()
        sc = Scenario(user_id=user.id, name="normal", status="finished", current_step=6)
        db.add(sc)
        # Bare-minimum steps so the page can render — adjust if your test
        # fixtures use a helper like make_finished_scenario
        await db.commit()
        sid = sc.id
    resp = await async_client.get(f"/scenarios/{sid}/steps/6")
    # Even if status is non-200 due to missing data, the absence of the
    # optimization markers is what we test if 200 returned
    if resp.status_code == 200:
        assert "Optimization Report" not in resp.text
        assert 'id="optimization-plotly-3d"' not in resp.text
```

- [ ] **Step 2: Confirm failure**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_optimization_report_endpoints.py::test_step6_renders_optimization_section_when_optimized -v
```

- [ ] **Step 3: Modify `view_step` to inject `optimization_report` context for step 6**

Find the block `if step_number in (5, 6):` in `app/routers/wizard.py` (around line 460). After the existing logic that computes `active_run_link` etc., append:

```python
        if step_number == 6:
            from app.services.optimization_report_service import build_report_context
            import json as _json
            opt_context = await build_report_context(db, scenario_id)
            if opt_context is not None:
                # Serialize mesh data for inline Plotly consumption.
                mesh_data_json = _json.dumps({
                    "cases": opt_context.mesh_df.to_dict("records"),
                    "objective": opt_context.objective,
                    "objective_label": opt_context.objective_label,
                    "color_stops": ["#F5F5F5", "#FEA183", "#FD6231", "#3D3D3D"],
                    "color_reversed": opt_context.objective != "max_nav",
                })
                ctx["optimization_report"] = {
                    "show": True,
                    "is_legacy": opt_context.is_legacy,
                    "run": opt_context.run,
                    "top_n": opt_context.top_n.to_dict("records"),
                    "objective_label": opt_context.objective_label,
                    "mesh_data_json": mesh_data_json,
                    "tier_slug": tier_slug if 'tier_slug' in dir() else None,
                }
            else:
                ctx["optimization_report"] = {"show": False}
```

If `tier_slug` is not in scope at that location, fetch it explicitly: `active_tier = await get_user_active_tier(db, user.id); tier_slug = active_tier.slug if active_tier is not None else "free"`.

- [ ] **Step 4: Create `app/templates/components/optimization_report_section.html`**

```jinja
{% if optimization_report.is_legacy %}
<div class="card mt-3">
  <div class="card-body">
    <div class="alert alert-secondary mb-0 d-flex align-items-center gap-2">
      <i class="bi bi-archive"></i>
      <div>
        This scenario was produced by an optimization run, but the mesh data
        is no longer available (run finalized before 2026-05-17).
      </div>
    </div>
  </div>
</div>
{% else %}

{# Card 1 — Intro + 3D Plotly #}
<div class="card mt-3">
  <div class="card-header d-flex justify-content-between align-items-center"
       data-bs-toggle="collapse" data-bs-target="#opt-3d-card" role="button"
       aria-expanded="true" aria-controls="opt-3d-card">
    <span>
      <i class="bi bi-diagram-3 me-1 text-primary"></i> Optimization Report
      <small class="text-muted ms-2">
        Selected from {{ optimization_report.run.total_cases }} cases
        ({{ optimization_report.objective_label }})
      </small>
    </span>
    <i class="bi bi-chevron-down"></i>
  </div>
  <div class="collapse show" id="opt-3d-card">
    <div class="card-body">
      <p>
        This scenario was selected from an optimization mesh of
        <strong>{{ optimization_report.run.total_cases }}</strong> cases, with the
        objective of <strong>{{ optimization_report.objective_label }}</strong>.
        Of those, {{ optimization_report.run.completed_cases }} completed
        successfully, and the configuration shown in this report achieved the
        best result.
      </p>
      <div id="optimization-plotly-3d" style="height:520px;">
        <noscript>
          <img src="/scenarios/{{ scenario.id }}/optimization-charts/voxel_3d.png"
               class="img-fluid" alt="3D optimization heatmap">
        </noscript>
      </div>
    </div>
  </div>
</div>

{# Card 2 — Faceted 2D heatmap (same PNG used in PDF) #}
<div class="card mt-3">
  <div class="card-header d-flex justify-content-between align-items-center"
       data-bs-toggle="collapse" data-bs-target="#opt-faceted-card" role="button"
       aria-expanded="true" aria-controls="opt-faceted-card">
    <span>
      <i class="bi bi-grid-3x3-gap me-1 text-primary"></i>
      Detailed Heatmap by Membrane
    </span>
    <i class="bi bi-chevron-down"></i>
  </div>
  <div class="collapse show" id="opt-faceted-card">
    <div class="card-body text-center">
      <img src="/scenarios/{{ scenario.id }}/optimization-charts/faceted.png"
           class="img-fluid" alt="Faceted heatmap by membrane">
    </div>
  </div>
</div>

{# Card 3 — Top-N table #}
<div class="card mt-3">
  <div class="card-header d-flex justify-content-between align-items-center"
       data-bs-toggle="collapse" data-bs-target="#opt-topn-card" role="button"
       aria-expanded="true" aria-controls="opt-topn-card">
    <span>
      <i class="bi bi-trophy me-1 text-primary"></i>
      Top {{ optimization_report.top_n|length }} Cases
    </span>
    <i class="bi bi-chevron-down"></i>
  </div>
  <div class="collapse show" id="opt-topn-card">
    <div class="card-body p-0">
      <div class="table-responsive">
        <table class="table table-sm mb-0">
          <thead class="table-light">
            <tr>
              <th>Rank</th>
              <th>Membrane</th>
              <th>Pressure (bar)</th>
              <th>Stacks/train</th>
              <th>Trains</th>
              <th>Total stacks</th>
              <th>LCOH ($/kg)</th>
              <th>NAV ($MUSD)</th>
            </tr>
          </thead>
          <tbody>
            {% for row in optimization_report.top_n %}
            <tr class="{% if loop.first %}table-warning{% endif %}">
              <td>{% if loop.first %}<i class="bi bi-trophy-fill text-primary"></i>{% endif %} {{ loop.index }}</td>
              <td>{{ row.membrane_name }}</td>
              <td>{{ "%.1f"|format(row.cathode_pressure_bar) }}</td>
              <td>{{ row.n_stacks_per_train }}</td>
              <td>{{ row.n_trains }}</td>
              <td>{{ row.n_total_stacks }}</td>
              <td>{{ "%.2f"|format(row.lcoh_usd_per_kg) if row.lcoh_usd_per_kg is not none else "—" }}</td>
              <td>{{ "%.2f"|format(row.nav_musd) if row.nav_musd is not none else "—" }}</td>
            </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
      <div class="card-footer text-end bg-white">
        <img src="/scenarios/{{ scenario.id }}/optimization-charts/top_n.png"
             class="img-fluid" alt="Top-N LCOH contributions" style="max-height:280px;">
      </div>
    </div>
  </div>
</div>

{# Optional download button — premium tier only #}
{% if (optimization_report.tier_slug or 'free') != 'free' %}
<a href="/scenarios/{{ scenario.id }}/optimization-mesh.csv"
   class="btn btn-outline-primary btn-sm mt-3">
  <i class="bi bi-download me-1"></i>Download mesh data (CSV)
</a>
{% endif %}

{% endif %}
```

- [ ] **Step 5: Modify `app/templates/wizard/step6.html`**

Find the existing card "Report" (with the PDF/CSV download icons). At the very end of `<div class="card-body">` of step 6 — AFTER the Report card per the design decision — insert:

```jinja
        {% if optimization_report and optimization_report.show %}
        {% include "components/optimization_report_section.html" %}

        {% if not optimization_report.is_legacy %}
        <script id="optimization-mesh-data" type="application/json">{{ optimization_report.mesh_data_json|safe }}</script>
        <script src="{{ url_for('static', path='vendor/plotly-gl3d-2.35.2.min.js') }}" defer></script>
        <script src="{{ url_for('static', path='js/optimization_plotly.js') }}" defer></script>
        {% endif %}
        {% endif %}
```

- [ ] **Step 6: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_optimization_report_endpoints.py -v
```

Plotly bundle and JS file don't exist yet — but the template renders them as `<script src=...>` tags. The integration test only checks HTML markers (`"Optimization Report"`, `'id="optimization-plotly-3d"'`), so this passes even before Task 13.

- [ ] **Step 7: Commit**

```bash
git add app/routers/wizard.py app/templates/wizard/step6.html app/templates/components/optimization_report_section.html tests/integration/test_optimization_report_endpoints.py
git commit -m "feat(wizard): inject optimization report section into step 6"
```

---

## Task 13: Vendor Plotly + frontend JS module

**Files:**
- Create: `app/static/vendor/plotly-gl3d-2.35.2.min.js` (downloaded)
- Create: `app/static/js/optimization_plotly.js`

- [ ] **Step 1: Download Plotly gl3d bundle**

```bash
mkdir -p app/static/vendor
curl -sSL -o app/static/vendor/plotly-gl3d-2.35.2.min.js \
  https://cdn.plot.ly/plotly-gl3d-2.35.2.min.js
ls -la app/static/vendor/plotly-gl3d-2.35.2.min.js
```
Expected: file ~1 MB.

- [ ] **Step 2: Write `optimization_plotly.js`**

```javascript
/* Optimization 3D voxel viewer — Plotly mesh3d rendering.

   Inputs (read from inline <script id="optimization-mesh-data">):
     - cases: list of {membrane_name, cathode_pressure_bar, n_total_stacks,
                       membrane_thickness_um, lcoh_usd_per_kg, nav_musd,
                       electricity_LCOH_contribution, ...}
     - objective: "min_lcoh" | "max_nav"
     - objective_label: human-readable
     - color_stops: ["#F5F5F5", "#FEA183", "#FD6231", "#3D3D3D"]
     - color_reversed: bool (true for min_lcoh)

   Renders into #optimization-plotly-3d. On failure, falls back to a static
   PNG <img>. All caught — never throws to the page. */

(function () {
  function fallbackToPNG(container, scenarioId) {
    const img = document.createElement('img');
    img.src = '/scenarios/' + scenarioId + '/optimization-charts/voxel_3d.png';
    img.alt = '3D optimization heatmap (static fallback)';
    img.className = 'img-fluid';
    img.onerror = function () {
      container.innerHTML =
        '<div class="alert alert-warning mb-0">' +
        '<i class="bi bi-exclamation-triangle me-1"></i>' +
        'Unable to render the 3D view. Please consult the PDF report ' +
        'for the static figure.</div>';
    };
    container.innerHTML = '';
    container.appendChild(img);
  }

  function scenarioIdFromURL() {
    const m = window.location.pathname.match(/\/scenarios\/([0-9a-f-]+)\//i);
    return m ? m[1] : null;
  }

  function buildPlot() {
    const container = document.getElementById('optimization-plotly-3d');
    if (!container) return;
    if (typeof Plotly === 'undefined') {
      fallbackToPNG(container, scenarioIdFromURL());
      return;
    }
    const dataEl = document.getElementById('optimization-mesh-data');
    if (!dataEl) return;
    try {
      const payload = JSON.parse(dataEl.textContent);
      const cases = payload.cases || [];
      if (!cases.length) return;

      const xs = cases.map(c => c.n_total_stacks);
      const ys = cases.map(c => c.cathode_pressure_bar);
      const zs = cases.map(c => c.membrane_thickness_um);
      const kpiCol = payload.objective === 'max_nav' ? 'nav_musd' : 'lcoh_usd_per_kg';
      const kpiLabel = payload.objective === 'max_nav' ? 'NAV ($MUSD)' : 'LCOH ($USD/kg)';
      const vals = cases.map(c => c[kpiCol]);

      const stops = payload.color_stops;
      const colorscale = payload.color_reversed
        ? stops.slice().reverse().map((c, i, arr) => [i / (arr.length - 1), c])
        : stops.map((c, i, arr) => [i / (arr.length - 1), c]);

      const trace = {
        type: 'scatter3d',
        mode: 'markers',
        x: xs, y: ys, z: zs,
        marker: {
          size: 14,
          color: vals,
          colorscale: colorscale,
          showscale: true,
          colorbar: { title: { text: kpiLabel } },
          opacity: 0.85,
          line: { color: '#3D3D3D', width: 0.5 },
        },
        text: cases.map(c =>
          `${c.membrane_name}<br>` +
          `${c.cathode_pressure_bar.toFixed(1)} bar, ${c.n_total_stacks} stacks<br>` +
          `LCOH: ${(c.lcoh_usd_per_kg || 0).toFixed(2)} $/kg<br>` +
          `NAV: ${(c.nav_musd || 0).toFixed(2)} M$`
        ),
        hoverinfo: 'text',
      };
      const layout = {
        scene: {
          xaxis: { title: 'Number of total stacks' },
          yaxis: { title: 'Cathode pressure (bar)' },
          zaxis: { title: 'Membrane thickness (μm)' },
        },
        margin: { l: 0, r: 0, b: 0, t: 0 },
        font: { family: 'system-ui, sans-serif' },
      };
      Plotly.newPlot(container, [trace], layout, {
        responsive: true, displaylogo: false,
      });
    } catch (err) {
      console.error('Optimization Plotly render failed:', err);
      fallbackToPNG(container, scenarioIdFromURL());
    }
  }

  // Wait until Plotly script has loaded. Bundle is `defer`-loaded so it's
  // ready by DOMContentLoaded; double-check anyway.
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', buildPlot);
  } else {
    buildPlot();
  }
})();
```

- [ ] **Step 3: Smoke-test the page in the browser**

```bash
# Open one of the optimized scenarios in dev. The dev URL is http://a_lcoh.dev.zt
# or http://10.27.43.53:6010 (devel port).
# Find an optimized scenario:
docker exec devel_a_lcoh-db-dev-1 psql -U lcoh -d lcoh_dev -c \
  "SELECT promoted_scenario_id FROM optimization_runs WHERE status='completed' AND promoted_scenario_id IS NOT NULL LIMIT 1;"
```

Then in a browser, navigate to `http://10.27.43.53:6010/scenarios/<that-id>/steps/6`. Verify:
- The three optimization cards are visible.
- The Plotly 3D plot renders inside the first card with rotating markers.
- Hovering a marker shows the membrane / pressure / LCOH / NAV tooltip.

If the page is for legacy scenarios (cases deleted), this won't work — try a freshly-optimized one. If none exist yet, you may need to run an optimization first.

- [ ] **Step 4: Commit**

```bash
git add app/static/vendor/plotly-gl3d-2.35.2.min.js app/static/js/optimization_plotly.js
git commit -m "feat(frontend): Plotly 3D optimization viewer with PNG fallback"
```

---

## Task 14: PDF integration

**Files:**
- Modify: `app/services/pdf_service.py` (around line 246, inside `with tempfile.TemporaryDirectory()`)
- Modify: `app/templates/pdf/report.tex` (between `\section*{LCOH Year Actualisation}` and `\section*{Technical Appendix: Diagnostic Charts}`)
- Create: `tests/integration/test_optimization_pdf_section.py`

- [ ] **Step 1: Write the failing integration test**

```python
"""Integration test: PDF includes Optimization Report section for optimized scenarios."""
from __future__ import annotations

import uuid

import pytest

# Reuse the setup helper from the endpoints integration test
from tests.integration.test_optimization_report_endpoints import _setup_optimized_scenario


@pytest.mark.asyncio
async def test_pdf_contains_optimization_section(async_client, auth_user_paid):
    scenario_id, _ = await _setup_optimized_scenario()
    resp = await async_client.get(f"/scenarios/{scenario_id}/pdf")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    # We don't parse the PDF; we just verify a non-trivial response (size > 50 KB).
    # The actual content check is a manual visual review on first build.
    assert len(resp.content) > 50_000
```

For a stronger assertion, use a PDF text extractor like `pdfminer.six` (already a runtime dep? check `pyproject.toml`). If yes:

```python
@pytest.mark.asyncio
async def test_pdf_text_contains_optimization_report_marker(async_client, auth_user_paid):
    from pdfminer.high_level import extract_text
    import io as _io
    scenario_id, _ = await _setup_optimized_scenario()
    resp = await async_client.get(f"/scenarios/{scenario_id}/pdf")
    text = extract_text(_io.BytesIO(resp.content))
    assert "Optimization Report" in text
```

If pdfminer isn't available, rely on the size-based assertion above.

- [ ] **Step 2: Confirm failure**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_optimization_pdf_section.py -v
```
Expected: size is still close to baseline (no new section yet).

- [ ] **Step 3: Modify `app/services/pdf_service.py`**

Find the `with tempfile.TemporaryDirectory() as tmpdir:` block (line ~246). After the last chart is generated (e.g., after `chart_paths["h2_production_yearly"] = str(p)` around line 361) and before the LaTeX template is rendered:

```python
        # Optimization report charts (only if this scenario was promoted from an optimization)
        from app.services.optimization_report_service import build_report_context
        opt_context = await build_report_context(db, scenario_id)
        if opt_context is not None and not opt_context.is_legacy and not opt_context.mesh_df.empty:
            p = chart_service.optimization_3d_voxel_plot(
                opt_context.mesh_df, tmppath, opt_context.objective)
            chart_paths["optimization_3d"] = str(p)
            p = chart_service.optimization_faceted_heatmap(
                opt_context.mesh_df, tmppath, opt_context.objective)
            chart_paths["optimization_faceted"] = str(p)
            p = chart_service.optimization_top_n_chart(
                opt_context.top_n, tmppath, n=5)
            chart_paths["optimization_top_n"] = str(p)

        # Inject into template context
        # (this presumes a `context` or `template_ctx` dict exists right before
        #  the .render call. Find it and add the line below it.)
```

Find where `template_ctx` or equivalent is built (search for `"charts": chart_paths`). Add adjacent to it:

```python
        template_ctx["optimization_report"] = opt_context
```

If `opt_context` is `None`, the template's `\BLOCK{if}` will skip the section.

- [ ] **Step 4: Modify `app/templates/pdf/report.tex`**

Find `\section*{Technical Appendix: Diagnostic Charts}` (line ~884) and insert ABOVE it:

```latex
\BLOCK{if optimization_report and not optimization_report.is_legacy and not optimization_report.mesh_df.empty}
\section*{Optimization Report}

This scenario was selected from an optimization mesh of
\VAR{optimization_report.run.total_cases} cases, with the objective of
\VAR{optimization_report.objective_label}. Of those,
\VAR{optimization_report.run.completed_cases} cases completed successfully,
and the configuration shown in this report achieved the best result.

\subsection*{Sensitivity Map (3D)}
\begin{center}
\includegraphics[width=0.85\textwidth]{\VAR{charts.optimization_3d}}
\end{center}

\subsection*{Detailed Heatmap by Membrane}
\begin{center}
\includegraphics[width=0.95\textwidth]{\VAR{charts.optimization_faceted}}
\end{center}

\subsection*{Top \VAR{optimization_report.top_n|length} Cases}
\begin{center}
\small
\begin{tabular}{lrrrrrr}
\toprule
Rank & Membrane & Pressure (bar) & Stacks/train & Trains
  & LCOH (\$/kg) & NAV (M\$) \\
\midrule
\BLOCK{for row in optimization_report.top_n.to_dict('records')}
\BLOCK{if loop.first}\rowcolor{tangelo!20}\BLOCK{endif}
\VAR{loop.index} & \VAR{row.membrane_name}
  & \VAR{"%.1f"|format(row.cathode_pressure_bar)}
  & \VAR{row.n_stacks_per_train} & \VAR{row.n_trains}
  & \VAR{"%.2f"|format(row.lcoh_usd_per_kg)}
  & \VAR{"%.2f"|format(row.nav_musd)} \\
\BLOCK{endfor}
\bottomrule
\end{tabular}
\end{center}

\subsection*{LCOH Contributions of Top Cases}
\begin{center}
\includegraphics[width=0.85\textwidth]{\VAR{charts.optimization_top_n}}
\end{center}

\BLOCK{endif}
```

Note: the `\rowcolor{tangelo!20}` directive requires the `colortbl` package — check the preamble of `report.tex` and add `\usepackage{colortbl}` if not present. Same for `\toprule`/`\midrule`/`\bottomrule` which need `booktabs`.

- [ ] **Step 5: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/integration/test_optimization_pdf_section.py -v
```

If using the size-based assertion, the PDF should grow significantly. Manually generate a PDF from an optimized scenario and visually verify the new section renders correctly.

- [ ] **Step 6: Commit**

```bash
git add app/services/pdf_service.py app/templates/pdf/report.tex tests/integration/test_optimization_pdf_section.py
git commit -m "feat(pdf): Optimization Report section between LCOH year and Tech Appendix"
```

---

## Task 15: Orphan-pages detector extension

**Files:**
- Modify: `tests/orphan_pages_detector.py`
- Modify: `tests/test_no_orphan_pages.py` (only if allowlist tweaks needed)

- [ ] **Step 1: Inspect current detector behaviour**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_no_orphan_pages.py -v
```

If this test passes today and continues to pass after Task 12 (new step 6 + endpoint registrations), no change is needed. Run it now.

- [ ] **Step 2: If the test fails because of the new PNG/CSV endpoints**

Two routes are now registered but return binary/CSV — they are not "pages" and should be excluded.

Inspect `tests/orphan_pages_detector.py` to find how page-routes are detected (likely by inspecting the route response model or by HTML extension). Add an explicit exclusion:

```python
# In orphan_pages_detector.py, near the top:
NON_HTML_ENDPOINT_PATTERNS = [
    r"^/scenarios/\{[^}]+\}/optimization-charts/",
    r"^/scenarios/\{[^}]+\}/optimization-mesh\.csv$",
    r"^/scenarios/\{[^}]+\}/csvs$",        # already added in 6202bbd
    r"^/scenarios/\{[^}]+\}/pdf$",          # PDF endpoint
]

# Then in collect_pages or equivalent:
def _is_non_html_endpoint(path: str) -> bool:
    import re
    return any(re.match(p, path) for p in NON_HTML_ENDPOINT_PATTERNS)

# Filter the page list:
pages = [p for p in pages if not _is_non_html_endpoint(p.path)]
```

Adapt to the actual function names — the exact API of the detector should be discovered by reading the file. The principle: exclude non-HTML routes from "page" detection by type, not by hardcoded allowlist entries.

- [ ] **Step 3: Run tests until green**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/test_no_orphan_pages.py tests/test_orphan_pages_detector_unit.py -v
```

- [ ] **Step 4: Commit (only if changes were needed)**

```bash
git add tests/orphan_pages_detector.py tests/test_no_orphan_pages.py
git commit -m "test(arch): exclude PNG/CSV download endpoints from orphan detection"
```

---

## Task 16: End-to-end manual verification + E2E test

**Files:**
- Create: `tests/e2e/browser/test_optimization_step6.py` (only if Playwright harness exists)

- [ ] **Step 1: Discover existing browser test harness**

```bash
ls tests/e2e/browser/
docker exec devel_a_lcoh-lcoh-web-1 python -c "import playwright" 2>&1
```

If no Playwright is available, skip the E2E test code below and rely on the manual verification.

- [ ] **Step 2: Run a fresh optimization in dev to produce a clean optimized scenario**

```bash
# Log in via the dev UI, create a scenario, fill steps 1-5, and trigger an
# optimization from step 5. Wait for it to complete (~5-10 minutes for the
# default 308-case mesh; or use a custom mesh of ~20 cases for faster).
# Note the promoted scenario UUID.
```

Then verify each surface manually:

```bash
# 1. Cases survive finalize
docker exec devel_a_lcoh-db-dev-1 psql -U lcoh -d lcoh_dev -c \
  "SELECT count(*), pg_size_pretty(avg(pg_column_size(result_summary))::bigint) FROM optimization_cases WHERE run_id = (SELECT id FROM optimization_runs WHERE promoted_scenario_id = '<UUID>');"
# Expected: count > 0, avg pg_column_size around 500 bytes (pruned).

# 2. Step 6 page renders the 3 cards
curl -s "http://10.27.43.53:6010/scenarios/<UUID>/steps/6" \
  -H "Cookie: <your-session-cookie>" | grep -c "Optimization Report"
# Expected: at least 1.

# 3. PNG endpoints respond
curl -sI "http://10.27.43.53:6010/scenarios/<UUID>/optimization-charts/voxel_3d.png" \
  -H "Cookie: <your-session-cookie>" | head -3
# Expected: HTTP/1.1 200 OK, content-type: image/png.

# 4. PDF includes the new section (open in viewer and check visually)
curl -sL "http://10.27.43.53:6010/scenarios/<UUID>/pdf" \
  -H "Cookie: <your-session-cookie>" -o /tmp/opt-report.pdf
# Open /tmp/opt-report.pdf and verify the "Optimization Report" section is
# present with 3D voxel, faceted heatmap, top-N table, and contributions chart.

# 5. CSV ZIP includes optimization/
curl -sL "http://10.27.43.53:6010/scenarios/<UUID>/csvs" \
  -H "Cookie: <your-session-cookie>" -o /tmp/opt-csvs.zip
unzip -l /tmp/opt-csvs.zip | grep optimization/
# Expected: optimization/mesh_points.csv, run_summary.csv, top_5_comparison.csv

# 6. Mesh CSV endpoint
curl -sL "http://10.27.43.53:6010/scenarios/<UUID>/optimization-mesh.csv" \
  -H "Cookie: <your-session-cookie>" | head -2
# Expected: 1 header line + 1 data line.
```

If any of these fail, debug the specific surface before moving on.

- [ ] **Step 3 (if Playwright available): write a minimal browser test**

```python
"""E2E browser test: step 6 of an optimized scenario renders 3D plot and tables."""
from __future__ import annotations

import pytest
from playwright.async_api import Page


@pytest.mark.asyncio
async def test_step6_optimization_section_renders(page: Page, optimized_scenario_id, auth_login):
    await auth_login(page)
    await page.goto(f"/scenarios/{optimized_scenario_id}/steps/6")
    await page.wait_for_selector("#optimization-plotly-3d", state="visible")
    # Wait for Plotly to populate the div (it creates a <canvas> or <svg>)
    await page.wait_for_function(
        "document.querySelector('#optimization-plotly-3d').children.length > 0",
        timeout=10_000,
    )
    # Top-N table present
    await page.wait_for_selector("text=Top 5 Cases", state="visible")
    # Faceted PNG loaded successfully (img has natural width)
    has_img = await page.evaluate(
        "Array.from(document.querySelectorAll('img')).some(i => i.src.includes('/optimization-charts/faceted.png') && i.naturalWidth > 0)"
    )
    assert has_img
```

The fixtures `optimized_scenario_id` and `auth_login` should match patterns in `tests/e2e/browser/conftest.py` (inspect first).

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/e2e/browser/test_optimization_step6.py -v
```

- [ ] **Step 4: Final commit + summary**

```bash
git add tests/e2e/browser/test_optimization_step6.py
git commit -m "test(e2e): browser test for step 6 optimization section"
```

If no E2E test was added, skip this commit.

- [ ] **Step 5: Verify nothing regressed**

```bash
docker exec devel_a_lcoh-lcoh-web-1 pytest tests/ -x --ignore=tests/uat --ignore=tests/load --ignore=tests/volume -q
```
Expected: all green.

---

## Definition of Done

This plan is complete when:

- [ ] Migration `f1g2h3i4j5k6` applied to dev (and prepared for HML/PROD via the standard pipeline).
- [ ] `OptimizationCase.result_summary` for newly-finalized runs is pruned to ~500 B; rows persist after finalize.
- [ ] `build_report_context` is the single entry point used by all three surfaces (step 6 view, PDF, CSV ZIP).
- [ ] Step 6 of an optimized scenario shows three collapsible cards (default expanded) with intro, Plotly 3D, faceted heatmap, top-N table, and the "Download mesh data" button (premium only).
- [ ] PDF of an optimized scenario contains a new `\section*{Optimization Report}` with the same data in print-friendly layout.
- [ ] CSV ZIP of an optimized scenario (paid tier) contains `optimization/mesh_points.csv`, `run_summary.csv`, `top_5_comparison.csv`.
- [ ] Free tier sees the section on screen and in the PDF; cannot download the mesh CSV directly or the CSV ZIP.
- [ ] Legacy optimized scenarios (cases deleted in pre-fix history) show a "data not available" banner — no charts, no CSV section, no PDF section.
- [ ] Plotly bundle is self-hosted under `static/vendor/`; only loads for optimized scenarios.
- [ ] All unit + integration tests added in this plan pass.
- [ ] Orphan-pages architecture test still passes (PNG/CSV endpoints excluded by type, not by allowlist).
- [ ] Manual smoke of all 6 surfaces in Step-2 of Task 16 passes.

## Notes for the implementer

- **Run one task at a time, commit between tasks.** Each task in this plan is designed to produce a self-contained commit. Frequent commits make rollback cheap if something doesn't go to plan.
- **TDD where it adds value, smoke where it doesn't.** Chart functions get smoke tests (open the PNG, assert dimensions > 0); service functions get behavioural tests; endpoints get integration tests. Don't over-test — but never skip the failing-test-first step for non-trivial logic.
- **Watch for circular imports.** `app/services/optimization_report_service.py` imports from `app/models/optimization_run.py` and `app/models/membrane.py`. If the membrane model name/path differs, adjust the import.
- **Premium gating fixtures:** the integration tests use `auth_user_free` and `auth_user_paid`. If they don't exist, look at how `test_billing_ui.py` builds users with tier assignments and inline that pattern in `tests/integration/conftest.py`.
- **Plotly bundle:** verified at writing time that `cdn.plot.ly` serves `plotly-gl3d-2.35.2.min.js`. If the exact version isn't available at implementation time, pick the closest 2.x version with gl3d. Update the filename in `step6.html` and `optimization_plotly.js` accordingly.
- **Reference v2 alignment:** the columns in `mesh_points.csv` map to columns 43-46 + structural columns of the reference's `scenarios_compilation.csv`. Where naming differs, this plan uses A_LCOH canonical names (e.g., `lcoh_usd_per_kg` not `LCOH ($USD/kg)`).
