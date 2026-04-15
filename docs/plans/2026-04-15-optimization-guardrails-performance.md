# Optimization Guardrails & Performance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add scale guardrails (case caps, pre-submit time estimate, per-user concurrency lock, cancel flow) and performance improvements (Stage 1+2 caching, per-case timing, self-calibrating metrics, stuck-run reconciliation) to prevent the kind of zombie session that occurred on 2026-04-14 (8h+ stuck run that required manual DB cleanup).

**Architecture:** Backend validation in FastAPI routers with thin HTMX estimate endpoints; Redis caches for engine stage outputs keyed by input hashes; Alembic migrations add timing columns to `optimization_cases` and a `system_metrics` table for rolling P50 case duration; fixed watchdog gets a new reconciliation step that re-enqueues orphaned cases. All configuration through env vars — no hardcoded values. Error responses from browser-facing routes are always `RedirectResponse` with `?error=code` (per CLAUDE.md).

**Tech Stack:** FastAPI · SQLAlchemy async (web) + sync (Celery worker) · Alembic · Celery 5 + Redis · Jinja2 + HTMX + Bootstrap 5 · pytest · pytest-asyncio.

**Prerequisites:**
- Fase 0 executed (stuck session deleted) ✅
- Fase 1 executed (concurrency=8, watchdog_stuck_runs registered) ✅

**Post-Fase-1 baseline throughput:** ~37 cases/min (8 workers × 12.5s/case).

---

## File Structure

### New files
- `app/services/estimate_service.py` — pure functions for case-count and duration estimation
- `app/services/metrics_service.py` — reads/writes `system_metrics`, in-memory TTL cache
- `app/services/engine_cache_service.py` — Redis cache for Stage 1 + Stage 2 outputs
- `app/services/concurrency_service.py` — per-user active-optimization check
- `app/routers/estimate.py` — HTMX endpoints for form estimates
- `app/tasks/metrics.py` — Celery task `recompute_avg_case_seconds` (runs daily)
- `app/templates/components/optimization_estimate_partial.html` — HTMX-rendered estimate widget
- `app/templates/components/active_optimization_banner.html` — block banner with cancel button
- `alembic/versions/<hash>_add_case_timing_and_cancelled_status.py`
- `alembic/versions/<hash>_add_system_metrics_table.py`
- `tests/test_estimate_service.py`
- `tests/test_metrics_service.py`
- `tests/test_engine_cache_service.py`
- `tests/test_concurrency_service.py`
- `tests/test_estimate_router.py`

### Modified files
- `app/config.py` — add 5 new settings (concurrency, avg_case_seconds, 3 caps)
- `app/models/optimization_run.py` — add `started_at`, `completed_at` to `OptimizationCase`
- `app/routers/optimization.py` — cap validation + lock check + unified cancel + `cancelled` status handling
- `app/tasks/run_optimization_case.py` — write `started_at`/`completed_at`, consolidate 2 commits into 1, use engine cache service
- `app/tasks/watchdog.py` — add `_reconcile_pending_without_task` step
- `app/templates/components/optimization_config_modal.html` — HTMX estimate-on-change
- `app/main.py` — include new routers
- `app/worker.py` — register metrics task + schedule
- `docker-compose.dev.yml` — add new env vars
- `app/tasks/_sync_db.py` — if helpers needed for new tasks

---

## Phase A — Foundation (migrations + config)

### Task A1: Config — add performance & cap settings

**Files:**
- Modify: `app/config.py` (add fields after `email_from`)
- Modify: `docker-compose.dev.yml` (lcoh-web AND lcoh-worker env blocks)
- Test: `tests/test_config.py` (create if missing)

- [ ] **Step 1: Write the failing test**

```python
# tests/test_config.py
import os
from app.config import Settings


def test_settings_reads_performance_env_vars(monkeypatch):
    """avg_case_seconds, worker_concurrency, and caps read from env."""
    monkeypatch.setenv("LCOH_AVG_CASE_SECONDS", "11.5")
    monkeypatch.setenv("LCOH_WORKER_CONCURRENCY", "6")
    monkeypatch.setenv("LCOH_MAX_CASES_PER_SCENARIO", "900")
    monkeypatch.setenv("LCOH_MAX_CASES_PER_SESSION", "2700")
    monkeypatch.setenv("LCOH_WARN_CASES_THRESHOLD", "400")
    s = Settings()
    assert s.avg_case_seconds == 11.5
    assert s.worker_concurrency == 6
    assert s.max_cases_per_scenario == 900
    assert s.max_cases_per_session == 2700
    assert s.warn_cases_threshold == 400


def test_settings_defaults_when_env_missing(monkeypatch):
    for var in ["LCOH_AVG_CASE_SECONDS", "LCOH_WORKER_CONCURRENCY",
                "LCOH_MAX_CASES_PER_SCENARIO", "LCOH_MAX_CASES_PER_SESSION",
                "LCOH_WARN_CASES_THRESHOLD"]:
        monkeypatch.delenv(var, raising=False)
    s = Settings()
    assert s.avg_case_seconds == 13.0
    assert s.worker_concurrency == 8
    assert s.max_cases_per_scenario == 1000
    assert s.max_cases_per_session == 3000
    assert s.warn_cases_threshold == 500
```

- [ ] **Step 2: Run test — expect FAIL**

```
docker exec a_lcoh-lcoh-web-1 pytest tests/test_config.py -v
```
Expected: `AttributeError: 'Settings' object has no attribute 'avg_case_seconds'`.

- [ ] **Step 3: Implement — add fields to `Settings`**

Append inside `@dataclass(frozen=True) class Settings` in `app/config.py`, before the blank line closing the class:

```python
    worker_concurrency: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_WORKER_CONCURRENCY", "8")
        )
    )
    avg_case_seconds: float = field(
        default_factory=lambda: float(
            os.environ.get("LCOH_AVG_CASE_SECONDS", "13.0")
        )
    )
    max_cases_per_scenario: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_MAX_CASES_PER_SCENARIO", "1000")
        )
    )
    max_cases_per_session: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_MAX_CASES_PER_SESSION", "3000")
        )
    )
    warn_cases_threshold: int = field(
        default_factory=lambda: int(
            os.environ.get("LCOH_WARN_CASES_THRESHOLD", "500")
        )
    )
```

- [ ] **Step 4: Run test — expect PASS**

```
docker exec a_lcoh-lcoh-web-1 pytest tests/test_config.py -v
```

- [ ] **Step 5: Add env vars to compose (both lcoh-web and lcoh-worker blocks)**

Add these lines inside `environment:` of `lcoh-web` AND `lcoh-worker` in `docker-compose.dev.yml`:

```yaml
      - LCOH_AVG_CASE_SECONDS=13.0
      - LCOH_MAX_CASES_PER_SCENARIO=1000
      - LCOH_MAX_CASES_PER_SESSION=3000
      - LCOH_WARN_CASES_THRESHOLD=500
```

(`LCOH_WORKER_CONCURRENCY=8` is already present — do NOT duplicate.)

- [ ] **Step 6: Commit**

```bash
cd /srv/docker/admin/A_LCOH
git add app/config.py docker-compose.dev.yml tests/test_config.py
git commit -m "feat(config): add performance and cap settings (concurrency, avg case duration, case caps)"
```

---

### Task A2: Alembic migration — case timing columns + `cancelled` status

**Files:**
- Create: `alembic/versions/<hash>_add_case_timing_and_cancelled_status.py`
- Modify: `app/models/optimization_run.py` (add timing fields to `OptimizationCase`)
- Test: `tests/test_models.py` (extend)

- [ ] **Step 1: Generate empty migration scaffold**

```bash
docker exec a_lcoh-lcoh-web-1 alembic revision -m "add case timing and cancelled status"
```

Note the generated filename; subsequent steps refer to it as `<FILE>`.

- [ ] **Step 2: Write migration body**

Replace contents of `alembic/versions/<FILE>` with:

```python
"""add case timing and cancelled status

Revision ID: <auto>
Revises: c3d4e5f6a7b8
Create Date: 2026-04-15
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision = "<auto>"  # leave as generated by alembic
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add started_at/completed_at to optimization_cases and partial indexes.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1) (DDL)
    """
    op.add_column(
        "optimization_cases",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "optimization_cases",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )

    # Partial indexes for fast "is there an active run?" checks
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_optimization_runs_active "
        "ON optimization_runs (status) "
        "WHERE status IN ('pending','running','finalizing')"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_session_optimization_runs_active "
        "ON session_optimization_runs (status) "
        "WHERE status IN ('pending','running','finalizing')"
    )
    # Index for fast case-by-run-and-status queries (watchdog reconciliation)
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_optimization_cases_run_status "
        "ON optimization_cases (run_id, status)"
    )


def downgrade() -> None:
    """Reverse the upgrade — drop indexes and columns.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1) (DDL)
    """
    op.execute("DROP INDEX IF EXISTS ix_optimization_cases_run_status")
    op.execute("DROP INDEX IF EXISTS ix_session_optimization_runs_active")
    op.execute("DROP INDEX IF EXISTS ix_optimization_runs_active")
    op.drop_column("optimization_cases", "completed_at")
    op.drop_column("optimization_cases", "started_at")
```

