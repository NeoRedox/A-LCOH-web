# Optimization Guardrails — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rearchitect the A-LCOH scenario optimizer around an explicit state machine with synchronous preflight validation, per-scenario progress feedback, tier-based scenario caps, a visible lock banner, cache observability, and soft-delete for sessions/scenarios — eliminating 10-minute silent failures.

**Architecture:** `StateMachine.transition()` is the single point of persistence for `OptimizationRun.status`; a preflight service catches predictable errors in ≤200 ms before any DB row is created; a progress projector builds view DTOs from DB state so templates stay logic-free; a watchdog enforces per-state timeouts as a safety net — not a primary detection mechanism.

**Tech Stack:** FastAPI (async), SQLAlchemy 2 (async ORM), Alembic, Celery + Redis, Jinja2 + HTMX, pytest + pytest-asyncio.

**Spec:** `docs/superpowers/specs/2026-04-15-optimization-guardrails-design.md`

---

## Rollout phasing

The plan is organized into **4 phases**. Each phase ends with a commit and is merged as an independent PR on `feat/optimization-guardrails`:

| Phase | Scope | Tasks |
|---|---|---|
| 1 | Infra + preflight (no UI change) | 1-9 |
| 2 | SM activated in task path + cache metrics | 10-16 |
| 3 | New UI: progress, banner, tier cap, deletion, mesh defaults | 17-27 |
| 4 | Cleanup legacy code | 28-30 |

---

## Phase 1 — Infra + preflight

### Task 1: Create OptimizationState and OptimizationErrorCode enums

**Files:**
- Create: `app/models/enums.py`
- Test: `tests/test_optimization_enums.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_optimization_enums.py
from app.models.enums import OptimizationState, OptimizationErrorCode


def test_optimization_state_members():
    expected = {
        "created", "validating", "meshing", "executing",
        "selecting", "promoting", "completed", "failed",
        "partial", "cancelled",
    }
    assert {s.value for s in OptimizationState} == expected


def test_optimization_state_is_terminal():
    assert OptimizationState.completed.is_terminal()
    assert OptimizationState.failed.is_terminal()
    assert OptimizationState.partial.is_terminal()
    assert OptimizationState.cancelled.is_terminal()
    assert not OptimizationState.validating.is_terminal()
    assert not OptimizationState.executing.is_terminal()


def test_optimization_error_code_values():
    expected = {
        "TIER_CAP_EXCEEDED", "CASES_CAP_EXCEEDED", "USER_LOCK_ACTIVE",
        "SCENARIO_NOT_READY", "MISSING_CSV_PROFILE", "INVALID_STEP_CONFIG",
        "MESH_GENERATION_FAILED", "EXECUTION_ALL_FAILED", "PROMOTION_FAILED",
        "STATE_TIMEOUT", "INTERNAL_ERROR", "ACTIVE_OPTIMIZATION_BLOCKS_DELETE",
        "SCENARIO_DELETED",
    }
    assert {c.value for c in OptimizationErrorCode} == expected
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_optimization_enums.py -v`
Expected: FAIL (`ModuleNotFoundError: app.models.enums`).

- [ ] **Step 3: Create the enums**

```python
# app/models/enums.py
"""Shared optimization enums.

# Cyclomatic complexity: per-method documented inline
# Algorithmic complexity: O(1) per method
"""
from __future__ import annotations

from enum import Enum


class OptimizationState(str, Enum):
    """Explicit FSM states for OptimizationRun and SessionOptimizationRun."""

    created = "created"
    validating = "validating"
    meshing = "meshing"
    executing = "executing"
    selecting = "selecting"
    promoting = "promoting"
    completed = "completed"
    failed = "failed"
    partial = "partial"
    cancelled = "cancelled"
    # Session-only states (Module 2):
    dispatching = "dispatching"
    orchestrating = "orchestrating"
    finalizing = "finalizing"

    def is_terminal(self) -> bool:
        """True if no further transitions are permitted.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        return self in _TERMINAL


_TERMINAL = frozenset({
    OptimizationState.completed,
    OptimizationState.failed,
    OptimizationState.partial,
    OptimizationState.cancelled,
})


class OptimizationErrorCode(str, Enum):
    """Stable enum of error codes surfaced to UI and consumed by tests."""

    TIER_CAP_EXCEEDED = "TIER_CAP_EXCEEDED"
    CASES_CAP_EXCEEDED = "CASES_CAP_EXCEEDED"
    USER_LOCK_ACTIVE = "USER_LOCK_ACTIVE"
    SCENARIO_NOT_READY = "SCENARIO_NOT_READY"
    MISSING_CSV_PROFILE = "MISSING_CSV_PROFILE"
    INVALID_STEP_CONFIG = "INVALID_STEP_CONFIG"
    MESH_GENERATION_FAILED = "MESH_GENERATION_FAILED"
    EXECUTION_ALL_FAILED = "EXECUTION_ALL_FAILED"
    PROMOTION_FAILED = "PROMOTION_FAILED"
    STATE_TIMEOUT = "STATE_TIMEOUT"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    ACTIVE_OPTIMIZATION_BLOCKS_DELETE = "ACTIVE_OPTIMIZATION_BLOCKS_DELETE"
    SCENARIO_DELETED = "SCENARIO_DELETED"
```

- [ ] **Step 4: Run test — expect pass**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_optimization_enums.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add app/models/enums.py tests/test_optimization_enums.py
git commit -m "feat(optimization): add OptimizationState and OptimizationErrorCode enums"
```

---

### Task 2: Alembic migration — additive columns + legacy status mapping + tier seed

**Files:**
- Create: `alembic/versions/d4e5f6a7b8c9_optimization_guardrails_schema.py`

Column adds are pure `ADD COLUMN NULL` — zero downtime.

- [ ] **Step 1: Generate blank migration**

Run: `docker exec a_lcoh-lcoh-web-1 alembic revision -m "optimization guardrails schema"`
Expected: file created under `alembic/versions/` — rename prefix if needed to `d4e5f6a7b8c9_`.

- [ ] **Step 2: Author the migration**

```python
"""optimization guardrails schema

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-04-15
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. optimization_runs: new columns
    op.add_column("optimization_runs", sa.Column(
        "state_entered_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("optimization_runs", sa.Column(
        "error_code", sa.String(48), nullable=True))
    op.add_column("optimization_runs", sa.Column(
        "error_details", postgresql.JSONB(), nullable=True))
    op.add_column("optimization_runs", sa.Column(
        "cache_stats", postgresql.JSONB(), nullable=True))

    # 2. session_optimization_runs: new columns
    op.add_column("session_optimization_runs", sa.Column(
        "state_entered_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("session_optimization_runs", sa.Column(
        "error_code", sa.String(48), nullable=True))
    op.add_column("session_optimization_runs", sa.Column(
        "error_details", postgresql.JSONB(), nullable=True))

    # 3. soft-delete columns
    op.add_column("sessions", sa.Column(
        "deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("scenarios", sa.Column(
        "deleted_at", sa.DateTime(timezone=True), nullable=True))

    # 4. Backfill state_entered_at from updated_at for existing rows
    op.execute("UPDATE optimization_runs SET state_entered_at = updated_at "
               "WHERE state_entered_at IS NULL")
    op.execute("UPDATE session_optimization_runs SET state_entered_at = updated_at "
               "WHERE state_entered_at IS NULL")

    # 5. Map legacy status values to new FSM states
    op.execute("UPDATE optimization_runs SET status = 'created' WHERE status = 'pending'")
    op.execute("UPDATE optimization_runs SET status = 'executing' WHERE status = 'running'")
    op.execute("UPDATE optimization_runs SET status = 'selecting' WHERE status = 'finalizing'")
    op.execute("UPDATE session_optimization_runs SET status = 'created' WHERE status = 'pending'")
    op.execute("UPDATE session_optimization_runs SET status = 'orchestrating' WHERE status = 'running'")
    op.execute("UPDATE session_optimization_runs SET status = 'finalizing' WHERE status = 'finalizing'")

    # 6. Seed tier.max_scenarios only where currently NULL
    op.execute("UPDATE tiers SET max_scenarios = 1 WHERE slug = 'free' AND max_scenarios IS NULL")
    op.execute("UPDATE tiers SET max_scenarios = 3 WHERE slug = 'pro' AND max_scenarios IS NULL")
    op.execute("UPDATE tiers SET max_scenarios = 8 WHERE slug = 'plus' AND max_scenarios IS NULL")
    # 'ultra' stays NULL (unlimited)


def downgrade() -> None:
    op.drop_column("scenarios", "deleted_at")
    op.drop_column("sessions", "deleted_at")
    op.drop_column("session_optimization_runs", "error_details")
    op.drop_column("session_optimization_runs", "error_code")
    op.drop_column("session_optimization_runs", "state_entered_at")
    op.drop_column("optimization_runs", "cache_stats")
    op.drop_column("optimization_runs", "error_details")
    op.drop_column("optimization_runs", "error_code")
    op.drop_column("optimization_runs", "state_entered_at")
    # Legacy status map and tier seed are left as-is on downgrade
    # (non-destructive: seed only touched NULLs).
```

Note: verify the `down_revision` against the latest head:
`docker exec a_lcoh-lcoh-web-1 alembic heads` — if it differs, update `down_revision`.

- [ ] **Step 3: Dry-run upgrade then rollback on a test DB**

Run:
```bash
docker exec a_lcoh-lcoh-web-1 alembic upgrade head
docker exec a_lcoh-lcoh-web-1 alembic downgrade -1
docker exec a_lcoh-lcoh-web-1 alembic upgrade head
```
Expected: both `upgrade` and `downgrade` succeed without error. **Do not run `downgrade` in production** per CLAUDE.md rules — this is local verification only.

- [ ] **Step 4: Verify columns exist**

Run:
```bash
docker exec a_lcoh-lcoh-web-1 python -c "
import asyncio
from app.db import async_session_factory
from sqlalchemy import text

async def main():
    async with async_session_factory() as db:
        r = await db.execute(text('''
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'optimization_runs' AND column_name IN
                ('state_entered_at', 'error_code', 'error_details', 'cache_stats')
            ORDER BY column_name
        '''))
        print([row[0] for row in r.fetchall()])

asyncio.run(main())
"
```
Expected: `['cache_stats', 'error_code', 'error_details', 'state_entered_at']`

- [ ] **Step 5: Commit**

```bash
git add alembic/versions/d4e5f6a7b8c9_optimization_guardrails_schema.py
git commit -m "feat(optimization): alembic migration for state machine + soft-delete + tier seed"
```

---

### Task 3: Alembic migration — indices

**Files:**
- Create: `alembic/versions/e5f6a7b8c9d0_optimization_guardrails_indices.py`

- [ ] **Step 1: Generate migration**

Run: `docker exec a_lcoh-lcoh-web-1 alembic revision -m "optimization guardrails indices"`

- [ ] **Step 2: Author the migration**

```python
"""optimization guardrails indices

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""
from __future__ import annotations

