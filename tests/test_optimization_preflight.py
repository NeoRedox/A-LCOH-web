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