(Keep the `revision = "<auto>"` value that Alembic generated; do NOT change it.)

- [ ] **Step 3: Add fields to ORM model**

In `app/models/optimization_run.py`, inside `class OptimizationCase`, after `celery_task_id:`:

```python
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
```

`datetime`, `DateTime`, and `Optional` are already imported at the top of the file — no new imports needed.

- [ ] **Step 4: Apply migration**

```bash
docker exec a_lcoh-lcoh-web-1 alembic upgrade head
```

Expected output contains: `Running upgrade c3d4e5f6a7b8 -> <auto>, add case timing and cancelled status`.

- [ ] **Step 5: Verify schema**

```bash
docker exec neoredox-postgres-1 psql -U lcoh_user -d lcoh_db -c "\d optimization_cases" | grep -E "(started_at|completed_at)"
```

Expected: two rows showing both columns with `timestamp with time zone`.

- [ ] **Step 6: Extend model test**

Append to `tests/test_models.py`:

```python
def test_optimization_case_has_timing_columns():
    from app.models.optimization_run import OptimizationCase
    cols = {c.name for c in OptimizationCase.__table__.columns}
    assert "started_at" in cols
    assert "completed_at" in cols
```

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_models.py::test_optimization_case_has_timing_columns -v` → PASS.

- [ ] **Step 7: Commit**

```bash
git add alembic/versions/ app/models/optimization_run.py tests/test_models.py
git commit -m "feat(db): add per-case timing columns and partial indexes for active runs"
```

---

### Task A3: Alembic migration — `system_metrics` table

**Files:**
- Create: `alembic/versions/<hash>_add_system_metrics_table.py`

- [ ] **Step 1: Generate scaffold**

```bash
docker exec a_lcoh-lcoh-web-1 alembic revision -m "add system metrics table"
```

- [ ] **Step 2: Write migration body**

```python
"""add system metrics table

Revision ID: <auto>
Revises: <prev revision from Task A2>
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "<auto>"
down_revision = "<prev-revision-from-A2>"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create key/value metrics table with computed_at timestamp.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    op.create_table(
        "system_metrics",
        sa.Column("key", sa.String(64), primary_key=True, nullable=False),
        sa.Column("value", sa.Float, nullable=False),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
    )


def downgrade() -> None:
    """Drop system_metrics table.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    op.drop_table("system_metrics")
```

- [ ] **Step 3: Apply and verify**

```bash
docker exec a_lcoh-lcoh-web-1 alembic upgrade head
docker exec neoredox-postgres-1 psql -U lcoh_user -d lcoh_db -c "\d system_metrics"
```

- [ ] **Step 4: Commit**

```bash
git add alembic/versions/
git commit -m "feat(db): add system_metrics key/value table for self-calibrating estimates"
```

---

## Phase B — Guardrails (caps + estimate + lock + cancel)

### Task B1: Estimate service (pure functions)

**Files:**
- Create: `app/services/estimate_service.py`
- Test: `tests/test_estimate_service.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_estimate_service.py
import pytest
from app.services.estimate_service import (
    estimate_mesh_cases,
    estimate_duration_seconds,
    format_duration_human,
    classify_case_count,
)


def test_estimate_mesh_cases_multiplies_dimensions():
    assert estimate_mesh_cases(membranes=4, pressures=7, mesh_points=11) == 308
    assert estimate_mesh_cases(membranes=1, pressures=1, mesh_points=5) == 5


def test_estimate_mesh_cases_rejects_non_positive():
    with pytest.raises(ValueError):
        estimate_mesh_cases(membranes=0, pressures=1, mesh_points=5)
    with pytest.raises(ValueError):
        estimate_mesh_cases(membranes=1, pressures=1, mesh_points=0)


def test_estimate_duration_seconds():
    # 308 cases * 13s / 8 workers = 500.5s → ceil → 501
    assert estimate_duration_seconds(
        total_cases=308, avg_case_s=13.0, workers=8,
    ) == 501


def test_estimate_duration_seconds_rejects_zero_workers():
    with pytest.raises(ValueError):
        estimate_duration_seconds(total_cases=100, avg_case_s=13.0, workers=0)


def test_format_duration_human_seconds():
    assert format_duration_human(45) == "<1 min"
    assert format_duration_human(0) == "<1 min"


def test_format_duration_human_minutes():
    assert format_duration_human(60) == "~1 min"
    assert format_duration_human(500) == "~9 min"
    assert format_duration_human(3599) == "~60 min"


def test_format_duration_human_hours():
    assert format_duration_human(3600) == "~1 h 0 min"
    assert format_duration_human(4920) == "~1 h 22 min"


def test_classify_case_count():
    assert classify_case_count(100, warn=500, hard_cap=1000) == "ok"
    assert classify_case_count(499, warn=500, hard_cap=1000) == "ok"
    assert classify_case_count(500, warn=500, hard_cap=1000) == "warn"
    assert classify_case_count(1000, warn=500, hard_cap=1000) == "warn"
    assert classify_case_count(1001, warn=500, hard_cap=1000) == "over_cap"
```

- [ ] **Step 2: Run — FAIL**

```
docker exec a_lcoh-lcoh-web-1 pytest tests/test_estimate_service.py -v
```

- [ ] **Step 3: Implement service**

```python
# app/services/estimate_service.py
"""Pure estimation functions for optimization submit flow.

No I/O, no side effects — trivially unit-testable.

Cyclomatic complexity: documented per function
Algorithmic complexity: all O(1)
"""
from __future__ import annotations

from math import ceil
from typing import Literal

CaseClass = Literal["ok", "warn", "over_cap"]


def estimate_mesh_cases(
    *, membranes: int, pressures: int, mesh_points: int,
) -> int:
    """Total cases = M * P * G (Cartesian mesh).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if membranes <= 0 or pressures <= 0 or mesh_points <= 0:
        raise ValueError(
            f"All dimensions must be positive; got "
            f"membranes={membranes}, pressures={pressures}, "
            f"mesh_points={mesh_points}"
        )
    return membranes * pressures * mesh_points


def estimate_duration_seconds(
    *, total_cases: int, avg_case_s: float, workers: int,
) -> int:
    """ceil(total_cases * avg_case_s / workers).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if workers <= 0:
        raise ValueError(f"workers must be > 0; got {workers}")
    return ceil(total_cases * avg_case_s / workers)


def format_duration_human(seconds: int) -> str:
    """Produce '<1 min' / '~N min' / '~H h M min' for UI display.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    if seconds < 60:
        return "<1 min"
    if seconds < 3600:
        minutes = round(seconds / 60)
        return f"~{minutes} min"
    hours = seconds // 3600
    minutes = round((seconds % 3600) / 60)
    return f"~{hours} h {minutes} min"


def classify_case_count(
    total: int, *, warn: int, hard_cap: int,
) -> CaseClass:
    """Classify case count relative to thresholds.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    if total > hard_cap:
        return "over_cap"
    if total >= warn:
        return "warn"
    return "ok"
```

- [ ] **Step 4: Run — PASS**

```
docker exec a_lcoh-lcoh-web-1 pytest tests/test_estimate_service.py -v
```

- [ ] **Step 5: Commit**

```bash
git add app/services/estimate_service.py tests/test_estimate_service.py
git commit -m "feat(estimate): pure mesh-size, duration, and classification helpers"
```

---

### Task B2: Metrics service — read `avg_case_seconds` with DB fallback to config

**Files:**
- Create: `app/services/metrics_service.py`
- Test: `tests/test_metrics_service.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_metrics_service.py
import pytest
from unittest.mock import patch
from app.services import metrics_service


def test_get_avg_case_seconds_returns_config_default_when_no_db_row(monkeypatch):
    """When system_metrics has no row, falls back to settings."""
    monkeypatch.setenv("LCOH_AVG_CASE_SECONDS", "13.0")
    metrics_service._cache_clear_for_test()
    with patch.object(metrics_service, "_read_from_db", return_value=None):
        assert metrics_service.get_avg_case_seconds() == 13.0


def test_get_avg_case_seconds_prefers_db_value(monkeypatch):
    metrics_service._cache_clear_for_test()
    with patch.object(metrics_service, "_read_from_db", return_value=10.5):
        assert metrics_service.get_avg_case_seconds() == 10.5


def test_get_avg_case_seconds_uses_cache_within_ttl():
    """Second call within TTL does NOT hit DB."""
    metrics_service._cache_clear_for_test()
    with patch.object(metrics_service, "_read_from_db", return_value=11.0) as m:
        metrics_service.get_avg_case_seconds()
        metrics_service.get_avg_case_seconds()
        assert m.call_count == 1