from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None

ACTIVE_STATES = "('validating','meshing','executing','selecting','promoting','dispatching','orchestrating','finalizing')"


def upgrade() -> None:
    # Partial index on active FSM states (used by banner + user-lock query)
    op.execute(f"""
        CREATE INDEX IF NOT EXISTS ix_opt_runs_active
        ON optimization_runs (scenario_id)
        WHERE status IN {ACTIVE_STATES}
    """)
    op.execute(f"""
        CREATE INDEX IF NOT EXISTS ix_session_opt_runs_active
        ON session_optimization_runs (session_id)
        WHERE status IN {ACTIVE_STATES}
    """)
    # Watchdog per-state timeout scan
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_opt_runs_state_entered
        ON optimization_runs (status, state_entered_at)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_session_opt_runs_state_entered
        ON session_optimization_runs (status, state_entered_at)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_session_opt_runs_state_entered")
    op.execute("DROP INDEX IF EXISTS ix_opt_runs_state_entered")
    op.execute("DROP INDEX IF EXISTS ix_session_opt_runs_active")
    op.execute("DROP INDEX IF EXISTS ix_opt_runs_active")
```

- [ ] **Step 3: Apply migration**

Run: `docker exec a_lcoh-lcoh-web-1 alembic upgrade head`
Expected: OK.

- [ ] **Step 4: Verify indices**

Run:
```bash
docker exec a_lcoh-lcoh-web-1 python -c "
import asyncio
from app.db import async_session_factory
from sqlalchemy import text

