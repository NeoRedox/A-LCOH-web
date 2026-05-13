# tests/test_concurrency_service.py
"""Tests for concurrency_service — per-user active optimization detection.

Uses AsyncMock to avoid real DB dependency, consistent with the codebase pattern.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

from app.services.concurrency_service import user_active_optimization


def _make_db() -> AsyncMock:
    """Return a minimal AsyncSession mock with async execute.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    return db


async def test_no_active_returns_none():
    """User with no active runs returns None for both session and scenario queries.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    db = _make_db()
    no_result = MagicMock()
    no_result.first.return_value = None
    db.execute.return_value = no_result

    result = await user_active_optimization(db, uuid.uuid4())
    assert result is None


async def test_active_session_run_returned():
    """Active session-level run is detected and returned with type='session'.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    db = _make_db()
    run_id = uuid.uuid4()
    session_id = uuid.uuid4()

    row = MagicMock()
    row.id = run_id
    row.session_id = session_id
    row.name = "Test Session"
    row.runs_completed = 3
    row.total_runs = 10
    row.status = "executing"
    row.started_at = datetime.now(timezone.utc) - timedelta(seconds=84)

    yes_result = MagicMock()
    yes_result.first.return_value = row

    # Second execute call inside the session branch aggregates child runs'
    # completed_cases / total_cases for live case progress.
    case_row = (100, 616)
    case_result = MagicMock()
    case_result.first.return_value = case_row
    db.execute.side_effect = [yes_result, case_result]

    result = await user_active_optimization(db, uuid.uuid4())
    assert result is not None
    assert result["type"] == "session"
    assert result["id"] == run_id
    assert result["progress"] == "3/10 scenarios"
    assert result["case_progress"] == "100/616 cases"
    assert result["state"] == "executing"
    assert result["elapsed"] == "1m 24s"


async def test_active_scenario_run_returned():
    """Active standalone scenario run returned when no session run exists.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    db = _make_db()
    run_id = uuid.uuid4()
    scenario_id = uuid.uuid4()

    no_result = MagicMock()
    no_result.first.return_value = None

    row = MagicMock()
    row.id = run_id
    row.scenario_id = scenario_id
    row.name = "Test Scenario"
    row.completed_cases = 50
    row.total_cases = 308
    row.status = "executing"
    row.started_at = datetime.now(timezone.utc) - timedelta(seconds=30)

    yes_result = MagicMock()
    yes_result.first.return_value = row

    # First call (session run query) → None; second call (scenario run query) → row
    db.execute.side_effect = [no_result, yes_result]

    result = await user_active_optimization(db, uuid.uuid4())
    assert result is not None
    assert result["type"] == "scenario"
    assert result["id"] == run_id
    assert result["progress"] == "50/308 cases"
    assert result["case_progress"] is None
    assert result["state"] == "executing"
    assert result["elapsed"] == "30s"


async def test_completed_run_not_returned():
    """Completed runs are not returned — both queries return None.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    db = _make_db()
    no_result = MagicMock()
    no_result.first.return_value = None
    db.execute.return_value = no_result

    result = await user_active_optimization(db, uuid.uuid4())
    assert result is None