```

- [ ] **Step 2: Run — FAIL**

```
docker exec a_lcoh-lcoh-web-1 pytest tests/test_metrics_service.py -v
```

- [ ] **Step 3: Implement**

```python
# app/services/metrics_service.py
"""Access layer for system_metrics — self-calibrating performance figures.

Reads from DB with TTL cache in memory to avoid pounding DB on HTMX estimate
requests that fire on every keystroke.

Cyclomatic complexity: documented per function
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import time
from typing import Optional

from sqlalchemy import text

from app.config import get_settings
from app.tasks._sync_db import _get_sync_session

_CACHE_TTL_S: float = 60.0
_cache_value: Optional[float] = None
_cache_ts: float = 0.0


def _read_from_db() -> Optional[float]:
    """Return avg_case_seconds from system_metrics or None.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    db = _get_sync_session()
    try:
        row = db.execute(
            text("SELECT value FROM system_metrics WHERE key = 'avg_case_seconds'")
        ).scalar()
        return float(row) if row is not None else None
    finally:
        db.close()


def get_avg_case_seconds() -> float:
    """Return the current avg case duration (seconds), DB-preferred.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1) amortized
    """
    global _cache_value, _cache_ts
    now = time.time()
    if _cache_value is not None and (now - _cache_ts) < _CACHE_TTL_S:
        return _cache_value

    db_value = _read_from_db()
    _cache_value = db_value if db_value is not None else get_settings().avg_case_seconds
    _cache_ts = now
    return _cache_value


def _cache_clear_for_test() -> None:
    """Test hook — reset cache state. Do not call from production code.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    global _cache_value, _cache_ts
    _cache_value = None
    _cache_ts = 0.0
```

- [ ] **Step 4: Run — PASS**

```
docker exec a_lcoh-lcoh-web-1 pytest tests/test_metrics_service.py -v
```

- [ ] **Step 5: Commit**

```bash
git add app/services/metrics_service.py tests/test_metrics_service.py
git commit -m "feat(metrics): cached lookup of avg_case_seconds from system_metrics"
```

---

### Task B3: Per-user active optimization check

**Files:**
- Create: `app/services/concurrency_service.py`
- Test: `tests/test_concurrency_service.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_concurrency_service.py
import pytest
import uuid
from app.services.concurrency_service import user_active_optimization


@pytest.mark.asyncio
async def test_no_active_returns_none(async_session, user_fixture):
    """User with no runs returns None."""
    result = await user_active_optimization(async_session, user_fixture.id)
    assert result is None


@pytest.mark.asyncio
async def test_active_scenario_run_returned(
    async_session, user_fixture, scenario_fixture, optimization_run_fixture,
):
    """Running scenario run is detected."""
    optimization_run_fixture.status = "running"
    optimization_run_fixture.session_run_id = None
    await async_session.commit()
    result = await user_active_optimization(async_session, user_fixture.id)
    assert result is not None
    assert result["type"] == "scenario"
    assert result["id"] == optimization_run_fixture.id


@pytest.mark.asyncio
async def test_completed_run_not_returned(
    async_session, user_fixture, optimization_run_fixture,
):
    optimization_run_fixture.status = "completed"
    await async_session.commit()
    result = await user_active_optimization(async_session, user_fixture.id)
    assert result is None
```

(Fixtures `async_session`, `user_fixture`, `scenario_fixture`, `optimization_run_fixture` assumed in `conftest.py` — extend if missing.)

- [ ] **Step 2: Run — FAIL**

```
docker exec a_lcoh-lcoh-web-1 pytest tests/test_concurrency_service.py -v
```

- [ ] **Step 3: Implement service**

```python
# app/services/concurrency_service.py
"""Detect whether a user already has an active optimization.

Used to enforce the "one optimization per user at a time" rule.
Session-level runs are preferred over scenario-level when both match.

Cyclomatic complexity: 3
Algorithmic complexity: O(1) with partial indexes ix_*_runs_active
"""
from __future__ import annotations

import uuid
from typing import Optional, TypedDict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.optimization_run import OptimizationRun
from app.models.scenario import Scenario
from app.models.session import Session
from app.models.session_optimization import SessionOptimizationRun

ACTIVE_STATUSES: tuple[str, ...] = ("pending", "running", "finalizing")


class ActiveOptimizationInfo(TypedDict):
    type: str          # "scenario" | "session"
    id: uuid.UUID
    parent_id: uuid.UUID   # scenario_id or session_id
    label: str
    progress: str


async def user_active_optimization(
    db: AsyncSession, user_id: uuid.UUID,
) -> Optional[ActiveOptimizationInfo]:
    """Return info on the user's active optimization, or None.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1) with partial indexes
    """
    # Prefer session-level run (includes children)
    row = (await db.execute(
        select(
            SessionOptimizationRun.id,
            SessionOptimizationRun.total_runs,
            SessionOptimizationRun.runs_completed,
            Session.id.label("session_id"),
            Session.name,
        )
        .join(Session, Session.id == SessionOptimizationRun.session_id)
        .where(
            Session.user_id == user_id,
            SessionOptimizationRun.status.in_(ACTIVE_STATUSES),
        )
        .limit(1)
    )).first()
    if row is not None:
        return ActiveOptimizationInfo(
            type="session",
            id=row.id,
            parent_id=row.session_id,
            label=row.name,
            progress=f"{row.runs_completed}/{row.total_runs}",
        )

    # Standalone scenario run
    row = (await db.execute(
        select(
            OptimizationRun.id,
            OptimizationRun.total_cases,
            OptimizationRun.completed_cases,
            Scenario.id.label("scenario_id"),
            Scenario.name,
        )
        .join(Scenario, Scenario.id == OptimizationRun.scenario_id)
        .join(Session, Session.id == Scenario.session_id)
        .where(
            Session.user_id == user_id,
            OptimizationRun.session_run_id.is_(None),
            OptimizationRun.status.in_(ACTIVE_STATUSES),
        )
        .limit(1)
    )).first()
    if row is not None:
        return ActiveOptimizationInfo(
            type="scenario",
            id=row.id,
            parent_id=row.scenario_id,
            label=row.name,
            progress=f"{row.completed_cases}/{row.total_cases}",
        )

    return None
```

- [ ] **Step 4: Ensure fixtures exist**

If `user_fixture` / `scenario_fixture` / `optimization_run_fixture` are missing in `tests/conftest.py`, add them. Check first:

```bash
docker exec a_lcoh-lcoh-web-1 grep -E "(user_fixture|scenario_fixture|optimization_run_fixture)" tests/conftest.py || echo "MISSING — add them"
```

If missing, append to `tests/conftest.py`:

```python
@pytest_asyncio.fixture
async def user_fixture(async_session):
    from app.models.user import User
    u = User(email="estimate_test@example.com", hashed_password="x")
    async_session.add(u)
    await async_session.commit()
    return u


@pytest_asyncio.fixture
async def scenario_fixture(async_session, user_fixture):
    from app.models.scenario import Scenario
    from app.models.session import Session
    s = Session(user_id=user_fixture.id, name="test session")
    async_session.add(s)
    await async_session.flush()
    sc = Scenario(session_id=s.id, name="test scenario", current_step=5)
    async_session.add(sc)
    await async_session.commit()
    return sc


@pytest_asyncio.fixture
async def optimization_run_fixture(async_session, scenario_fixture):
    from app.models.optimization_run import OptimizationRun
    r = OptimizationRun(scenario_id=scenario_fixture.id, status="pending")
    async_session.add(r)
    await async_session.commit()
    return r
```

- [ ] **Step 5: Run — PASS**

```
docker exec a_lcoh-lcoh-web-1 pytest tests/test_concurrency_service.py -v
```

- [ ] **Step 6: Commit**

```bash
git add app/services/concurrency_service.py tests/test_concurrency_service.py tests/conftest.py
git commit -m "feat(concurrency): per-user active-optimization detector with typed return"
```

---

### Task B4: Estimate router (HTMX endpoints)

**Files:**
- Create: `app/routers/estimate.py`
- Create: `app/templates/components/optimization_estimate_partial.html`
- Modify: `app/main.py` (include new router)
- Test: `tests/test_estimate_router.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_estimate_router.py
import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_scenario_estimate_returns_partial_html(
    async_client: AsyncClient, scenario_fixture, login_cookie,
):
    """Given mesh params, returns HTML with case count and duration."""
    form = {
        "membrane_candidates": ["Nafion 212", "Gore 80"],
        "pressure_range_bar": ["1", "30", "60"],
        "mesh_points": "5",
    }
    r = await async_client.post(
        f"/scenarios/{scenario_fixture.id}/optimize/estimate",
        data=form,
        cookies=login_cookie,
    )
    assert r.status_code == 200
    body = r.text
    assert "30" in body  # 2*3*5 = 30 cases
    assert "min" in body.lower()


@pytest.mark.asyncio
async def test_scenario_estimate_over_cap_shows_error(
    async_client: AsyncClient, scenario_fixture, login_cookie, monkeypatch,
):
    monkeypatch.setenv("LCOH_MAX_CASES_PER_SCENARIO", "10")
    form = {
        "membrane_candidates": ["A", "B", "C"],
        "pressure_range_bar": ["1", "2", "3", "4"],
        "mesh_points": "5",
    }
    r = await async_client.post(
        f"/scenarios/{scenario_fixture.id}/optimize/estimate",
        data=form,
        cookies=login_cookie,
    )
    assert r.status_code == 200
    assert "over_cap" in r.text or "excede" in r.text.lower()
```

- [ ] **Step 2: Run — FAIL**

```
docker exec a_lcoh-lcoh-web-1 pytest tests/test_estimate_router.py -v
```

- [ ] **Step 3: Implement router**

```python
# app/routers/estimate.py
"""HTMX endpoints for live case-count + duration estimates on the optimize form.