async def main():
    async with async_session_factory() as db:
        r = await db.execute(text(\"\"\"
            SELECT indexname FROM pg_indexes
            WHERE tablename IN ('optimization_runs','session_optimization_runs')
              AND indexname LIKE 'ix_%'
            ORDER BY indexname
        \"\"\"))
        for row in r.fetchall(): print(row[0])

asyncio.run(main())
"
```
Expected: list includes the 4 new indices.

- [ ] **Step 5: Commit**

```bash
git add alembic/versions/e5f6a7b8c9d0_optimization_guardrails_indices.py
git commit -m "feat(optimization): add active-state and state-entered-at indices"
```

---

### Task 4: StateMachine service

**Files:**
- Create: `app/services/optimization_state_machine.py`
- Test: `tests/test_optimization_state_machine.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_optimization_state_machine.py
from __future__ import annotations

import uuid
import pytest
from datetime import datetime, timezone

from app.db import async_session_factory
from app.models.enums import OptimizationState, OptimizationErrorCode
from app.models.optimization_run import OptimizationRun
from app.services.optimization_state_machine import (
    StateMachine, InvalidTransition,
)


async def _make_run() -> uuid.UUID:
    async with async_session_factory() as db:
        run = OptimizationRun(
            scenario_id=uuid.uuid4(),
            objective="min_lcoh",
            config={},
            total_cases=0,
            status=OptimizationState.created.value,
            state_entered_at=datetime.now(timezone.utc),
        )
        db.add(run)
        await db.commit()
        return run.id


async def test_valid_transition_updates_status_and_timestamp():
    run_id = await _make_run()
    sm = StateMachine()
    await sm.transition(run_id, OptimizationState.created, OptimizationState.validating)
    async with async_session_factory() as db:
        run = await db.get(OptimizationRun, run_id)
        assert run.status == OptimizationState.validating.value
        assert run.state_entered_at is not None


async def test_invalid_transition_raises():
    run_id = await _make_run()
    sm = StateMachine()
    with pytest.raises(InvalidTransition):
        await sm.transition(run_id, OptimizationState.created, OptimizationState.completed)


async def test_fail_records_error_code_and_details():
    run_id = await _make_run()
    sm = StateMachine()
    await sm.fail(run_id, from_state=OptimizationState.created,
                  error_code=OptimizationErrorCode.MISSING_CSV_PROFILE,
                  details={"scenario_id": str(uuid.uuid4())})
    async with async_session_factory() as db:
        run = await db.get(OptimizationRun, run_id)
        assert run.status == OptimizationState.failed.value
        assert run.error_code == "MISSING_CSV_PROFILE"
        assert "scenario_id" in run.error_details


async def test_cancel_from_any_active_state():
    run_id = await _make_run()
    sm = StateMachine()
    await sm.transition(run_id, OptimizationState.created, OptimizationState.executing)
    await sm.cancel(run_id, from_state=OptimizationState.executing)
    async with async_session_factory() as db:
        run = await db.get(OptimizationRun, run_id)
        assert run.status == OptimizationState.cancelled.value
```

- [ ] **Step 2: Run tests — expect fail**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_optimization_state_machine.py -v`
Expected: ImportError / tests fail.

- [ ] **Step 3: Implement the state machine**

```python
# app/services/optimization_state_machine.py
"""Explicit finite-state machine for OptimizationRun and SessionOptimizationRun.

Every status mutation MUST flow through this module. Direct writes to
.status elsewhere are a bug.

# Cyclomatic complexity: per-method documented
# Algorithmic complexity: O(1) per call (one UPDATE)
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import async_session_factory
from app.models.enums import OptimizationErrorCode, OptimizationState
from app.models.optimization_run import OptimizationRun
from app.models.session_optimization import SessionOptimizationRun


class InvalidTransition(Exception):
    """Raised when a transition violates the state machine contract."""


# Allowed transitions for OptimizationRun (scenario-level, Module 1).
_RUN_EDGES: dict[OptimizationState, frozenset[OptimizationState]] = {
    OptimizationState.created:     frozenset({OptimizationState.validating, OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.validating:  frozenset({OptimizationState.meshing,    OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.meshing:     frozenset({OptimizationState.executing,  OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.executing:   frozenset({OptimizationState.selecting,  OptimizationState.partial, OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.selecting:   frozenset({OptimizationState.promoting,  OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.promoting:   frozenset({OptimizationState.completed,  OptimizationState.failed, OptimizationState.cancelled}),
}

# Session-level (Module 2) edges.
_SESSION_EDGES: dict[OptimizationState, frozenset[OptimizationState]] = {
    OptimizationState.created:       frozenset({OptimizationState.validating, OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.validating:    frozenset({OptimizationState.dispatching, OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.dispatching:   frozenset({OptimizationState.orchestrating, OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.orchestrating: frozenset({OptimizationState.finalizing, OptimizationState.partial, OptimizationState.failed, OptimizationState.cancelled}),
    OptimizationState.finalizing:    frozenset({OptimizationState.completed, OptimizationState.failed, OptimizationState.cancelled}),
}


class StateMachine:
    """Transition driver for optimization runs.

    # Cyclomatic complexity per method: documented inline.
    """

    async def transition(
        self,
        run_id: uuid.UUID,
        from_state: OptimizationState,
        to_state: OptimizationState,
        extra: dict[str, Any] | None = None,
        is_session_run: bool = False,
    ) -> None:
        """Atomically transition a run from from_state to to_state.

        # Cyclomatic complexity: 4
        # Algorithmic complexity: O(1)
        """
        edges = _SESSION_EDGES if is_session_run else _RUN_EDGES
        allowed = edges.get(from_state, frozenset())
        if to_state not in allowed:
            raise InvalidTransition(
                f"{from_state.value} -> {to_state.value} not allowed"
            )
        model = SessionOptimizationRun if is_session_run else OptimizationRun
        now = datetime.now(timezone.utc)
        values: dict[str, Any] = {
            "status": to_state.value,
            "state_entered_at": now,
        }
        if extra:
            values.update(extra)
        async with async_session_factory() as db:
            result = await db.execute(
                update(model)
                .where(model.id == run_id, model.status == from_state.value)
                .values(**values)
            )
            if result.rowcount == 0:
                raise InvalidTransition(
                    f"Run {run_id} not in state {from_state.value}"
                )
            await db.commit()

    async def fail(
        self,
        run_id: uuid.UUID,
        from_state: OptimizationState,
        error_code: OptimizationErrorCode,
        details: dict[str, Any] | None = None,
        is_session_run: bool = False,
    ) -> None:
        """Transition to failed and persist error context.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        await self.transition(
            run_id, from_state, OptimizationState.failed,
            extra={
                "error_code": error_code.value,
                "error_details": details or {},
                "completed_at": datetime.now(timezone.utc),
            },
            is_session_run=is_session_run,
        )

    async def cancel(
        self,
        run_id: uuid.UUID,
        from_state: OptimizationState,
        is_session_run: bool = False,
    ) -> None:
        """Transition to cancelled.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        await self.transition(
            run_id, from_state, OptimizationState.cancelled,
            extra={"completed_at": datetime.now(timezone.utc)},
            is_session_run=is_session_run,
        )
```

- [ ] **Step 4: Run tests — expect pass**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_optimization_state_machine.py -v`
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add app/services/optimization_state_machine.py tests/test_optimization_state_machine.py
git commit -m "feat(optimization): state machine service with atomic transitions"
```

---

### Task 5: Error messages registry

**Files:**
- Create: `app/services/optimization_error_messages.py`
- Test: `tests/test_optimization_error_messages.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_optimization_error_messages.py
from app.models.enums import OptimizationErrorCode
from app.services.optimization_error_messages import get_error_message


def test_every_error_code_has_a_message():
    for code in OptimizationErrorCode:
        msg = get_error_message(code, {})
        assert msg.title
        assert msg.description
        assert msg.severity in ("error", "warning")


def test_tier_cap_message_interpolates_details():
    msg = get_error_message(
        OptimizationErrorCode.TIER_CAP_EXCEEDED,
        {"tier_slug": "pro", "max_allowed": 3, "requested": 5},
    )
    assert "3" in msg.description
    assert "pro" in msg.description.lower()
```

- [ ] **Step 2: Run — expect fail**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_optimization_error_messages.py -v`

- [ ] **Step 3: Implement the registry**

```python
# app/services/optimization_error_messages.py
"""Human-readable messages for OptimizationErrorCode values.

All user-facing strings are in English (app convention).

# Cyclomatic complexity: 2 per function
# Algorithmic complexity: O(1) lookup
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.models.enums import OptimizationErrorCode


@dataclass(frozen=True)
class ErrorMessage:
    title: str
    description: str
    severity: str  # "error" | "warning"
    action_hint: str = ""


_TEMPLATES: dict[OptimizationErrorCode, ErrorMessage] = {
    OptimizationErrorCode.TIER_CAP_EXCEEDED: ErrorMessage(
        title="Scenario limit exceeded",
        description="Your {tier_slug} plan allows up to {max_allowed} scenarios per optimization; you selected {requested}.",
        severity="error",
        action_hint="Upgrade your plan or reduce the number of selected scenarios.",
    ),
    OptimizationErrorCode.CASES_CAP_EXCEEDED: ErrorMessage(
        title="Mesh too large",
        description="This configuration would generate {estimated_cases} cases (cap: {hard_cap}).",
        severity="error",
        action_hint="Reduce mesh_points, pressure range, or membrane candidates.",
    ),
    OptimizationErrorCode.USER_LOCK_ACTIVE: ErrorMessage(
        title="Another optimization is running",
        description="You already have an active optimization. Only one is allowed at a time.",
        severity="warning",
        action_hint="Wait for it to finish or cancel it first.",
    ),
    OptimizationErrorCode.SCENARIO_NOT_READY: ErrorMessage(
        title="Scenario not ready",
        description="Scenario {scenario_name} has incomplete steps.",
        severity="error",
        action_hint="Complete all 7 wizard steps before optimizing.",
    ),
    OptimizationErrorCode.MISSING_CSV_PROFILE: ErrorMessage(
        title="Missing profile CSV",
        description="Scenario {scenario_name} has profile_kind=customized but no CSV file uploaded.",
        severity="error",
        action_hint="Upload a CSV profile or switch to a preset.",
    ),
    OptimizationErrorCode.INVALID_STEP_CONFIG: ErrorMessage(
        title="Invalid configuration",
        description="Optimization config failed validation: {reason}",
        severity="error",
    ),
    OptimizationErrorCode.MESH_GENERATION_FAILED: ErrorMessage(
        title="Mesh generation failed",
        description="Could not build the case mesh: {reason}",
        severity="error",
    ),
    OptimizationErrorCode.EXECUTION_ALL_FAILED: ErrorMessage(
        title="All cases failed",
        description="Every case in the mesh errored out. No best case to select.",
        severity="error",
    ),
    OptimizationErrorCode.PROMOTION_FAILED: ErrorMessage(
        title="Promotion failed",
        description="Could not clone the winning case into a child scenario: {reason}",
        severity="error",
    ),
    OptimizationErrorCode.STATE_TIMEOUT: ErrorMessage(
        title="Timed out",
        description="Stage {state} exceeded its timeout ({timeout_seconds}s).",
        severity="error",
    ),
    OptimizationErrorCode.INTERNAL_ERROR: ErrorMessage(
        title="Internal error",
        description="An unexpected error occurred. Please retry or contact support.",
        severity="error",
    ),
    OptimizationErrorCode.ACTIVE_OPTIMIZATION_BLOCKS_DELETE: ErrorMessage(
        title="Cannot delete while optimizing",
        description="An optimization is currently running on this resource.",
        severity="warning",
        action_hint="Cancel the optimization before deleting.",
    ),
    OptimizationErrorCode.SCENARIO_DELETED: ErrorMessage(
        title="Scenario deleted",
        description="This scenario was deleted while the optimization was running.",
        severity="warning",
    ),
}


def get_error_message(
    code: OptimizationErrorCode,
    details: dict[str, Any],
) -> ErrorMessage:
    """Return an ErrorMessage with interpolated details.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    template = _TEMPLATES[code]
    try:
        desc = template.description.format(**details)
    except (KeyError, IndexError):
        desc = template.description
    return ErrorMessage(
        title=template.title,
        description=desc,
        severity=template.severity,
        action_hint=template.action_hint,
    )
```

- [ ] **Step 4: Run — expect pass**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_optimization_error_messages.py -v`
Expected: 2 passed.

- [ ] **Step 5: Commit**

```bash
git add app/services/optimization_error_messages.py tests/test_optimization_error_messages.py
git commit -m "feat(optimization): error message registry with interpolation"
```

---

### Task 6: Preflight validator service

**Files:**
- Create: `app/services/optimization_preflight.py`
- Test: `tests/test_optimization_preflight.py`

- [ ] **Step 1: Write failing tests (one per check)**

```python
# tests/test_optimization_preflight.py
from __future__ import annotations

import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock

from app.models.enums import OptimizationErrorCode
from app.services.optimization_preflight import (
    run_preflight, PreflightReport,
)


async def test_preflight_user_lock_active(monkeypatch):
    monkeypatch.setattr(
        "app.services.optimization_preflight.user_active_optimization",
        AsyncMock(return_value={"run_id": uuid.uuid4()}),
    )
    user = MagicMock(id=uuid.uuid4(), active_tier=MagicMock(max_scenarios=5, slug="pro"))
    report = await run_preflight(
        session_id=uuid.uuid4(), user=user,
        scenario_ids=[uuid.uuid4()], config=MagicMock(),
        db=AsyncMock(),
    )
    assert not report.is_valid
    assert report.error_code == OptimizationErrorCode.USER_LOCK_ACTIVE


async def test_preflight_tier_cap_exceeded(monkeypatch):
    monkeypatch.setattr(
        "app.services.optimization_preflight.user_active_optimization",
        AsyncMock(return_value=None),
    )
    user = MagicMock(id=uuid.uuid4(), active_tier=MagicMock(max_scenarios=3, slug="pro"))
    report = await run_preflight(
        session_id=uuid.uuid4(), user=user,
        scenario_ids=[uuid.uuid4() for _ in range(5)],
        config=MagicMock(), db=AsyncMock(),
    )
    assert not report.is_valid
    assert report.error_code == OptimizationErrorCode.TIER_CAP_EXCEEDED
    assert report.error_details["max_allowed"] == 3
    assert report.error_details["requested"] == 5


async def test_preflight_unlimited_tier_passes_scenario_count(monkeypatch):
    """max_scenarios=None means unlimited — do not short-circuit."""
    monkeypatch.setattr(
        "app.services.optimization_preflight.user_active_optimization",
        AsyncMock(return_value=None),
    )
    # Stub _check_scenarios to return SCENARIO_NOT_READY so we know we moved past tier check
    monkeypatch.setattr(
        "app.services.optimization_preflight._check_scenarios",
        AsyncMock(return_value=(OptimizationErrorCode.SCENARIO_NOT_READY, {})),
    )
    user = MagicMock(id=uuid.uuid4(), active_tier=MagicMock(max_scenarios=None, slug="ultra"))
    report = await run_preflight(
        session_id=uuid.uuid4(), user=user,
        scenario_ids=[uuid.uuid4() for _ in range(20)],
        config=MagicMock(), db=AsyncMock(),
    )
    assert report.error_code == OptimizationErrorCode.SCENARIO_NOT_READY
```

- [ ] **Step 2: Run — expect fail**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_optimization_preflight.py -v`

- [ ] **Step 3: Implement the validator**

```python
# app/services/optimization_preflight.py
"""Synchronous preflight validation for optimization start.

Catches predictable errors in <200ms so we never create OptimizationRun
rows just to have them fail silently 10 minutes later.

# Cyclomatic complexity: per-function documented
# Algorithmic complexity: O(S) where S=len(scenario_ids)
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.enums import OptimizationErrorCode
from app.models.artifact import Artifact
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.user import User
from app.services.concurrency_service import user_active_optimization
from app.services.mesh_generator import OptimizationConfig


@dataclass(frozen=True)
class PreflightReport:
    is_valid: bool
    error_code: OptimizationErrorCode | None
    error_details: dict[str, Any]
    estimated_cases: int
    estimated_seconds: int


async def run_preflight(
    session_id: uuid.UUID,
    user: User,
    scenario_ids: list[uuid.UUID],
    config: OptimizationConfig,
    db: AsyncSession,
) -> PreflightReport:
    """Validate everything before creating any DB rows.

    Fails fast on the first error.

    # Cyclomatic complexity: 8
    # Algorithmic complexity: O(S) where S = len(scenario_ids)
    """
    # 1. User lock
    active = await user_active_optimization(db, user.id)
    if active is not None:
        return _fail(OptimizationErrorCode.USER_LOCK_ACTIVE, {"active_run_id": str(active["run_id"])})

    # 2. Tier cap
    max_s = getattr(user.active_tier, "max_scenarios", None)
    if max_s is not None and len(scenario_ids) > max_s:
        return _fail(OptimizationErrorCode.TIER_CAP_EXCEEDED, {
            "tier_slug": user.active_tier.slug,
            "max_allowed": max_s,
            "requested": len(scenario_ids),
            "upgrade_url": "/account",
        })

    # 3-5. Scenario-level checks
    code, details = await _check_scenarios(db, user.id, session_id, scenario_ids)
    if code is not None:
        return _fail(code, details)

    # 6. Config validation
    try:
        config.validate()  # noqa: raise if invalid
    except Exception as exc:
        return _fail(OptimizationErrorCode.INVALID_STEP_CONFIG, {"reason": str(exc)})

    # 7. Cases cap
    per_scenario = _estimate_per_scenario(config)
    total_cases = per_scenario * len(scenario_ids)
    settings = get_settings()
    if total_cases > settings.max_cases_per_session:
        return _fail(OptimizationErrorCode.CASES_CAP_EXCEEDED, {
            "estimated_cases": total_cases, "hard_cap": settings.max_cases_per_session,
        })

    return PreflightReport(
        is_valid=True, error_code=None, error_details={},
        estimated_cases=total_cases,
        estimated_seconds=total_cases * int(settings.avg_case_seconds or 5),
    )


async def _check_scenarios(
    db: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    scenario_ids: list[uuid.UUID],
) -> tuple[OptimizationErrorCode | None, dict[str, Any]]:
    """Check ownership, step completion, and CSV presence.

    # Cyclomatic complexity: 6
    # Algorithmic complexity: O(S*7) one query per scenario for steps
    """
    stmt = (
        select(Scenario)
        .where(Scenario.id.in_(scenario_ids),
               Scenario.user_id == user_id,
               Scenario.session_id == session_id,
               Scenario.deleted_at.is_(None))
        .options(selectinload(Scenario.steps))
    )
    res = await db.execute(stmt)
    scenarios = {s.id: s for s in res.scalars().all()}
    for sid in scenario_ids:
        sc = scenarios.get(sid)
        if sc is None:
            return OptimizationErrorCode.SCENARIO_NOT_READY, {
                "scenario_id": str(sid), "reason": "not found or not owned",
            }
        if len(sc.steps) < 7 or not all(s.status == "completed" for s in sc.steps):
            return OptimizationErrorCode.SCENARIO_NOT_READY, {
                "scenario_id": str(sid), "scenario_name": sc.name,
            }
        step1 = next((s for s in sc.steps if s.step_number == 1), None)
        if step1 and (step1.input_snapshot or {}).get("profile_kind") == "customized":
            csv = await _get_csv_artifact(db, sid)
            if csv is None:
                return OptimizationErrorCode.MISSING_CSV_PROFILE, {
                    "scenario_id": str(sid), "scenario_name": sc.name,
                }
    return None, {}


async def _get_csv_artifact(
    db: AsyncSession, scenario_id: uuid.UUID,
) -> Artifact | None:
    """# Cyclomatic complexity: 1 / O(1)"""
    stmt = select(Artifact).where(
        Artifact.scenario_id == scenario_id,
        Artifact.kind == "profile_csv",
    ).limit(1)
    res = await db.execute(stmt)
    return res.scalar_one_or_none()


def _estimate_per_scenario(config: OptimizationConfig) -> int:
    """# Cyclomatic complexity: 1 / O(1)"""
    return (
        len(config.membrane_candidates)
        * len(config.pressure_range_bar)
        * config.mesh_points
    )


def _fail(
    code: OptimizationErrorCode, details: dict[str, Any],
) -> PreflightReport:
    """# Cyclomatic complexity: 1 / O(1)"""
    return PreflightReport(
        is_valid=False, error_code=code, error_details=details,
        estimated_cases=0, estimated_seconds=0,
    )
```

- [ ] **Step 4: Run — expect pass**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_optimization_preflight.py -v`

- [ ] **Step 5: Commit**

```bash
git add app/services/optimization_preflight.py tests/test_optimization_preflight.py
git commit -m "feat(optimization): preflight validator with tier and CSV checks"
```

---

### Task 7: Wire preflight into POST /sessions/{id}/optimize

**Files:**
- Modify: `app/routers/optimization.py` (the `start_session_optimization` endpoint)
- Create: `app/templates/components/optimization_error.html`

- [ ] **Step 1: Write failing integration test**

```python
# tests/test_preflight_wiring_session.py
from __future__ import annotations
# (existing test harness imports in this repo — follow pattern from test_optimization_caps.py)

async def test_session_optimize_returns_error_fragment_when_csv_missing(client, logged_in_user, csv_missing_scenario):
    resp = await client.post(
        f"/sessions/{csv_missing_scenario.session_id}/optimize",
        json={"scenario_ids": [str(csv_missing_scenario.id)], "objective": "min_lcoh"},
        headers={"HX-Request": "true"},
    )
    assert resp.status_code == 200
    assert "MISSING_CSV_PROFILE" in resp.text
    assert "no CSV file uploaded" in resp.text
```

- [ ] **Step 2: Run — expect fail**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_preflight_wiring_session.py -v`

- [ ] **Step 3: Update `start_session_optimization` to call preflight**

Locate `start_session_optimization` in `app/routers/optimization.py` (around line 287). Replace the body before DB writes with:

```python
from app.services.optimization_preflight import run_preflight
from app.services.optimization_error_messages import get_error_message

report = await run_preflight(
    session_id=session_id, user=user,
    scenario_ids=body.scenario_ids, config=config, db=db,
)
if not report.is_valid:
    msg = get_error_message(report.error_code, report.error_details)
    if "hx-request" in {k.lower() for k in request.headers.keys()}:
        return templates.TemplateResponse(
            "components/optimization_error.html",
            {"request": request, "msg": msg, "code": report.error_code.value},
            status_code=200,
        )
    return RedirectResponse(
        url=f"/sessions/{session_id}?opt_error={report.error_code.value}",
        status_code=303,
    )
```

- [ ] **Step 4: Create the error fragment template**

```html
<!-- app/templates/components/optimization_error.html -->
<div class="alert alert-{{ 'danger' if msg.severity == 'error' else 'warning' }}"
     role="alert"
     data-error-code="{{ code }}">
  <strong>{{ msg.title }}</strong>
  <p class="mb-1">{{ msg.description }}</p>
  {% if msg.action_hint %}
  <small class="text-muted">{{ msg.action_hint }}</small>
  {% endif %}
</div>
```

- [ ] **Step 5: Run — expect pass**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_preflight_wiring_session.py -v`

- [ ] **Step 6: Commit**

```bash
git add app/routers/optimization.py app/templates/components/optimization_error.html tests/test_preflight_wiring_session.py
git commit -m "feat(optimization): preflight in session optimize endpoint"
```

---

### Task 8: Wire preflight into POST /scenarios/{id}/optimize

**Files:**
- Modify: `app/routers/optimization.py` (the `start_scenario_optimization` endpoint, lines 54-119)

- [ ] **Step 1: Write failing test**

```python
# tests/test_preflight_wiring_scenario.py
async def test_scenario_optimize_returns_error_when_lock_active(client, logged_in_user_with_active_opt, scenario):
    resp = await client.post(
        f"/scenarios/{scenario.id}/optimize",
        json={"objective": "min_lcoh", "membrane_candidates": ["PEM-1"],
              "pressure_range_bar": [20,30], "mesh_points": 3},
        headers={"HX-Request": "true"},
    )
    assert resp.status_code == 200
    assert "USER_LOCK_ACTIVE" in resp.text
```

- [ ] **Step 2: Run — expect fail**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_preflight_wiring_scenario.py -v`

- [ ] **Step 3: Update endpoint**

Replace `_check_cases_cap` and `_check_user_lock` calls with `run_preflight` (single scenario, list of length 1). Same HTMX/Redirect branching as Task 7.

- [ ] **Step 4: Run — expect pass**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_preflight_wiring_scenario.py -v`

- [ ] **Step 5: Commit**

```bash
git add app/routers/optimization.py tests/test_preflight_wiring_scenario.py
git commit -m "feat(optimization): preflight in scenario optimize endpoint"
```

---

### Task 9: Preflight in /optimize/estimate endpoints (dry-run)

**Files:**
- Modify: `app/routers/estimate.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_estimate_preflight.py
async def test_estimate_flags_tier_cap(client, logged_in_pro_user, session_with_5_scenarios):
    resp = await client.post(
        f"/sessions/{session_with_5_scenarios.id}/optimize/estimate",
        data={"scenario_ids": [str(s.id) for s in session_with_5_scenarios.scenarios],
              "objective": "min_lcoh"},
    )
    assert resp.status_code == 200
    assert "TIER_CAP_EXCEEDED" in resp.text or "Scenario limit exceeded" in resp.text
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Update estimate endpoints**

In each of the two `@router.post("/.../optimize/estimate")` handlers, after computing `total_cases`, call `run_preflight` and merge the error into the rendered template context. The template (`components/estimate_widget.html` or similar) already renders warning/error badges; add a branch for `preflight.error_code`.

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add app/routers/estimate.py tests/test_estimate_preflight.py
git commit -m "feat(optimization): preflight dry-run in estimate endpoints"
```

---

## Phase 2 — SM in task path + cache metrics

### Task 10: Rewrite start_scenario_optimization with state machine

**Files:**
- Modify: `app/routers/optimization.py`
- Create: `app/tasks/start_optimization.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_scenario_start_fsm.py
async def test_scenario_run_transitions_created_to_executing(db, scenario_complete):
    from app.tasks.start_optimization import start_scenario_optimization_task
    run_id = await start_scenario_optimization_task(scenario_id=scenario_complete.id, user_id=scenario_complete.user_id, config_dict={...})
    run = await db.get(OptimizationRun, run_id)
    assert run.status in ("executing", "selecting", "completed")  # advanced past 'created'
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Implement the task**

```python
# app/tasks/start_optimization.py
"""Celery task entrypoints that drive OptimizationRun through the FSM.

Combines validating + meshing in one task (both pre-execution).
Executing is a Celery chord of per-case tasks.
Combines selecting + promoting in one finalize task.

# Cyclomatic complexity: documented per function
"""
from __future__ import annotations

import uuid
from celery import shared_task

from app.models.enums import OptimizationErrorCode, OptimizationState
from app.services.optimization_state_machine import StateMachine


@shared_task(name="start_scenario_optimization_task", bind=True)
def start_scenario_optimization_task(self, run_id: str) -> None:
    """Drive an existing run from `created` to `executing`.

    # Cyclomatic complexity: 5
    # Algorithmic complexity: O(M*P*G)
    """
    import asyncio
    asyncio.run(_drive_pre_execution(uuid.UUID(run_id)))


async def _drive_pre_execution(run_id: uuid.UUID) -> None:
    """Validate → mesh → executing chord dispatch.

    # Cyclomatic complexity: 5
    """
    sm = StateMachine()
    try:
        await sm.transition(run_id, OptimizationState.created, OptimizationState.validating)
        # Re-run preflight (defense in depth)
        # ... load run, scenario, user from DB
        # On preflight fail: sm.fail(..., error_code=...) and return
        await sm.transition(run_id, OptimizationState.validating, OptimizationState.meshing)
        # Generate mesh, insert cases
        await sm.transition(run_id, OptimizationState.meshing, OptimizationState.executing)
        # Dispatch Celery chord of per-case tasks (existing run_optimization_case)
    except Exception as exc:
        # Determine best from_state by re-reading run.status in a fresh session
        from app.db import async_session_factory
        from app.models.optimization_run import OptimizationRun
        async with async_session_factory() as db:
            run = await db.get(OptimizationRun, run_id)
            from_state = OptimizationState(run.status)
        if not from_state.is_terminal():
            await sm.fail(run_id, from_state=from_state,
                          error_code=OptimizationErrorCode.INTERNAL_ERROR,
                          details={"exc_type": type(exc).__name__, "reason": str(exc)})
        raise
```

Update `app/routers/optimization.py::start_scenario_optimization`: after creating the `OptimizationRun` with status=`created` (no longer `running`), enqueue `start_scenario_optimization_task.delay(str(run.id))` instead of dispatching per-case tasks directly.

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add app/tasks/start_optimization.py app/routers/optimization.py tests/test_scenario_start_fsm.py
git commit -m "feat(optimization): drive scenario run through FSM in dedicated task"
```

---

### Task 11: Rewrite session-level task with FSM

**Files:**
- Modify: `app/routers/optimization.py::start_session_optimization`
- Modify: `app/tasks/start_optimization.py` (add session variant)

- [ ] **Step 1: Write failing test**

```python
# tests/test_session_start_fsm.py
async def test_session_run_transitions_to_orchestrating(db, session_ready_for_opt):
    from app.tasks.start_optimization import start_session_optimization_task
    session_run_id = ...
    # dispatch, wait briefly
    sr = await db.get(SessionOptimizationRun, session_run_id)
    assert sr.status in ("dispatching", "orchestrating", "finalizing", "completed")
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Add session task**

In `app/tasks/start_optimization.py` add `start_session_optimization_task` that:
1. Transitions session: `created → validating → dispatching`
2. Creates N child `OptimizationRun`s with status `created`
3. Enqueues `start_scenario_optimization_task` for each
4. Transitions session: `dispatching → orchestrating`
5. On any exception, `sm.fail(..., is_session_run=True)`

- [ ] **Step 4: Update router**

Replace the current direct orchestration in `start_session_optimization` with a single `start_session_optimization_task.delay(str(session_run.id))`.

- [ ] **Step 5: Run — expect pass**

- [ ] **Step 6: Commit**

```bash
git add app/tasks/start_optimization.py app/routers/optimization.py tests/test_session_start_fsm.py
git commit -m "feat(optimization): drive session run through FSM in dedicated task"
```

---

### Task 12: finalize_optimization emits selecting → promoting → completed

**Files:**
- Modify: `app/tasks/finalize_optimization.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_finalize_fsm.py
async def test_finalize_transitions_through_selecting_and_promoting(db, run_with_completed_cases):
    from app.tasks.finalize_optimization import finalize_optimization_run
    finalize_optimization_run.apply(args=[str(run_with_completed_cases.id)]).get()
    run = await db.get(OptimizationRun, run_with_completed_cases.id)
    assert run.status == OptimizationState.completed.value
    assert run.promoted_scenario_id is not None
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Update finalize task body**

```python
# app/tasks/finalize_optimization.py  (inside the existing task)
sm = StateMachine()
await sm.transition(run_id, OptimizationState.executing, OptimizationState.selecting)
best = await select_best_case(db, run_id, objective)
if best is None:
    await sm.fail(run_id, OptimizationState.selecting,
                  OptimizationErrorCode.EXECUTION_ALL_FAILED, {})
    return
await sm.transition(run_id, OptimizationState.selecting, OptimizationState.promoting)
try:
    child = await promote_case_to_scenario(db, best)
except Exception as exc:
    await sm.fail(run_id, OptimizationState.promoting,
                  OptimizationErrorCode.PROMOTION_FAILED, {"reason": str(exc)})
    return
await sm.transition(run_id, OptimizationState.promoting, OptimizationState.completed,
                    extra={"best_case_id": best.id, "promoted_scenario_id": child.id,
                           "completed_at": datetime.now(timezone.utc)})
```

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add app/tasks/finalize_optimization.py tests/test_finalize_fsm.py
git commit -m "feat(optimization): finalize drives selecting→promoting→completed"
```

---

### Task 13: Structured logging in StateMachine.transition

**Files:**
- Modify: `app/services/optimization_state_machine.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_state_machine_logging.py
import logging

async def test_transition_logs_structured_line(caplog):
    caplog.set_level(logging.INFO, logger="app.optimization")
    run_id = await _make_run()
    sm = StateMachine()
    await sm.transition(run_id, OptimizationState.created, OptimizationState.validating)
    records = [r for r in caplog.records if r.name == "app.optimization"]
    assert any(
        "created → validating" in r.getMessage() and str(run_id) in r.getMessage()
        for r in records
    )
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Add logger inside `StateMachine.transition`**

```python
import logging
_log = logging.getLogger("app.optimization")
# inside transition(), after commit:
_log.info(
    "[opt] run=%s state: %s → %s (extra=%s)",
    run_id, from_state.value, to_state.value, (extra or {}),
)
```

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add app/services/optimization_state_machine.py tests/test_state_machine_logging.py
git commit -m "feat(optimization): structured log on every FSM transition"
```

---

### Task 14: Engine cache metrics service

**Files:**
- Create: `app/services/engine_cache_metrics.py`
- Test: `tests/test_engine_cache_metrics.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_engine_cache_metrics.py
import uuid

def test_metrics_increment_and_read(redis_fixture):
    from app.services.engine_cache_metrics import (
        increment_hit, increment_miss, snapshot,
    )
    run_id = uuid.uuid4()
    increment_hit(run_id)
    increment_hit(run_id)
    increment_miss(run_id)
    snap = snapshot(run_id)
    assert snap["hits"] == 2
    assert snap["misses"] == 1
    assert abs(snap["hit_rate"] - 2/3) < 1e-6
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Implement metrics**

```python
# app/services/engine_cache_metrics.py
"""Per-run cache hit/miss counters backed by Redis.

# Cyclomatic complexity: 1 per function
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
import redis

from app.config import get_settings

_KEY_HIT = "opt:cache:run:{run_id}:hit"
_KEY_MISS = "opt:cache:run:{run_id}:miss"
_TTL = 60 * 60 * 24  # 24h


def _client() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url)


def increment_hit(run_id: uuid.UUID) -> None:
    c = _client()
    c.incr(_KEY_HIT.format(run_id=run_id))
    c.expire(_KEY_HIT.format(run_id=run_id), _TTL)


def increment_miss(run_id: uuid.UUID) -> None:
    c = _client()
    c.incr(_KEY_MISS.format(run_id=run_id))
    c.expire(_KEY_MISS.format(run_id=run_id), _TTL)


def snapshot(run_id: uuid.UUID) -> dict[str, float]:
    c = _client()
    h = int(c.get(_KEY_HIT.format(run_id=run_id)) or 0)
    m = int(c.get(_KEY_MISS.format(run_id=run_id)) or 0)
    total = h + m
    return {
        "hits": h, "misses": m,
        "hit_rate": (h / total) if total else 0.0,
    }
```

- [ ] **Step 4: Hook into engine_cache_service**

In `app/services/engine_cache_service.py`, at the cache-check site, call `increment_hit(run_id)` on hit, `increment_miss(run_id)` on miss. The `run_id` is already threaded through the engine executor context.

- [ ] **Step 5: Persist snapshot at executing→selecting**

In `app/tasks/finalize_optimization.py` before calling `select_best_case`, call:
```python
from app.services.engine_cache_metrics import snapshot
stats = snapshot(run_id)
# include in sm.transition extra
await sm.transition(..., extra={"cache_stats": stats})
```

- [ ] **Step 6: Run tests — expect pass**

- [ ] **Step 7: Commit**

```bash
git add app/services/engine_cache_metrics.py app/services/engine_cache_service.py app/tasks/finalize_optimization.py tests/test_engine_cache_metrics.py
git commit -m "feat(optimization): engine cache hit/miss metrics per run"
```

---

### Task 15: Cache hit-rate verification test (≥ 0.90 gate)

**Files:**
- Create: `tests/test_engine_cache_hit_rate.py`

- [ ] **Step 1: Write the gate test**

```python
# tests/test_engine_cache_hit_rate.py
import pytest

@pytest.mark.integration
async def test_run_of_140_cases_achieves_cache_hit_rate_above_090(
    db, redis_fixture, small_valid_scenario,
):
    """A single run with 140 cases should reuse stage1/stage2 results.

    If this fails, the cache isn't functioning — escalate as a blocker
    before shipping.
    """
    from app.tasks.start_optimization import start_scenario_optimization_task
    from app.services.engine_cache_metrics import snapshot

    run_id = await _start_and_await_completion(small_valid_scenario.id)
    stats = snapshot(run_id)
    assert stats["hits"] + stats["misses"] > 0, "no cache activity recorded"
    assert stats["hit_rate"] >= 0.90, f"cache hit rate too low: {stats}"
```

- [ ] **Step 2: Run**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_engine_cache_hit_rate.py -v -m integration`
Expected: PASS if cache works, FAIL if not. Treat failure as a separate debugging issue before merge.

- [ ] **Step 3: Commit**

```bash
git add tests/test_engine_cache_hit_rate.py
git commit -m "test(optimization): gate cache hit rate >= 0.90 for 140-case run"
```

---

### Task 16: Watchdog per-state timeouts

**Files:**
- Modify: `app/tasks/watchdog.py`
- Modify: `app/config.py` (add timeout env vars)

- [ ] **Step 1: Add settings**

```python
# app/config.py inside Settings class
opt_timeout_validating_s: int = int(os.getenv("LCOH_OPT_TIMEOUT_VALIDATING", "30"))
opt_timeout_meshing_s: int = int(os.getenv("LCOH_OPT_TIMEOUT_MESHING", "60"))
opt_timeout_executing_s: int = int(os.getenv("LCOH_OPT_TIMEOUT_EXECUTING", "900"))
opt_timeout_selecting_s: int = int(os.getenv("LCOH_OPT_TIMEOUT_SELECTING", "30"))
opt_timeout_promoting_s: int = int(os.getenv("LCOH_OPT_TIMEOUT_PROMOTING", "60"))
```

- [ ] **Step 2: Write failing watchdog test**

```python
# tests/test_watchdog_per_state_timeouts.py
async def test_watchdog_marks_failed_when_state_exceeds_its_timeout(db, run_stuck_in_meshing_for_2min):
    from app.tasks.watchdog import watchdog_stuck_runs
    watchdog_stuck_runs.apply().get()
    run = await db.get(OptimizationRun, run_stuck_in_meshing_for_2min.id)
    assert run.status == "failed"
    assert run.error_code == "STATE_TIMEOUT"
```

- [ ] **Step 3: Run — expect fail**

- [ ] **Step 4: Replace watchdog body**

```python
# app/tasks/watchdog.py  — new per-state check
STATE_TIMEOUTS = {
    "validating": settings.opt_timeout_validating_s,
    "meshing":    settings.opt_timeout_meshing_s,
    "executing":  settings.opt_timeout_executing_s,
    "selecting":  settings.opt_timeout_selecting_s,
    "promoting":  settings.opt_timeout_promoting_s,
}
# Query runs grouped by status; for each one:
#   if (now - state_entered_at) > STATE_TIMEOUTS[status]: sm.fail(..., STATE_TIMEOUT, {state, timeout_seconds})
```

Keep the existing orphaned-case recovery path from D1 — only replace the 10-min global check.

- [ ] **Step 5: Run — expect pass**

- [ ] **Step 6: Commit**

```bash
git add app/tasks/watchdog.py app/config.py tests/test_watchdog_per_state_timeouts.py
git commit -m "feat(optimization): watchdog uses per-state timeouts instead of 10min global"
```

---

## Phase 3 — New UI: progress, banner, tier cap, deletion, mesh defaults

### Task 17: State labels service

**Files:**
- Create: `app/services/optimization_state_labels.py`
- Test: `tests/test_optimization_state_labels.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_optimization_state_labels.py
from app.models.enums import OptimizationState
from app.services.optimization_state_labels import label_for


def test_label_for_executing_with_counts():
    lbl = label_for(OptimizationState.executing, completed=142, total=308)
    assert "142" in lbl and "308" in lbl and "46" in lbl
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Implement**

```python
# app/services/optimization_state_labels.py
"""Human labels for FSM states (English).

# Cyclomatic complexity: 3
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

from app.models.enums import OptimizationState

STATE_LABELS = {
    OptimizationState.created:    "Queued",
    OptimizationState.validating: "Validating configuration",
    OptimizationState.meshing:    "Generating case mesh",
    OptimizationState.executing:  "Running cases",
    OptimizationState.selecting:  "Selecting best case",
    OptimizationState.promoting:  "Promoting to child scenario",
    OptimizationState.completed:  "Completed",
    OptimizationState.failed:     "Failed",
    OptimizationState.partial:    "Completed with errors",
    OptimizationState.cancelled:  "Cancelled",
    OptimizationState.dispatching: "Dispatching child runs",
    OptimizationState.orchestrating: "Orchestrating child runs",
    OptimizationState.finalizing: "Finalizing session",
}


def label_for(state: OptimizationState, completed: int = 0, total: int = 0) -> str:
    base = STATE_LABELS.get(state, state.value)
    if state is OptimizationState.executing and total > 0:
        pct = int(100 * completed / total) if total else 0
        return f"{base} ({completed}/{total}, {pct}%)"
    return base
```

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add app/services/optimization_state_labels.py tests/test_optimization_state_labels.py
git commit -m "feat(optimization): state labels service"
```

---

### Task 18: Progress projector service

**Files:**
- Create: `app/services/optimization_progress_projector.py`
- Test: `tests/test_optimization_progress_projector.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_optimization_progress_projector.py
async def test_project_session_progress_for_running_session(db, session_run_with_3_children_mixed):
    from app.services.optimization_progress_projector import project_session_progress
    dto = await project_session_progress(session_run_with_3_children_mixed.id, db)
    assert len(dto.scenarios) == 3
    assert dto.aggregate_pct >= 0 and dto.aggregate_pct <= 100
    assert any(s.state.value == "completed" for s in dto.scenarios)
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Implement projector**

```python
# app/services/optimization_progress_projector.py
"""DTO projector: build ScenarioOptimizationProgress / SessionOptimizationProgress from DB.

Templates consume these DTOs — they never issue DB queries themselves.

# Cyclomatic complexity per function: documented
# Algorithmic complexity: O(S) where S = scenarios in session
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.enums import OptimizationErrorCode, OptimizationState
from app.models.optimization_run import OptimizationRun
from app.models.scenario import Scenario
from app.models.session_optimization import SessionOptimizationRun
from app.services.optimization_state_labels import label_for


@dataclass
class ScenarioOptimizationProgress:
    scenario_id: uuid.UUID
    scenario_name: str
    run_id: Optional[uuid.UUID]
    state: OptimizationState
    state_label: str
    total_cases: int
    completed_cases: int
    failed_cases: int
    pct: float
    eta_seconds: Optional[int]
    error_code: Optional[OptimizationErrorCode]
    error_message: Optional[str]
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    duration_seconds: Optional[int]


@dataclass
class SessionOptimizationProgress:
    session_run_id: uuid.UUID
    state: OptimizationState
    state_label: str
    scenarios: list[ScenarioOptimizationProgress] = field(default_factory=list)
    aggregate_pct: float = 0.0
    total_cases: int = 0
    completed_cases: int = 0
    failed_cases: int = 0
    eta_seconds: Optional[int] = None
    started_at: Optional[datetime] = None
    elapsed_seconds: int = 0
    error_code: Optional[OptimizationErrorCode] = None


async def project_session_progress(
    session_run_id: uuid.UUID, db: AsyncSession,
) -> SessionOptimizationProgress:
    """Project full session-level progress.

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(S)
    """
    stmt = (
        select(SessionOptimizationRun)
        .where(SessionOptimizationRun.id == session_run_id)
    )
    res = await db.execute(stmt)
    sr = res.scalar_one()

    stmt2 = (
        select(OptimizationRun, Scenario)
        .join(Scenario, Scenario.id == OptimizationRun.scenario_id)
        .where(OptimizationRun.session_run_id == session_run_id)
    )
    rows = (await db.execute(stmt2)).all()
    scenarios = [_project_scenario(run, sc) for run, sc in rows]

    total = sum(s.total_cases for s in scenarios)
    done = sum(s.completed_cases for s in scenarios)
    failed = sum(s.failed_cases for s in scenarios)
    agg_pct = (100 * done / total) if total else 0.0

    settings = get_settings()
    avg_s = settings.avg_case_seconds or 5
    workers = int(settings.celery_worker_concurrency or 8)
    eta = None
    if sr.status == OptimizationState.orchestrating.value and done >= 5:
        remaining = max(0, total - done - failed)
        eta = int(remaining * avg_s / max(1, workers))

    elapsed = 0
    if sr.started_at:
        elapsed = int((datetime.now(timezone.utc) - sr.started_at).total_seconds())

    state = OptimizationState(sr.status)
    return SessionOptimizationProgress(
        session_run_id=sr.id,
        state=state,
        state_label=label_for(state, done, total),
        scenarios=scenarios,
        aggregate_pct=agg_pct,
        total_cases=total, completed_cases=done, failed_cases=failed,
        eta_seconds=eta, started_at=sr.started_at, elapsed_seconds=elapsed,
        error_code=OptimizationErrorCode(sr.error_code) if sr.error_code else None,
    )


def _project_scenario(
    run: OptimizationRun, scenario: Scenario,
) -> ScenarioOptimizationProgress:
    """# Cyclomatic complexity: 3 / O(1)"""
    state = OptimizationState(run.status)
    pct = (100 * run.completed_cases / run.total_cases) if run.total_cases else 0.0
    settings = get_settings()
    eta = None
    if state is OptimizationState.executing and run.completed_cases >= 5:
        avg_s = settings.avg_case_seconds or 5
        workers = int(settings.celery_worker_concurrency or 8)
        remaining = max(0, run.total_cases - run.completed_cases - run.failed_cases)
        eta = int(remaining * avg_s / max(1, workers))
    ended = run.completed_at if state.is_terminal() else None
    dur = None
    if run.started_at and ended:
        dur = int((ended - run.started_at).total_seconds())
    err_msg = None
    if run.error_details:
        err_msg = run.error_details.get("reason") or run.error_details.get("scenario_name")
    return ScenarioOptimizationProgress(
        scenario_id=scenario.id,
        scenario_name=scenario.name,
        run_id=run.id,
        state=state,
        state_label=label_for(state, run.completed_cases, run.total_cases),
        total_cases=run.total_cases, completed_cases=run.completed_cases,
        failed_cases=run.failed_cases, pct=pct, eta_seconds=eta,
        error_code=OptimizationErrorCode(run.error_code) if run.error_code else None,
        error_message=err_msg,
        started_at=run.started_at, ended_at=ended, duration_seconds=dur,
    )
```

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add app/services/optimization_progress_projector.py tests/test_optimization_progress_projector.py
git commit -m "feat(optimization): progress projector builds DTOs from DB"
```

---

### Task 19: Progress templates

**Files:**
- Create: `app/templates/components/optimization_progress_session.html`
- Create: `app/templates/components/_scenario_progress_row.html`

- [ ] **Step 1: Write scenario row partial**

```html
<!-- app/templates/components/_scenario_progress_row.html -->
{% set ICONS = {
    "completed":"✓","failed":"✗","cancelled":"⏹","partial":"⚠",
    "executing":"⟳","validating":"⟳","meshing":"⟳","selecting":"⟳","promoting":"⟳",
    "created":"⏸"
} %}
<div class="scenario-progress-row" data-state="{{ p.state.value }}">
  <div class="d-flex justify-content-between">
    <span>
      <span class="icon">{{ ICONS.get(p.state.value, "·") }}</span>
      <strong>{{ p.scenario_name }}</strong>
      <span class="text-muted">{{ p.state_label }}</span>
    </span>
    {% if p.duration_seconds is not none %}
      <small>{{ p.duration_seconds }}s</small>
    {% elif p.eta_seconds is not none %}
      <small>ETA {{ p.eta_seconds }}s</small>
    {% endif %}
  </div>
  {% if p.state.value in ("executing","meshing") and p.total_cases > 0 %}
  <div class="progress" style="height: 6px;">
    <div class="progress-bar" style="width: {{ p.pct }}%"></div>
  </div>
  {% endif %}
  {% if p.error_code %}
    <small class="text-danger">{{ p.error_code.value }}: {{ p.error_message or "" }}</small>
  {% endif %}
</div>
```

- [ ] **Step 2: Write session-level template**

```html
<!-- app/templates/components/optimization_progress_session.html -->
{% set s = progress %}
<div id="opt-progress"
     hx-get="/session-optimization/{{ s.session_run_id }}/progress-partial"
     hx-trigger="{% if not s.state.is_terminal() %}every 3s{% endif %}"
     hx-swap="outerHTML">
  <div class="d-flex justify-content-between">
    <h5>Session optimization — {{ s.scenarios|length }} scenarios</h5>
    {% if not s.state.is_terminal() %}
    <button hx-post="/optimization/cancel-active" hx-swap="none">Cancel</button>
    {% endif %}
  </div>
  <div class="progress mb-2"><div class="progress-bar" style="width: {{ s.aggregate_pct }}%"></div></div>
  <p>{{ s.state_label }} — {{ s.completed_cases }}/{{ s.total_cases }} ({{ s.aggregate_pct|int }}%)
    {% if s.eta_seconds %} — ETA {{ s.eta_seconds }}s{% endif %}</p>
  {% for sc in s.scenarios %}
    {% include "components/_scenario_progress_row.html" with context %}
    {# loop var in include: rename ‘p’ via `with p=sc` if required by framework #}
  {% endfor %}
</div>
```

Note: Jinja doesn't support passing vars via `include` directly with renaming; adjust by setting `{% set p = sc %}` immediately before the include, or rename `p` → `sc` inside the partial. Pick one and stay consistent.

- [ ] **Step 3: Update the existing progress-partial route**

In `app/routers/optimization.py::get_optimization_progress_partial`, switch to:
```python
from app.services.optimization_progress_projector import project_session_progress
progress = await project_session_progress(session_run_id, db)
return templates.TemplateResponse(
    "components/optimization_progress_session.html",
    {"request": request, "progress": progress},
)
```

- [ ] **Step 4: Manual smoke**

Trigger a small session optimization and visit `/session-optimization/<id>/progress-partial` — expect the new fragment to render per-scenario rows with labels.

- [ ] **Step 5: Commit**

```bash
git add app/templates/components/optimization_progress_session.html app/templates/components/_scenario_progress_row.html app/routers/optimization.py
git commit -m "feat(optimization): per-scenario progress UI using projector"
```

---

### Task 20: Active optimization banner

**Files:**
- Create: `app/templates/components/active_optimization_banner.html`
- Modify: `app/templates/layouts/base.html`
- Modify: `app/routers/optimization.py` (new endpoint)

- [ ] **Step 1: Write failing test**

```python
# tests/test_active_optimization_banner.py
async def test_banner_empty_when_no_active_run(client, logged_in_user):
    resp = await client.get("/optimization/active-banner")
    assert resp.status_code == 200
    assert resp.text.strip() == "" or "no-banner" in resp.text

async def test_banner_renders_when_active(client, logged_in_user_with_active_run):
    resp = await client.get("/optimization/active-banner")
    assert resp.status_code == 200
    assert "Optimization running" in resp.text
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Add endpoint**

```python
# app/routers/optimization.py
@router.get("/optimization/active-banner", response_class=HTMLResponse)
async def active_banner(
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """# Cyclomatic complexity: 2 / O(1)"""
    from app.services.concurrency_service import user_active_optimization
    active = await user_active_optimization(db, user.id)
    if active is None:
        return HTMLResponse("<div id='active-opt-banner' class='no-banner'></div>")
    # Resolve minimal info for banner
    return templates.TemplateResponse(
        "components/active_optimization_banner.html",
        {"request": request, "active": active},
    )
```

- [ ] **Step 4: Template**

```html
<!-- app/templates/components/active_optimization_banner.html -->
<div id="active-opt-banner"
     class="alert alert-info d-flex justify-content-between"
     hx-get="/optimization/active-banner"
     hx-trigger="every 5s"
     hx-swap="outerHTML">
  <span>⚡ Optimization running — <a href="{{ active.link }}">view progress</a></span>
  <span>{{ active.pct|int }}% {% if active.eta_seconds %}· ETA {{ active.eta_seconds }}s{% endif %}</span>
</div>
```

- [ ] **Step 5: Mount in base.html**

Inside `<body>`, near the top:
```html
<div id="active-opt-banner" hx-get="/optimization/active-banner" hx-trigger="load, every 5s" hx-swap="outerHTML"></div>
```

- [ ] **Step 6: Run — expect pass**

- [ ] **Step 7: Commit**

```bash
git add app/routers/optimization.py app/templates/components/active_optimization_banner.html app/templates/layouts/base.html tests/test_active_optimization_banner.py
git commit -m "feat(optimization): global active optimization banner"
```

---

### Task 21: Tier cap in session optimization modal + disabled checkboxes

**Files:**
- Modify: `app/templates/components/optimization_config_modal.html`
- Modify: `app/routers/estimate.py` (return max_scenarios in estimate payload)

- [ ] **Step 1: Return max_scenarios from estimate endpoint**

In the session estimate response template, include:
```python
{"max_scenarios": user.active_tier.max_scenarios, "tier_slug": user.active_tier.slug, ...}
```

- [ ] **Step 2: Update modal template**

Add near the scenario checkboxes:
```html
{% if max_scenarios %}
<div class="tier-cap-hint">
  Your <strong>{{ tier_slug }}</strong> plan allows up to <strong>{{ max_scenarios }}</strong> scenarios per optimization.
  <a href="/account">Upgrade</a> for more.
</div>
{% endif %}
<input type="checkbox" class="scenario-checkbox" name="scenario_ids" value="{{ s.id }}"
       {% if selected_count >= max_scenarios and s.id not in selected_ids %}disabled{% endif %}>
```

Add a small JS snippet (or Alpine/htmx attrs) that disables further checkboxes once the count hits the cap:

```html
<script>
(() => {
  const cap = {{ max_scenarios or 'Infinity' }};
  const boxes = () => document.querySelectorAll('.scenario-checkbox');
  const selected = () => [...boxes()].filter(b => b.checked).length;
  const refresh = () => {
    const n = selected();
    boxes().forEach(b => { if (!b.checked) b.disabled = n >= cap; });
  };
  boxes().forEach(b => b.addEventListener('change', refresh));
  refresh();
})();
</script>
```

- [ ] **Step 3: Smoke**

Open the modal as a PRO user with a session that has 5 scenarios. Verify the 4th/5th checkboxes disable after 3 are checked.

- [ ] **Step 4: Commit**

```bash
git add app/templates/components/optimization_config_modal.html app/routers/estimate.py
git commit -m "feat(optimization): tier cap visible in modal; checkboxes disabled past cap"
```

---

### Task 22: Optimize button lockout when active run

**Files:**
- Modify: `app/templates/components/optimization_config_modal.html`
- Modify: `app/routers/estimate.py`

- [ ] **Step 1: Surface lock status in estimate response**

Add `{"has_active_run": bool, "active_run_link": str|None}` to the estimate endpoint context.

- [ ] **Step 2: Disable submit in modal**

```html
{% if has_active_run %}
<button type="submit" class="btn btn-primary" disabled>Optimize (disabled: run in progress)</button>
<a href="{{ active_run_link }}">See active run</a>
{% else %}
<button type="submit" class="btn btn-primary">Optimize</button>
{% endif %}
```

- [ ] **Step 3: Smoke**

Start a run. Open the modal elsewhere. Confirm the button is disabled + link visible.

- [ ] **Step 4: Commit**

```bash
git add app/templates/components/optimization_config_modal.html app/routers/estimate.py
git commit -m "feat(optimization): disable optimize button when user has active run"
```

---

### Task 23: Deletion service (soft-delete with logical cascade)

**Files:**
- Create: `app/services/deletion_service.py`
- Test: `tests/test_deletion_service.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_deletion_service.py
async def test_soft_delete_session_blocked_when_active_opt(db, session_with_active_run):
    from app.services.deletion_service import soft_delete_session, DeletionBlocked
    import pytest
    with pytest.raises(DeletionBlocked):
        await soft_delete_session(db, session_with_active_run.id)


async def test_soft_delete_session_cascades(db, session_with_scenarios):
    from app.services.deletion_service import soft_delete_session
    await soft_delete_session(db, session_with_scenarios.id)
    # After delete: session.deleted_at is set, scenarios.deleted_at is set
    await db.refresh(session_with_scenarios)
    assert session_with_scenarios.deleted_at is not None
    for sc in session_with_scenarios.scenarios:
        await db.refresh(sc)
        assert sc.deleted_at is not None
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Implement**

```python
# app/services/deletion_service.py
"""Soft-delete sessions and scenarios with logical cascade.

All list queries must filter `deleted_at IS NULL`.

# Cyclomatic complexity per function: documented
# Algorithmic complexity: O(1) UPDATE using SQL
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import OptimizationState
from app.models.optimization_run import OptimizationRun
from app.models.scenario import Scenario
from app.models.session import Session
from app.models.session_optimization import SessionOptimizationRun


ACTIVE_STATES = {s.value for s in OptimizationState if not s.is_terminal()}


class DeletionBlocked(Exception):
    """Raised when an active optimization prevents deletion."""


async def soft_delete_session(db: AsyncSession, session_id: uuid.UUID) -> None:
    """# Cyclomatic complexity: 3 / O(1)"""
    if await _session_has_active_opt(db, session_id):
        raise DeletionBlocked("Session has an active optimization.")
    now = datetime.now(timezone.utc)
    await db.execute(update(Session).where(Session.id == session_id).values(deleted_at=now))
    await db.execute(update(Scenario).where(Scenario.session_id == session_id).values(deleted_at=now))
    await db.commit()


async def soft_delete_scenario(db: AsyncSession, scenario_id: uuid.UUID) -> None:
    """# Cyclomatic complexity: 3 / O(1)"""
    if await _scenario_has_active_opt(db, scenario_id):
        raise DeletionBlocked("Scenario has an active optimization.")
    now = datetime.now(timezone.utc)
    await db.execute(update(Scenario).where(Scenario.id == scenario_id).values(deleted_at=now))
    await db.commit()


async def _session_has_active_opt(db: AsyncSession, session_id: uuid.UUID) -> bool:
    """# Cyclomatic complexity: 1 / O(1)"""
    stmt = select(SessionOptimizationRun.id).where(
        SessionOptimizationRun.session_id == session_id,
        SessionOptimizationRun.status.in_(ACTIVE_STATES),
    ).limit(1)
    return (await db.execute(stmt)).first() is not None


async def _scenario_has_active_opt(db: AsyncSession, scenario_id: uuid.UUID) -> bool:
    """# Cyclomatic complexity: 1 / O(1)"""
    stmt = select(OptimizationRun.id).where(
        OptimizationRun.scenario_id == scenario_id,
        OptimizationRun.status.in_(ACTIVE_STATES),
    ).limit(1)
    return (await db.execute(stmt)).first() is not None
```

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Filter soft-deleted in existing list queries**

In `app/services/scenario_service.py`, add `.where(Scenario.deleted_at.is_(None))` to the query that lists scenarios of a session. Similarly for session list queries.

- [ ] **Step 6: Run full test suite to catch regressions**

Run: `docker exec a_lcoh-lcoh-web-1 pytest -x`

- [ ] **Step 7: Commit**

```bash
git add app/services/deletion_service.py app/services/scenario_service.py tests/test_deletion_service.py
git commit -m "feat(deletion): soft-delete service with active-opt protection + cascade"
```

---

### Task 24: Deletion router + confirmation endpoints

**Files:**
- Create: `app/routers/deletion.py`
- Create: `app/templates/components/delete_confirm_session.html`
- Create: `app/templates/components/delete_confirm_scenario.html`
- Modify: `app/main.py` (register new router)

- [ ] **Step 1: Write failing test**

```python
# tests/test_deletion_router.py
async def test_delete_session_requires_matching_name(client, user, session):
    resp = await client.post(
        f"/sessions/{session.id}/delete",
        data={"confirm_name": "wrong name"},
    )
    assert resp.status_code == 400 or "confirm" in resp.text.lower()

async def test_delete_session_succeeds_with_correct_name(client, user, session):
    resp = await client.post(
        f"/sessions/{session.id}/delete",
        data={"confirm_name": session.name},
        follow_redirects=False,
    )
    assert resp.status_code == 303
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Implement router**

```python
# app/routers/deletion.py
"""Soft-delete endpoints for sessions and scenarios.

# Cyclomatic complexity per endpoint: documented inline
"""
from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.models.session import Session
from app.models.scenario import Scenario
from app.services.deletion_service import (
    soft_delete_session, soft_delete_scenario, DeletionBlocked,
)

router = APIRouter(tags=["deletion"])
templates = Jinja2Templates(directory="app/templates")


@router.get("/sessions/{session_id}/delete-confirm", response_class=HTMLResponse)
async def confirm_delete_session(
    session_id: uuid.UUID, request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> HTMLResponse:
    """# Cyclomatic complexity: 2 / O(1)"""
    sess = await _load_owned_session(db, session_id, user.id)
    return templates.TemplateResponse(
        "components/delete_confirm_session.html",
        {"request": request, "session": sess},
    )


@router.post("/sessions/{session_id}/delete")
async def delete_session(
    session_id: uuid.UUID, request: Request,
    confirm_name: str = Form(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """# Cyclomatic complexity: 4 / O(1)"""
    sess = await _load_owned_session(db, session_id, user.id)
    if confirm_name.strip() != sess.name:
        return RedirectResponse(f"/sessions/{session_id}?delete_error=name_mismatch", 303)
    try:
        await soft_delete_session(db, session_id)
    except DeletionBlocked:
        return RedirectResponse(f"/sessions/{session_id}?delete_error=ACTIVE_OPTIMIZATION_BLOCKS_DELETE", 303)
    return RedirectResponse("/dashboard?deleted=session", 303)


# Mirror endpoints for scenarios: /scenarios/{id}/delete-confirm, /scenarios/{id}/delete
```

- [ ] **Step 4: Confirmation template**

```html
<!-- app/templates/components/delete_confirm_session.html -->
<form method="post" action="/sessions/{{ session.id }}/delete">
  <p>This will permanently remove session <strong>{{ session.name }}</strong> and all its scenarios.</p>
  <p>Type the session name to confirm:</p>
  <input name="confirm_name" autocomplete="off" required>
  <button type="submit" class="btn btn-danger">Delete session</button>
</form>
```

- [ ] **Step 5: Register router in main.py**

```python
from app.routers import deletion
app.include_router(deletion.router)
```

- [ ] **Step 6: Run — expect pass**

- [ ] **Step 7: Commit**

```bash
git add app/routers/deletion.py app/main.py app/templates/components/delete_confirm_*.html tests/test_deletion_router.py
git commit -m "feat(deletion): confirm-by-name delete endpoints for sessions and scenarios"
```

---

### Task 25: Deletion UI in dashboard, session page, wizard

**Files:**
- Modify: `app/templates/dashboard.html`
- Modify: `app/templates/session_detail.html`
- Modify: `app/templates/components/stepper.html`

- [ ] **Step 1: Dashboard row button**

Add a trailing 🗑 button per session row:
```html
<button hx-get="/sessions/{{ s.id }}/delete-confirm" hx-target="#delete-modal" hx-swap="innerHTML"
        title="Delete session">🗑</button>
```

Add a modal container at the bottom:
```html
<div id="delete-modal"></div>
```

- [ ] **Step 2: Session detail footer**

```html
<hr>
<section>
  <button hx-get="/sessions/{{ session.id }}/delete-confirm" hx-target="#delete-modal">Delete session</button>
</section>
<div id="delete-modal"></div>
```

- [ ] **Step 3: Wizard stepper**

Add button, disabled if the current scenario is the only one in its session:
```html
<button
  hx-get="/scenarios/{{ scenario.id }}/delete-confirm"
  hx-target="#delete-modal"
  {% if session.scenarios|length <= 1 %}disabled title="Cannot delete the only scenario"{% endif %}>
  Delete scenario
</button>
```

- [ ] **Step 4: Manual smoke**

Run through each page, confirm delete flow works end-to-end and honors the "can't delete only scenario" rule.

- [ ] **Step 5: Commit**

```bash
git add app/templates/dashboard.html app/templates/session_detail.html app/templates/components/stepper.html
git commit -m "feat(deletion): UI hooks on dashboard, session page, and wizard stepper"
```

---

### Task 26: Mesh defaults in config.py

**Files:**
- Modify: `app/config.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_mesh_defaults_lowered.py
def test_mesh_defaults_reduced():
    from app.config import get_settings
    s = get_settings()
    assert s.mesh_pressure_points_default == 5
    assert s.mesh_geometry_points_default == 7
    assert s.mesh_membrane_candidates_default == 4
```

- [ ] **Step 2: Run — expect fail**

- [ ] **Step 3: Update Settings**

Inside `Settings`:
```python
mesh_pressure_points_default: int = int(os.getenv("LCOH_MESH_PRESSURE_DEFAULT", "5"))
mesh_geometry_points_default: int = int(os.getenv("LCOH_MESH_GEOMETRY_DEFAULT", "7"))
mesh_membrane_candidates_default: int = int(os.getenv("LCOH_MESH_MEMBRANE_DEFAULT", "4"))
```

And wherever the modal default is wired (`app/routers/optimization.py` or the modal Jinja context), pull from these settings instead of hard-coding 7/11/4.

- [ ] **Step 4: Run — expect pass**

- [ ] **Step 5: Commit**

```bash
git add app/config.py app/routers/optimization.py app/templates/components/optimization_config_modal.html tests/test_mesh_defaults_lowered.py
git commit -m "feat(optimization): lower mesh defaults to 4x5x7=140 cases"
```

---

### Task 27: Smoke curl doc for optimization

**Files:**
- Create: `docs/smoke/optimization.md`

- [ ] **Step 1: Write the smoke doc**

```markdown
# Optimization smoke tests

Run these curls after any deploy touching optimization. Replace TOKEN and IDs.

## Golden path — session optimize

    curl -X POST http://10.27.43.53:6010/sessions/$SESSION/optimize \
      -H "Cookie: session=$TOKEN" \
      -H "Content-Type: application/json" \
      -d '{"scenario_ids":["$S1","$S2"],"objective":"min_lcoh"}'

Expected: 202 with `{ "session_run_id": "..." }`.

## Preflight catches missing CSV

    curl -X POST http://10.27.43.53:6010/sessions/$SESSION_CSV_MISSING/optimize ...

Expected: 200 with `data-error-code="MISSING_CSV_PROFILE"` in body.

## Lock enforcement

While a run is active, a second POST should return 200 with error code `USER_LOCK_ACTIVE`.

## Cap enforcement

    curl -X POST http://10.27.43.53:6010/sessions/$SESSION/optimize \
      -H "..." -d '{"scenario_ids":[...20 ids...],"objective":"min_lcoh"}'

Expected for PRO user: 200 with `TIER_CAP_EXCEEDED`.

## Cancel active run

    curl -X POST http://10.27.43.53:6010/optimization/cancel-active -H "Cookie: session=$TOKEN"

Expected: 200, session run transitions to `cancelled`.

## Delete session (confirm-by-name required)

    curl -X POST http://10.27.43.53:6010/sessions/$SESSION/delete \
      -H "Cookie: session=$TOKEN" -d "confirm_name=$SESSION_NAME"

Expected: 303 redirect to `/dashboard?deleted=session`.
```

- [ ] **Step 2: Commit**

```bash
git add docs/smoke/optimization.md
git commit -m "docs(optimization): smoke curl reference for deploy verification"
```

---

## Phase 4 — Cleanup legacy code

### Task 28: Remove legacy pre-flight validation helpers

**Files:**
- Modify: `app/routers/optimization.py` — remove `_check_cases_cap`, `_check_user_lock` (superseded by preflight)

- [ ] **Step 1: Find call sites**

Run: use `Grep` (or `grep -rn "_check_cases_cap\\|_check_user_lock" app/`). Verify no remaining non-test callers.

- [ ] **Step 2: Delete the helpers and any stale imports**

- [ ] **Step 3: Run full test suite**

Run: `docker exec a_lcoh-lcoh-web-1 pytest -x`
Expected: all green.

- [ ] **Step 4: Commit**

```bash
git add app/routers/optimization.py
git commit -m "chore(optimization): remove legacy cap/lock helpers (superseded by preflight)"
```

---

### Task 29: Remove legacy 10-min watchdog branch

**Files:**
- Modify: `app/tasks/watchdog.py`

- [ ] **Step 1: Remove the `total_cases=0 after 10 min` branch**

The new per-state timeout on `validating` + `meshing` covers this case at ~90 s instead of 10 min. Delete the old branch.

- [ ] **Step 2: Run watchdog tests**

Run: `docker exec a_lcoh-lcoh-web-1 pytest tests/test_watchdog* -v`
Expected: all green.

- [ ] **Step 3: Commit**

```bash
git add app/tasks/watchdog.py
git commit -m "chore(optimization): drop legacy 10-min global watchdog branch"
```

---

### Task 30: Remove legacy progress template

**Files:**
- Delete: `app/templates/components/optimization_progress.html` (old polling fragment, now superseded)
- Update references that still point at it, if any.

- [ ] **Step 1: Search for references**

Run: Grep `optimization_progress.html` across `app/templates/` and `app/routers/`. If nothing references it outside the new file, safe to delete.

- [ ] **Step 2: Delete file and update includes**

- [ ] **Step 3: Run tests + smoke manually**

Check dashboard, session page, wizard, modal, banner — all render without 500s.

- [ ] **Step 4: Commit**

```bash
git rm app/templates/components/optimization_progress.html
git commit -m "chore(optimization): remove legacy progress template"
```

---

## Phase boundary checkpoints

After each phase, run the full verification:

```bash
docker exec a_lcoh-lcoh-web-1 pytest -x
docker exec a_lcoh-lcoh-web-1 alembic upgrade head   # sanity
# Smoke: walk through docs/smoke/optimization.md curls
```

Open a PR from `feat/optimization-guardrails` to `master` at the end of **each phase**. Four PRs total.

---

## Criteria of success (from spec)

1. Failure visible in ≤ 3 s with correct `error_code`.
2. Per-scenario progress (name + stage + % + ETA) rendered live.
3. Tier cap enforced in UI and backend.
4. Lock visible: button disabled + global banner.
5. Cache hit rate ≥ 0.90 on 140-case runs.
6. Deletion protected (blocked while optimizing) + immediate soft-delete + logical cascade.
7. Zero silent 10-minute failures — per-state timeout replaces global one.
