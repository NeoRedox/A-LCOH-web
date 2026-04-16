"""Tests for soft-delete service.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1)
"""
from __future__ import annotations
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.enums import OptimizationState
from app.services.deletion_service import (
    DeletionBlocked,
    soft_delete_session,
    soft_delete_scenario,
    ACTIVE_STATES,
)


def test_active_states_contains_non_terminal_states():
    """ACTIVE_STATES covers all non-terminal FSM states."""
    terminal = {s.value for s in OptimizationState if s.is_terminal()}
    active = ACTIVE_STATES
    assert not (active & terminal), "Terminal states must not be in ACTIVE_STATES"
    assert "executing" in active
    assert "validating" in active
    assert "failed" not in active
    assert "completed" not in active


async def test_soft_delete_session_blocked_when_active_session_opt(monkeypatch):
    """soft_delete_session raises DeletionBlocked if session has active SessionOptimizationRun."""
    async def fake_has_active(db, session_id):
        return True

    monkeypatch.setattr(
        "app.services.deletion_service._session_has_active_opt",
        fake_has_active,
    )
    db = AsyncMock()
    with pytest.raises(DeletionBlocked):
        await soft_delete_session(db, uuid.uuid4())


async def test_soft_delete_scenario_blocked_when_active_opt(monkeypatch):
    """soft_delete_scenario raises DeletionBlocked if scenario has active OptimizationRun."""
    async def fake_has_active(db, scenario_id):
        return True

    monkeypatch.setattr(
        "app.services.deletion_service._scenario_has_active_opt",
        fake_has_active,
    )
    db = AsyncMock()
    with pytest.raises(DeletionBlocked):
        await soft_delete_scenario(db, uuid.uuid4())


async def test_soft_delete_scenario_blocked_when_last_in_session(monkeypatch):
    """soft_delete_scenario raises DeletionBlocked when scenario is the last in session."""
    async def fake_no_active(db, scenario_id):
        return False  # No active opt

    async def fake_is_last(db, scenario_id):
        return True  # Is last scenario

    monkeypatch.setattr(
        "app.services.deletion_service._scenario_has_active_opt",
        fake_no_active,
    )
    monkeypatch.setattr(
        "app.services.deletion_service._scenario_is_last_in_session",
        fake_is_last,
    )
    db = AsyncMock()
    with pytest.raises(DeletionBlocked, match="only scenario"):
        await soft_delete_scenario(db, uuid.uuid4())