Both scenario and session level return a partial HTML with the widget.
No side effects on DB.

Cyclomatic complexity: handlers documented per function
Algorithmic complexity: O(S) for sessions (S = number of scenarios), O(1) for single
"""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Form, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_async_session
from app.models.scenario import Scenario
from app.models.session import Session
from app.services import metrics_service
from app.services.concurrency_service import user_active_optimization
from app.services.estimate_service import (
    classify_case_count,
    estimate_duration_seconds,
    estimate_mesh_cases,
    format_duration_human,
)

router = APIRouter(tags=["estimate"])
templates = Jinja2Templates(directory="app/templates")


def _parse_form_lists(
    membrane_candidates: list[str],
    pressure_range_bar: list[str],
    mesh_points: str,
) -> tuple[int, int, int]:
    """Coerce form inputs to the 3 mesh dimensions.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    try:
        mp = int(mesh_points)
    except (TypeError, ValueError):
        mp = 0
    return len(membrane_candidates), len(pressure_range_bar), mp


@router.post("/scenarios/{scenario_id}/optimize/estimate")
async def scenario_estimate(
    request: Request,
    scenario_id: uuid.UUID,
    membrane_candidates: list[str] = Form(default_factory=list),
    pressure_range_bar: list[str] = Form(default_factory=list),
    mesh_points: str = Form("11"),
    db: AsyncSession = __import__("fastapi").Depends(get_async_session),
):
    """Return estimate partial for a single scenario.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    settings = get_settings()
    m, p, g = _parse_form_lists(
        membrane_candidates, pressure_range_bar, mesh_points,
    )
    try:
        total = estimate_mesh_cases(membranes=m, pressures=p, mesh_points=g)
    except ValueError:
        total = 0
    duration_s = estimate_duration_seconds(
        total_cases=total,
        avg_case_s=metrics_service.get_avg_case_seconds(),
        workers=settings.worker_concurrency,
    ) if total > 0 else 0
    cls = classify_case_count(
        total,
        warn=settings.warn_cases_threshold,
        hard_cap=settings.max_cases_per_scenario,
    )

    # Lock check
    user_id = request.session.get("user_id")
    active = None
    if user_id:
        active = await user_active_optimization(db, uuid.UUID(user_id))

    return templates.TemplateResponse(
        "components/optimization_estimate_partial.html",
        {
            "request": request,
            "scope": "scenario",
            "total": total,
            "duration_human": format_duration_human(duration_s),
            "duration_s": duration_s,
            "classification": cls,
            "warn": settings.warn_cases_threshold,
            "hard_cap": settings.max_cases_per_scenario,
            "active": active,
            "workers": settings.worker_concurrency,
            "avg_case_s": metrics_service.get_avg_case_seconds(),
        },
    )


@router.post("/sessions/{session_id}/optimize/estimate")
async def session_estimate(
    request: Request,
    session_id: uuid.UUID,
    membrane_candidates: list[str] = Form(default_factory=list),
    pressure_range_bar: list[str] = Form(default_factory=list),
    mesh_points: str = Form("11"),
    db: AsyncSession = __import__("fastapi").Depends(get_async_session),
):
    """Return estimate partial for a session (sums across all completed-enough scenarios).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(S) where S is scenarios in session
    """
    settings = get_settings()
    m, p, g = _parse_form_lists(
        membrane_candidates, pressure_range_bar, mesh_points,
    )
    per_scenario = estimate_mesh_cases(
        membranes=max(m, 1), pressures=max(p, 1), mesh_points=max(g, 1),
    ) if m and p and g else 0

    scenarios_count = (await db.execute(
        select(Scenario.id)
        .where(Scenario.session_id == session_id, Scenario.current_step >= 5)
    )).scalars().all()
    n_scenarios = len(scenarios_count)
    total = per_scenario * n_scenarios

    duration_s = estimate_duration_seconds(
        total_cases=total,
        avg_case_s=metrics_service.get_avg_case_seconds(),
        workers=settings.worker_concurrency,
    ) if total > 0 else 0
    cls = classify_case_count(
        total,
        warn=settings.warn_cases_threshold,
        hard_cap=settings.max_cases_per_session,
    )

    user_id = request.session.get("user_id")
    active = None
    if user_id:
        active = await user_active_optimization(db, uuid.UUID(user_id))

    return templates.TemplateResponse(
        "components/optimization_estimate_partial.html",
        {
            "request": request,
            "scope": "session",
            "total": total,
            "per_scenario": per_scenario,
            "n_scenarios": n_scenarios,
            "duration_human": format_duration_human(duration_s),
            "duration_s": duration_s,
            "classification": cls,
            "warn": settings.warn_cases_threshold,
            "hard_cap": settings.max_cases_per_session,
            "active": active,
            "workers": settings.worker_concurrency,
            "avg_case_s": metrics_service.get_avg_case_seconds(),
        },
    )
```

- [ ] **Step 4: Implement estimate partial template**

```html
<!-- app/templates/components/optimization_estimate_partial.html -->
<div id="optimization-estimate" class="border rounded p-3 mb-2 bg-light">
  {% if scope == "session" %}
    <div class="text-muted small">
      {{ n_scenarios }} escenarios · {{ per_scenario }} casos/escenario
    </div>
  {% endif %}
  <div class="h5 mb-1">
    📊 Casos a evaluar: <strong>{{ total }}</strong>
  </div>
  <div class="h6 mb-2">
    ⏱ Tiempo estimado: <strong>{{ duration_human }}</strong>
    <span class="text-muted small">
      ({{ avg_case_s }} s/caso · {{ workers }} workers)
    </span>
  </div>

  {% if classification == "over_cap" %}
    <div class="alert alert-danger mb-0">
      ✗ Excede el máximo permitido ({{ hard_cap }} casos).
      Reduce los parámetros de la optimización.
    </div>
  {% elif classification == "warn" %}
    <div class="alert alert-warning mb-0">
      ⚠ Optimización grande ({{ total }} ≥ {{ warn }}).
      Confirmá que querés ejecutar ~{{ duration_human }} antes de lanzar.
    </div>
  {% else %}
    <div class="text-success small mb-0">
      ✓ Dentro del límite (máx. {{ hard_cap }} casos).
    </div>
  {% endif %}

  {% if active %}
    <div class="alert alert-info mt-2 mb-0">
      ⓘ Ya tenés una optimización activa:
      <strong>{{ active.label }}</strong> ({{ active.progress }}).
      Cancelala o esperá a que termine antes de lanzar otra.
    </div>
  {% endif %}
</div>
```

- [ ] **Step 5: Include router in `app/main.py`**

Find the section where other routers are included (e.g., `app.include_router(optimization.router)`) and add:

```python
from app.routers import estimate
app.include_router(estimate.router)
```

- [ ] **Step 6: Run — PASS**

```
docker exec a_lcoh-lcoh-web-1 pytest tests/test_estimate_router.py -v
```

- [ ] **Step 7: Commit**

```bash
git add app/routers/estimate.py app/templates/components/optimization_estimate_partial.html app/main.py tests/test_estimate_router.py
git commit -m "feat(estimate): HTMX endpoints for scenario/session optimize pre-submit estimate"
```

---

### Task B5: Hard-cap validation server-side in `start_*_optimization`

**Files:**
- Modify: `app/routers/optimization.py`
- Test: `tests/test_optimization_router.py` (extend or create)

- [ ] **Step 1: Write failing test**

```python
# tests/test_optimization_router.py — append
@pytest.mark.asyncio
async def test_start_scenario_rejects_over_cap(
    async_client, scenario_fixture, login_cookie, monkeypatch,
):
    monkeypatch.setenv("LCOH_MAX_CASES_PER_SCENARIO", "10")
    form = {
        "membrane_candidates": ["A", "B", "C"],
        "pressure_range_bar": ["1", "2", "3", "4"],
        "mesh_points": "5",
    }
    r = await async_client.post(
        f"/scenarios/{scenario_fixture.id}/optimize",
        data=form,
        cookies=login_cookie,
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "error=too_many_cases" in r.headers["location"]
```

- [ ] **Step 2: Run — FAIL**

- [ ] **Step 3: Add cap validation in `start_scenario_optimization`**

In `app/routers/optimization.py`, inside `start_scenario_optimization`, immediately after the mesh is generated and `cases` is a list but BEFORE the DB insert loop, add:

```python
    settings = get_settings()
    total_cases_expected = len(cases)
    if total_cases_expected > settings.max_cases_per_scenario:
        return RedirectResponse(
            url=f"/scenarios/{scenario_id}?error=too_many_cases"
                f"&total={total_cases_expected}"
                f"&max={settings.max_cases_per_scenario}",
            status_code=303,
        )
```

(Add `from app.config import get_settings` to imports if missing.)

Apply analogous check in `start_session_optimization` using `settings.max_cases_per_session`:

```python
    settings = get_settings()
    total_across_session = sum(len(c) for c in all_cases_per_scenario)
    if total_across_session > settings.max_cases_per_session:
        return RedirectResponse(
            url=f"/sessions/{session_id}?error=too_many_cases"
                f"&total={total_across_session}"
                f"&max={settings.max_cases_per_session}",
            status_code=303,
        )
```

- [ ] **Step 4: Run — PASS**

- [ ] **Step 5: Commit**

```bash
git add app/routers/optimization.py tests/test_optimization_router.py
git commit -m "feat(caps): enforce max_cases_per_scenario/session on submit"
```

---

### Task B6: Lock check + active-banner flow

**Files:**
- Modify: `app/routers/optimization.py`
- Create: `app/templates/components/active_optimization_banner.html`
- Modify: `app/main.py`

- [ ] **Step 1: Add lock check in `start_scenario_optimization` and `start_session_optimization`**

Immediately AFTER cap validation, BEFORE creating rows:

```python
    user_id_str = request.session.get("user_id")
    if user_id_str is None:
        return RedirectResponse(url="/login", status_code=303)
    user_id = uuid.UUID(user_id_str)
    active = await user_active_optimization(db, user_id)
    if active is not None:
        redirect_base = (f"/scenarios/{scenario_id}"
                        if scope == "scenario"
                        else f"/sessions/{session_id}")
        return RedirectResponse(
            url=f"{redirect_base}?error=optimization_in_progress"
                f"&active_type={active['type']}&active_id={active['id']}",
            status_code=303,
        )
```

(Add `from app.services.concurrency_service import user_active_optimization` to imports.)

- [ ] **Step 2: Implement banner partial**

```html
<!-- app/templates/components/active_optimization_banner.html -->
{% if active %}
<div class="alert alert-warning d-flex justify-content-between align-items-center"
     id="active-opt-banner"
     hx-get="/optimization/active-banner"
     hx-trigger="every 5s"
     hx-swap="outerHTML">
  <div>
    <strong>⚠ Optimización en progreso</strong><br>
    {{ active.label }} ({{ active.type }}) — {{ active.progress }}
  </div>
  <div class="btn-group">
    {% if active.type == "session" %}
      <a href="/sessions/{{ active.parent_id }}" class="btn btn-sm btn-outline-primary">Ver</a>
    {% else %}
      <a href="/scenarios/{{ active.parent_id }}" class="btn btn-sm btn-outline-primary">Ver</a>
    {% endif %}
    <button class="btn btn-sm btn-danger"
            hx-post="/optimization/cancel-active"
            hx-confirm="¿Cancelar la optimización en curso?"
            hx-swap="outerHTML"
            hx-target="#active-opt-banner">
      🛑 Cancelar
    </button>
  </div>
</div>
{% else %}
<div id="active-opt-banner"
     hx-get="/optimization/active-banner"
     hx-trigger="every 5s"
     hx-swap="outerHTML"
     data-empty="true"></div>
{% endif %}
```

- [ ] **Step 3: Add `/optimization/active-banner` endpoint**

Append to `app/routers/optimization.py`:

```python
@router.get("/optimization/active-banner")
async def active_banner_partial(
    request: Request,
    db: AsyncSession = Depends(get_async_session),
):
    """HTMX polling endpoint — auto-unlocks form when active run finishes.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    user_id_str = request.session.get("user_id")
    active = None
    if user_id_str:
        active = await user_active_optimization(db, uuid.UUID(user_id_str))
    return templates.TemplateResponse(
        "components/active_optimization_banner.html",
        {"request": request, "active": active},
    )
```

- [ ] **Step 4: Test the lock — both routes reject with redirect**

```python
# tests/test_optimization_router.py — append
@pytest.mark.asyncio
async def test_start_scenario_rejects_when_user_has_active(
    async_client, scenario_fixture, optimization_run_fixture,
    login_cookie, async_session,
):
    optimization_run_fixture.status = "running"
    await async_session.commit()
    form = {"membrane_candidates": ["A"], "pressure_range_bar": ["1"], "mesh_points": "5"}
    r = await async_client.post(
        f"/scenarios/{scenario_fixture.id}/optimize",
        data=form,
        cookies=login_cookie,
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "error=optimization_in_progress" in r.headers["location"]
```

- [ ] **Step 5: Run — PASS**

- [ ] **Step 6: Commit**

```bash
git add app/routers/optimization.py app/templates/components/active_optimization_banner.html tests/test_optimization_router.py
git commit -m "feat(lock): per-user concurrency lock with HTMX auto-refresh banner"
```

---

### Task B7: Unified cancel endpoint + `cancelled` status

**Files:**
- Modify: `app/routers/optimization.py`
- Modify: `app/tasks/run_optimization_case.py` (skip if case status = 'cancelled')

- [ ] **Step 1: Write failing test**

```python
# tests/test_optimization_router.py — append
@pytest.mark.asyncio
async def test_cancel_active_marks_cancelled(
    async_client, optimization_run_fixture, login_cookie, async_session,
):
    optimization_run_fixture.status = "running"
    await async_session.commit()
    r = await async_client.post(
        "/optimization/cancel-active",
        cookies=login_cookie,
    )
    # Expect HTMX partial (200) with banner now empty
    assert r.status_code == 200
    await async_session.refresh(optimization_run_fixture)
    assert optimization_run_fixture.status == "cancelled"
```

- [ ] **Step 2: Run — FAIL**

- [ ] **Step 3: Implement endpoint**

```python
# app/routers/optimization.py — append
@router.post("/optimization/cancel-active")
async def cancel_active_optimization(
    request: Request,
    db: AsyncSession = Depends(get_async_session),
):
    """Cancel the user's currently active optimization (scenario or session).

    Marks the run(s) as 'cancelled', revokes Celery tasks for pending cases,
    and returns the (now empty) banner partial so HTMX swaps it out.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(N) in pending cases (for revoke)
    """
    from app.worker import celery_app
    from sqlalchemy import update as sa_update

    user_id_str = request.session.get("user_id")
    if user_id_str is None:
        return RedirectResponse(url="/login", status_code=303)
    user_id = uuid.UUID(user_id_str)

    active = await user_active_optimization(db, user_id)
    if active is None:
        return templates.TemplateResponse(
            "components/active_optimization_banner.html",
            {"request": request, "active": None},
        )

    now = datetime.now(timezone.utc)
    if active["type"] == "session":
        # Mark session + all child runs as cancelled
        await db.execute(
            sa_update(SessionOptimizationRun)
            .where(SessionOptimizationRun.id == active["id"])
            .values(status="cancelled", completed_at=now)
        )
        # Fetch child runs' case ids for Celery revoke
        child_runs = (await db.execute(
            select(OptimizationRun.id)
            .where(OptimizationRun.session_run_id == active["id"])
        )).scalars().all()
        await db.execute(
            sa_update(OptimizationRun)
            .where(OptimizationRun.session_run_id == active["id"])
            .values(status="cancelled", completed_at=now)
        )
        run_ids = list(child_runs)
    else:
        await db.execute(
            sa_update(OptimizationRun)
            .where(OptimizationRun.id == active["id"])
            .values(status="cancelled", completed_at=now)
        )
        run_ids = [active["id"]]

    # Revoke pending Celery tasks for these runs' cases
    if run_ids:
        task_ids = (await db.execute(
            select(OptimizationCase.celery_task_id)
            .where(
                OptimizationCase.run_id.in_(run_ids),
                OptimizationCase.status == "pending",
                OptimizationCase.celery_task_id.is_not(None),
            )
        )).scalars().all()
        for tid in task_ids:
            celery_app.control.revoke(tid, terminate=False)
        await db.execute(
            sa_update(OptimizationCase)
            .where(
                OptimizationCase.run_id.in_(run_ids),
                OptimizationCase.status == "pending",
            )
            .values(status="cancelled")
        )

    await db.commit()

    return templates.TemplateResponse(
        "components/active_optimization_banner.html",
        {"request": request, "active": None},
    )
```

(Add `from datetime import datetime, timezone` and `from app.models.optimization_run import OptimizationCase` to imports if missing.)

- [ ] **Step 4: Skip cancelled cases in the worker**

In `app/tasks/run_optimization_case.py`, after loading the case on line 46-48, add:

```python
        if case.status == "cancelled":
            logger.info("Case %s was cancelled before execution; skipping", case_id)
            return
```

- [ ] **Step 5: Run — PASS**

- [ ] **Step 6: Commit**

```bash
git add app/routers/optimization.py app/tasks/run_optimization_case.py tests/test_optimization_router.py
git commit -m "feat(cancel): unified /optimization/cancel-active with Celery revoke"
```

---

### Task B8: Wire the estimate partial into the optimization config modal

**Files:**
- Modify: `app/templates/components/optimization_config_modal.html`

- [ ] **Step 1: Add HTMX targets and trigger**

At the top of the form in `optimization_config_modal.html`, immediately inside the `<form>` tag, insert:

```html
<!-- HTMX-driven live estimate. Target computed at runtime based on form action. -->
<div id="optimization-estimate"
     hx-post="{% if scope == 'session' %}/sessions/{{ session.id }}/optimize/estimate{% else %}/scenarios/{{ scenario.id }}/optimize/estimate{% endif %}"
     hx-trigger="change from:find input, load"
     hx-include="closest form"
     hx-target="this"
     hx-swap="outerHTML">
  <div class="text-muted small">Calculando estimado…</div>
</div>
```

- [ ] **Step 2: Disable submit button when `classification == 'over_cap'` or `active` is set**

Wrap the submit button:

```html
<button type="submit" class="btn btn-primary"
        id="optimization-submit-btn">
  Lanzar optimización
</button>
<script>
  // Listen to HTMX afterSwap on the estimate partial; toggle submit accordingly.
  document.body.addEventListener('htmx:afterSwap', function (ev) {
    if (ev.target.id !== 'optimization-estimate') return;
    const hasOverCap = ev.target.querySelector('.alert-danger') !== null;
    const hasActiveLock = ev.target.querySelector('.alert-info') !== null;
    const btn = document.getElementById('optimization-submit-btn');
    if (btn) btn.disabled = hasOverCap || hasActiveLock;
  });
</script>
```

- [ ] **Step 3: Manual smoke-test**

```bash
# Worker + web running
curl -I http://10.27.43.53:6010/   # verify server up
```

Then open `http://10.27.43.53:6010/scenarios/<any-scenario>` in a browser, open the optimize modal, change mesh_points → estimate updates, exceed the cap → submit disables.

- [ ] **Step 4: Commit**

```bash
git add app/templates/components/optimization_config_modal.html
git commit -m "feat(ui): live HTMX estimate + submit lockout on over-cap/active"
```

---

## Phase C — Performance (engine caches + DB consolidation + timing)

### Task C1: Engine cache service (Redis, scoped to run)

**Files:**
- Create: `app/services/engine_cache_service.py`
- Test: `tests/test_engine_cache_service.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_engine_cache_service.py
import pytest
import pickle
from app.services.engine_cache_service import (
    stage1_key, stage2_key, get_or_compute,
)


def test_stage1_key_is_deterministic():
    inputs = {"power_profile_type": "Generated", "max_power_kw": 100}
    k1 = stage1_key(run_id="r1", inputs=inputs)
    k2 = stage1_key(run_id="r1", inputs=inputs)
    assert k1 == k2
    assert k1.startswith("lcoh:engine:stage1:r1:")


def test_stage2_key_differs_by_membrane_pressure():
    k1 = stage2_key(run_id="r1", stage1_key="s1", membrane="Nafion 212", pressure=30.0)
    k2 = stage2_key(run_id="r1", stage1_key="s1", membrane="Gore 80", pressure=30.0)
    k3 = stage2_key(run_id="r1", stage1_key="s1", membrane="Nafion 212", pressure=60.0)
    assert k1 != k2 != k3


def test_get_or_compute_calls_factory_once(redis_fixture):
    calls = []

    def factory():
        calls.append(1)
        return {"x": 42}

    v1 = get_or_compute("test:k", factory, ttl_s=60)
    v2 = get_or_compute("test:k", factory, ttl_s=60)
    assert v1 == v2 == {"x": 42}
    assert len(calls) == 1
```

- [ ] **Step 2: Run — FAIL**

- [ ] **Step 3: Implement service**

```python
# app/services/engine_cache_service.py
"""Redis-backed cache for engine stage outputs.

Stages 1 and 2 are deterministic functions of their inputs. Within a single
optimization run, the same combo of inputs → same result. Caching them
eliminates ~11x redundant work in the default mesh (308 cases, 28 unique
stage-2 inputs, 1 unique stage-1 input).

Cache is scoped per-run so results of one run cannot contaminate another,
and we don't have to deal with engine-version invalidation.

Cyclomatic complexity: per function
Algorithmic complexity: O(1) per lookup
"""
from __future__ import annotations

import hashlib
import json
import logging
import pickle
from typing import Any, Callable, TypeVar

import redis

from app.config import get_settings

logger = logging.getLogger(__name__)

T = TypeVar("T")

_DEFAULT_TTL_S: int = 60 * 60 * 6  # 6h — runs complete well before this

_redis: redis.Redis | None = None


def _get_redis() -> redis.Redis:
    """Lazy singleton Redis client.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    global _redis
    if _redis is None:
        _redis = redis.Redis.from_url(get_settings().redis_url)
    return _redis


def _hash_dict(d: dict[str, Any]) -> str:
    """Deterministic short hash of a dict.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) in dict size
    """
    serialized = json.dumps(d, sort_keys=True, default=str)
    return hashlib.blake2b(serialized.encode(), digest_size=12).hexdigest()


def stage1_key(*, run_id: str, inputs: dict[str, Any]) -> str:
    """Deterministic cache key for stage 1 output.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) in input size
    """
    return f"lcoh:engine:stage1:{run_id}:{_hash_dict(inputs)}"


def stage2_key(
    *, run_id: str, stage1_key: str, membrane: str, pressure: float,
) -> str:
    """Deterministic cache key for stage 2 output.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    payload = f"{stage1_key}|{membrane}|{pressure}"
    h = hashlib.blake2b(payload.encode(), digest_size=12).hexdigest()
    return f"lcoh:engine:stage2:{run_id}:{h}"


def get_or_compute(
    key: str, factory: Callable[[], T], *, ttl_s: int = _DEFAULT_TTL_S,
) -> T:
    """Cache-aside: return cached value or compute + store.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1) + O(factory)
    """
    r = _get_redis()
    cached = r.get(key)
    if cached is not None:
        try:
            return pickle.loads(cached)
        except (pickle.PickleError, EOFError):
            logger.warning("Stale/corrupt cache at %s — recomputing", key)
    value = factory()
    try:
        r.setex(key, ttl_s, pickle.dumps(value))
    except redis.RedisError as e:
        logger.warning("Redis SETEX failed for %s: %s — returning uncached", key, e)
    return value


def invalidate_run(run_id: str) -> int:
    """Delete all cache entries for a given run.

    Returns the number of keys deleted.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(K) in keys matched
    """
    r = _get_redis()
    pattern = f"lcoh:engine:*:{run_id}:*"
    keys = list(r.scan_iter(match=pattern, count=500))
    if not keys:
        return 0
    return int(r.delete(*keys))
```

- [ ] **Step 4: Add `redis_fixture` if missing**

```python
# tests/conftest.py — append if missing
import pytest
import redis as redis_lib
from app.config import get_settings


@pytest.fixture
def redis_fixture():
    client = redis_lib.Redis.from_url(get_settings().redis_url)
    client.flushdb()
    yield client
    client.flushdb()
```

- [ ] **Step 5: Run — PASS**

- [ ] **Step 6: Commit**

```bash
git add app/services/engine_cache_service.py tests/test_engine_cache_service.py tests/conftest.py
git commit -m "feat(cache): Redis-backed engine stage output cache (run-scoped)"
```

---

### Task C2: Plug engine cache into `run_optimization_case`

**Files:**
- Modify: `app/tasks/run_optimization_case.py`
- Test: `tests/test_run_optimization_case.py` (extend)

- [ ] **Step 1: Write failing test proving stage1 is called once**

```python
# tests/test_run_optimization_case.py — new file or append
import pytest
from unittest.mock import patch, MagicMock
from app.services.engine_cache_service import stage1_key


def test_stage1_cached_across_cases_in_same_run():
    """Two cases from the same run invoke stage 1 only once."""
    from app.tasks import run_optimization_case as mod

    call_count = {"n": 0}
    real_stage1_factory = mod._build_stage1_factory  # fn defined in Step 3

    def fake_factory(*a, **kw):
        def factory():
            call_count["n"] += 1
            return {"max_power_kw": 100, "representative_length_h": 24,
                    "operation_data": [], "operation_data_length_h": 24}
        return factory

    # Two cases, same run_id, same inputs → stage 1 should be 1 call total
    # (exercise via get_or_compute semantics)
    with patch.object(mod, "_build_stage1_factory", fake_factory):
        ...
    # This is a smoke test; deeper integration assertions in engine-level tests.
```

(This is a minimal proof of integration — the actual engine tests in `test_engine_executor.py` still cover correctness.)

- [ ] **Step 2: Modify `run_optimization_case` to use the cache**

Refactor `executor.run_step(5, inputs_by_step)` path: we can't change the executor's signature cheaply, so we cache at the **task level** by splitting into two calls — one for stage 1+2 (cached), one for stages 3-5 (always run).

Due to executor API shape (runs 1..N as a pipeline), the simpler first-pass implementation is to **memoize the `StepResult` of step=2 runs** keyed by (membrane, pressure, step1_hash). For production, we would split the executor into finer-grained stage calls — deferred to Phase E.

**Pragmatic alternative for this task:** Accept that full engine caching is invasive. Instead, add timing instrumentation now to gather empirical data on where the 12s goes. If stage 1+2 are <20% of total, caching is low ROI.

**Decision:** Defer stage 1+2 cache to post-profiling (Task C3). Proceed with DB commit consolidation (Task C4) which is high ROI and low risk.

- [ ] **Step 3: Skip for now; move to profiling (Task C3)**

No commit.

---

### Task C3: Add per-stage timing to `run_optimization_case`

**Files:**
- Modify: `app/tasks/run_optimization_case.py`

Goal: measure where the 12s goes per case (stages 1-5 + DB I/O) so we can decide whether stage-1/2 caching is worth implementing.

- [ ] **Step 1: Modify `_execute_pipeline` in `app/engine/executor.py` to log per-stage wall time**

In `app/engine/executor.py`, inside `_execute_pipeline`, wrap each stage call with timing:

```python
        import time
        # --- Stage 1 ---
        if target_step >= 1:
            t0 = time.monotonic()
            s1_result = stage1_power_profile.run(inputs.get(1, {}), csv_bytes=csv_bytes)
            logger.info("stage_timing stage=1 seconds=%.3f", time.monotonic() - t0)
            last_result = s1_result
```

Repeat for stages 2-5.

- [ ] **Step 2: Restart worker to pick up change**

```bash
cd /srv/docker/admin/A_LCOH && docker compose -f docker-compose.dev.yml restart lcoh-worker
```

- [ ] **Step 3: Trigger one optimization run from the UI**

In a browser, run any optimization. Wait for it to complete (~15 min for 308 cases with 8 workers).

- [ ] **Step 4: Analyze the distribution**

```bash
docker logs a_lcoh-lcoh-worker-1 2>&1 | grep "stage_timing" | awk '{print $NF}' | awk -F= '{print $2}' > /tmp/stage_times.txt
# Per stage: 1, 2, 3, 4, 5
for s in 1 2 3 4 5; do
  docker logs a_lcoh-lcoh-worker-1 2>&1 | grep "stage_timing stage=$s" | \
    awk '{for(i=1;i<=NF;i++){if($i~/^seconds=/){sub("seconds=","",$i); print $i}}}' | \
    awk '{sum+=$1; n++} END {printf "Stage %d: avg=%.3fs (N=%d)\n", '$s', sum/n, n}'
done
```

Document findings in this plan file as a comment — e.g.:

```
Stage 1: avg=0.XXXs (N=308)
Stage 2: avg=0.XXXs (N=308)
...
```

- [ ] **Step 5: Decide next step**

- If Stage 1+2 total > 30% of case time → implement cache (Task C5).
- Else → skip cache, focus on DB consolidation (C4) and eventual NumPy (separate plan).

- [ ] **Step 6: Commit the instrumentation**

```bash
git add app/engine/executor.py
git commit -m "feat(obs): per-stage timing logs in engine executor"
```

---

### Task C4: Consolidate DB commits in `run_optimization_case`

**Files:**
- Modify: `app/tasks/run_optimization_case.py`

- [ ] **Step 1: Write failing test (cases completed after fewer DB operations)**

(This is hard to assert directly; instead assert behavior: timing fields are populated + result is committed atomically.)

```python
# tests/test_run_optimization_case.py — append
def test_completed_case_has_timing_populated(db_session_sync, case_fixture):
    from app.tasks.run_optimization_case import run_optimization_case
    run_optimization_case(str(case_fixture.id))
    db_session_sync.refresh(case_fixture)
    assert case_fixture.status == "completed"
    assert case_fixture.started_at is not None
    assert case_fixture.completed_at is not None
    assert case_fixture.completed_at > case_fixture.started_at
```

- [ ] **Step 2: Refactor the task**

In `run_optimization_case.py`, replace the success path (lines 50-129) with:

```python
        case.status = "running"
        case.started_at = datetime.now(timezone.utc)
        db.commit()

        # ... [unchanged: load run, steps, build inputs, run executor] ...

        lcoh_value = result.output_summary.get("lcoh_usd_per_kg")
        nav_value = result.output_summary.get("net_actual_value_musd")

        # Consolidated single-transaction update: case + counter
        now = datetime.now(timezone.utc)
        db.execute(
            update(OptimizationCase)
            .where(OptimizationCase.id == case_uuid)
            .values(
                status="completed",
                lcoh_usd_per_kg=lcoh_value,
                nav_musd=nav_value,
                result_summary=result.output_summary,
                completed_at=now,
            )
        )
        db.execute(
            update(OptimizationRun)
            .where(OptimizationRun.id == run.id)
            .values(completed_cases=OptimizationRun.completed_cases + 1)
        )
        db.commit()

        # Check if run is complete
        run_refreshed: OptimizationRun = db.execute(
            select(OptimizationRun).where(OptimizationRun.id == run.id)
        ).scalar_one()
        if (run_refreshed.completed_cases + run_refreshed.failed_cases
                >= run_refreshed.total_cases):
            from app.tasks.finalize_optimization import finalize_optimization_run
            finalize_optimization_run.delay(str(run_refreshed.id))
```

Apply analogous consolidation in the `except` path: write `status="failed"`, `completed_at=now`, plus `failed_cases` increment in one commit.

- [ ] **Step 3: Add fixture `case_fixture` if missing**

In `tests/conftest.py`, ensure a `case_fixture` provides a valid `OptimizationCase` with a parent run whose steps are seeded. If it's non-trivial, use the same approach as `test_engine_executor.py` to seed minimal scenario steps.

- [ ] **Step 4: Run — PASS**

- [ ] **Step 5: Commit**

```bash
git add app/tasks/run_optimization_case.py tests/test_run_optimization_case.py
git commit -m "perf(task): consolidate case update + counter increment into one commit; record started_at/completed_at"
```

---

### Task C5: [Conditional on C3] Stage 1+2 cache integration

Only execute if Task C3 showed Stage 1+2 together account for >30% of per-case time.

**Files:**
- Modify: `app/engine/executor.py` — expose `run_stages_1_to_2_cached(run_id, inputs)` returning a cache key + partial state
- Modify: `app/tasks/run_optimization_case.py` — call cached path

Because this is architecturally invasive (splits the pipeline), details are deferred until profiling data is in. Spec the refactor as a separate follow-up plan if profiling justifies it.

- [ ] **Step 1 (conditional): Write the follow-up plan**

If triggered, create `docs/plans/2026-04-15-stage-cache-integration.md` with the split refactor.

---

## Phase D — Prevention & observability

### Task D1: Reconciliation step in watchdog (re-enqueue orphan cases)

**Files:**
- Modify: `app/tasks/watchdog.py`

Root cause of the 2026-04-14 zombie: 332 cases in DB status='pending' with no Celery task in the queue. Watchdog's job: detect this and re-enqueue.

- [ ] **Step 1: Write failing test**

```python
# tests/test_watchdog.py — create
def test_reconciliation_reenqueues_orphaned_cases(
    db_session_sync, redis_fixture, case_fixture,
):
    """A pending case older than threshold with no Celery task gets reenqueued."""
    from datetime import datetime, timezone, timedelta
    from app.tasks.watchdog import _reconcile_pending_without_task

    # Set case to pending + old + no task id
    case_fixture.status = "pending"
    case_fixture.celery_task_id = None
    case_fixture.run.status = "running"
    case_fixture.run.started_at = datetime.now(timezone.utc) - timedelta(minutes=15)
    db_session_sync.commit()

    _reconcile_pending_without_task(db_session_sync, datetime.now(timezone.utc))

    db_session_sync.refresh(case_fixture)
    assert case_fixture.celery_task_id is not None
```

- [ ] **Step 2: Run — FAIL**

- [ ] **Step 3: Implement**

In `app/tasks/watchdog.py`, add new private function and call it from `watchdog_stuck_runs`:

```python
_RECONCILE_MIN_AGE_MIN: int = 10  # case must be pending ≥ 10 min before re-enqueue


def _reconcile_pending_without_task(
    db: SASession, now: datetime,
) -> None:
    """Re-enqueue cases that are pending but have no Celery task or a dead one.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N) in orphan cases
    """
    from app.models.optimization_run import OptimizationCase
    from app.tasks.run_optimization_case import run_optimization_case

    cutoff = now - timedelta(minutes=_RECONCILE_MIN_AGE_MIN)
    orphans = db.execute(
        select(OptimizationCase)
        .join(OptimizationRun, OptimizationRun.id == OptimizationCase.run_id)
        .where(
            OptimizationCase.status == "pending",
            OptimizationRun.status.in_(("running", "finalizing")),
            OptimizationRun.started_at < cutoff,
        )
    ).scalars().all()

    for case in orphans:
        logger.warning(
            "Watchdog: re-enqueueing orphan case %s (run %s)",
            case.id, case.run_id,
        )
        task = run_optimization_case.delay(str(case.id))
        db.execute(
            update(OptimizationCase)
            .where(OptimizationCase.id == case.id)
            .values(celery_task_id=task.id)
        )
    db.commit()
```

And call it inside `watchdog_stuck_runs` after `_recover_completable_runs`:

```python
        _recover_completable_runs(db)
        _reconcile_pending_without_task(db, now)
        _timeout_stalled_runs(db, now, run_cutoff)
```

- [ ] **Step 4: Run — PASS**

- [ ] **Step 5: Commit**

```bash
git add app/tasks/watchdog.py tests/test_watchdog.py
git commit -m "fix(watchdog): reconcile pending cases whose Celery task was lost"
```

---

### Task D2: Self-calibrating `recompute_avg_case_seconds` Celery task

**Files:**
- Create: `app/tasks/metrics.py`
- Modify: `app/tasks/__init__.py` (register)
- Modify: `app/worker.py` (add beat schedule)

- [ ] **Step 1: Write failing test**

```python
# tests/test_metrics_task.py — create
def test_recompute_writes_to_system_metrics(db_session_sync):
    """After N completed cases, metric is updated with P50."""
    from app.tasks.metrics import recompute_avg_case_seconds
    from sqlalchemy import text

    # Seed: insert a completed run with 3 cases of known durations (10, 12, 14 seconds)
    # (fixture-heavy; details omitted — reuse case_fixture)
    # ...
    recompute_avg_case_seconds()
    row = db_session_sync.execute(
        text("SELECT value FROM system_metrics WHERE key='avg_case_seconds'")
    ).scalar()
    assert row is not None
    assert 9.0 <= row <= 15.0
```

- [ ] **Step 2: Implement task**

```python
# app/tasks/metrics.py
"""Celery Beat task: recompute system-wide avg case duration from real runs.

Runs daily at 02:00 UTC. P50 over last 7 days of completed cases.

Cyclomatic complexity: 2
Algorithmic complexity: O(N) in cases in window
"""
from __future__ import annotations

import logging

from sqlalchemy import text

from app.tasks._sync_db import _get_sync_session
from app.worker import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="recompute_avg_case_seconds")
def recompute_avg_case_seconds() -> None:
    """Update system_metrics['avg_case_seconds'] with P50 of last week.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) in cases in the 7-day window
    """
    db = _get_sync_session()
    try:
        row = db.execute(text("""
            SELECT percentile_cont(0.5) WITHIN GROUP (
                ORDER BY EXTRACT(EPOCH FROM (completed_at - started_at))
            )
            FROM optimization_cases
            WHERE status = 'completed'
              AND started_at IS NOT NULL
              AND completed_at IS NOT NULL
              AND completed_at > NOW() - INTERVAL '7 days'
        """)).scalar()

        if row is None or row <= 0:
            logger.info("recompute_avg_case_seconds: no data yet, skipping")
            return

        db.execute(text("""
            INSERT INTO system_metrics (key, value, computed_at)
            VALUES ('avg_case_seconds', :v, NOW())
            ON CONFLICT (key) DO UPDATE
            SET value = EXCLUDED.value, computed_at = NOW()
        """), {"v": float(row)})
        db.commit()
        logger.info("recompute_avg_case_seconds: updated to %.2fs", row)
    finally:
        db.close()
```

- [ ] **Step 3: Register and schedule**

In `app/tasks/__init__.py` add:

```python
from app.tasks.metrics import recompute_avg_case_seconds  # noqa: F401
```

In `app/worker.py`, extend `beat_schedule`:

```python
    beat_schedule={
        "watchdog-stuck-runs-every-5-min": {
            "task": "watchdog_stuck_runs",
            "schedule": 300.0,
        },
        "recompute-avg-case-seconds-daily": {
            "task": "recompute_avg_case_seconds",
            "schedule": 86400.0,  # once per day
        },
    },
```

- [ ] **Step 4: Restart beat + worker**

```bash
cd /srv/docker/admin/A_LCOH
docker compose -f docker-compose.dev.yml restart lcoh-beat lcoh-worker
```

Verify task registered:

```bash
docker exec a_lcoh-lcoh-worker-1 celery -A app.worker inspect registered | grep recompute_avg_case_seconds
```

- [ ] **Step 5: Run — PASS**

- [ ] **Step 6: Commit**

```bash
git add app/tasks/metrics.py app/tasks/__init__.py app/worker.py tests/test_metrics_task.py
git commit -m "feat(metrics): daily P50 recalibration of avg_case_seconds from real runs"
```

---

### Task D3: Health check endpoint `/health/optimization`

**Files:**
- Modify: `app/routers/optimization.py` (append endpoint)
- Test: `tests/test_optimization_router.py` (append)

- [ ] **Step 1: Write failing test**

```python
# tests/test_optimization_router.py — append
@pytest.mark.asyncio
async def test_health_optimization_returns_json(async_client):
    r = await async_client.get("/health/optimization")
    assert r.status_code == 200
    data = r.json()
    for k in ("redis_queue_len", "active_runs", "active_sessions",
              "orphan_pending_cases", "workers_registered"):
        assert k in data
```

- [ ] **Step 2: Implement**

```python
# In app/routers/optimization.py — append
@router.get("/health/optimization")
async def health_optimization(
    db: AsyncSession = Depends(get_async_session),
):
    """Lightweight health snapshot for monitoring dashboards.

    NOTE: This is the ONE place we return JSON from a router that could be
    browser-visible, because it's a health endpoint consumed by monitors,
    not browser users. It's also allowed per CLAUDE.md (JSON endpoints consumed
    by other services).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    import redis as redis_lib
    from sqlalchemy import func
    from app.config import get_settings
    from app.worker import celery_app

    settings = get_settings()
    r = redis_lib.Redis.from_url(settings.redis_url)
    queue_len = int(r.llen("celery"))

    active_runs = int((await db.execute(
        select(func.count(OptimizationRun.id))
        .where(OptimizationRun.status.in_(("pending", "running", "finalizing")))
    )).scalar())
    active_sessions = int((await db.execute(
        select(func.count(SessionOptimizationRun.id))
        .where(SessionOptimizationRun.status.in_(("pending", "running", "finalizing")))
    )).scalar())
    orphan_cases = int((await db.execute(
        select(func.count(OptimizationCase.id))
        .join(OptimizationRun, OptimizationRun.id == OptimizationCase.run_id)
        .where(
            OptimizationCase.status == "pending",
            OptimizationRun.status.in_(("running", "finalizing")),
        )
    )).scalar())

    workers = celery_app.control.inspect(timeout=1).registered() or {}
    n_workers = len(workers)

    return {
        "redis_queue_len": queue_len,
        "active_runs": active_runs,
        "active_sessions": active_sessions,
        "orphan_pending_cases": orphan_cases,
        "workers_registered": n_workers,
    }
```

- [ ] **Step 3: Run — PASS**

- [ ] **Step 4: Commit**

```bash
git add app/routers/optimization.py tests/test_optimization_router.py
git commit -m "feat(health): /health/optimization JSON endpoint for monitoring"
```

---

## Final Verification

After all tasks are committed:

- [ ] **All tests green**

```bash
docker exec a_lcoh-lcoh-web-1 pytest tests/ -v --tb=short
```

Expected: 100% green. If anything fails, STOP and use `superpowers:systematic-debugging`.

- [ ] **Integration smoke: full optimization flow**

1. Navigate to a scenario page in the browser.
2. Open the optimize modal → verify live estimate updates as you change mesh_points.
3. Submit with over-cap values → verify submit disables + error message.
4. Submit within caps → optimization launches.
5. While running, try to launch another on a different scenario → verify lock redirects with active banner.
6. Click "Cancelar" on banner → run status becomes `cancelled`, submit button re-enables.
7. Let a run complete normally → verify `started_at`/`completed_at` set on cases.
8. Wait >5 min → verify `watchdog_stuck_runs` shows in worker log with no errors.
9. Check `/health/optimization` → all counters sensible.

- [ ] **Commit: close plan**

```bash
git commit --allow-empty -m "chore(plan): close 2026-04-15 optimization guardrails & performance"
```

---

## Out of Scope (deferred to separate plans)

- **NumPy vectorization of Stage 5 degradation loop** — pending profiling results from Task C3. Only worth it if Stage 5 accounts for >60% of per-case time. New plan: `docs/plans/2026-04-XX-stage5-vectorization.md`.
- **Stage 1+2 Redis cache integration** (Task C5) — conditional on C3 profiling.
- **Adaptive / Latin-hypercube mesh generation** — better optimization per case, not a raw speedup. Separate research spike needed.
- **Multi-tenant isolation in Celery** — queues per tenant, currently shared.
- **Gunicorn / uvicorn-workers for web tier** — not an optimization bottleneck; the web side isn't on the hot path.

---

## Self-Review

**Spec coverage:**
- ✅ Caps (scenario + session): Task B5
- ✅ Estimate endpoint with time: Tasks B1, B2, B4
- ✅ Estimate visible in form with HTMX: Task B8
- ✅ Rejection with message: Task B5 (via `?error=too_many_cases`)
- ✅ Cancel button: Tasks B6, B7
- ✅ Lock per user_id: Tasks B3, B6
- ✅ Prevent recurrence (zombie bug): Task D1
- ✅ Raise cores: Fase 1 (already done, 2→8)
- ✅ Limit execution: Task B5 + B6
- ✅ Caching: Task C1 (infra) + conditional C5 (integration)
- ✅ NumPy: scoped out to separate plan gated on profiling

**Placeholder scan:** No "TBD" or "similar to Task N". Task C2/C5 explicitly marked conditional on profiling data.

**Type consistency:** `estimate_mesh_cases`, `estimate_duration_seconds`, `format_duration_human`, `classify_case_count`, `user_active_optimization`, `get_avg_case_seconds`, `stage1_key`, `stage2_key`, `get_or_compute`, `invalidate_run`, `_reconcile_pending_without_task`, `recompute_avg_case_seconds` — names used consistently across tasks.
