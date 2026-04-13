"""CRUD service for ScenarioStep entities.

Provides async functions that operate on an ``AsyncSession`` passed by the
caller.  The caller is responsible for committing or rolling back the
transaction; functions here only ``flush`` when they need materialised state.

Cyclomatic complexity annotations are included per function.
Algorithmic complexity annotations are included per function.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.artifact import Artifact
from app.models.scenario_step import ScenarioStep

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_MAX_STEP = 6
_STATUS_DIRTY = "dirty"
_STATUS_LOCKED = "locked"
_STATUS_AVAILABLE = "available"
_STATUS_DISABLED = "disabled"
_STATUS_NEEDS_RERUN = "needs_rerun"
_DRAFT_TRIGGER_STATUSES = frozenset({_STATUS_AVAILABLE, _STATUS_LOCKED})


async def get_step(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    step_number: int,
) -> ScenarioStep | None:
    """Get a specific step by scenario_id and step_number.

    Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    stmt = select(ScenarioStep).where(
        ScenarioStep.scenario_id == scenario_id,
        ScenarioStep.step_number == step_number,
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def save_input_draft(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    step_number: int,
    input_draft: dict[str, Any],
) -> ScenarioStep:
    """Save form data as input_draft.

    Sets status to 'dirty' if the step was 'available' or 'locked'.

    Raises ``ValueError`` if the step does not exist.

    Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    step = await get_step(db, scenario_id, step_number)
    if step is None:
        raise ValueError(
            f"Step {step_number} not found for scenario {scenario_id}"
        )

    step.input_draft = input_draft

    if step.status in _DRAFT_TRIGGER_STATUSES:
        step.status = _STATUS_DIRTY

    await db.flush()
    return step


async def update_step_status(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    step_number: int,
    status: str,
    **kwargs: Any,
) -> ScenarioStep:
    """Update step status and optional fields.

    Accepted keyword arguments: ``output_summary``, ``error_message``,
    ``started_at``, ``ended_at``.

    Raises ``ValueError`` if the step does not exist.

    Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    step = await get_step(db, scenario_id, step_number)
    if step is None:
        raise ValueError(
            f"Step {step_number} not found for scenario {scenario_id}"
        )

    step.status = status

    _allowed_fields = frozenset({"output_summary", "error_message", "started_at", "ended_at"})
    for key, value in kwargs.items():
        if key not in _allowed_fields:
            raise ValueError(f"Unexpected keyword argument: {key}")
        setattr(step, key, value)

    await db.flush()
    return step


async def commit_step(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    step_number: int,
) -> ScenarioStep:
    """Commit a step.

    1. Copy ``input_draft`` -> ``input_snapshot``
    2. Compute ``commit_hash`` (sha256 of JSON-serialised input_snapshot)
    3. Set status to 'locked', set ``committed_at``
    4. Set next step (step_number + 1) to 'available' if it exists and is
       'disabled'
    5. Return the committed step

    Raises ``ValueError`` if the step does not exist.

    Cyclomatic complexity: 4
    # Algorithmic complexity: O(1)
    """
    step = await get_step(db, scenario_id, step_number)
    if step is None:
        raise ValueError(
            f"Step {step_number} not found for scenario {scenario_id}"
        )

    # 1. Snapshot (default to empty dict for steps with no user inputs)
    step.input_snapshot = step.input_draft if step.input_draft is not None else {}

    # 2. Hash
    serialised = json.dumps(step.input_snapshot, sort_keys=True)
    step.commit_hash = hashlib.sha256(serialised.encode("utf-8")).hexdigest()

    # 3. Lock
    step.status = _STATUS_LOCKED
    step.committed_at = datetime.now(timezone.utc)

    # 4. Unlock next step if applicable
    next_step_number = step_number + 1
    if next_step_number <= _MAX_STEP:
        next_step = await get_step(db, scenario_id, next_step_number)
        if next_step is not None and next_step.status in (
            _STATUS_DISABLED, _STATUS_NEEDS_RERUN,
        ):
            next_step.status = _STATUS_AVAILABLE

    await db.flush()
    return step


async def invalidate_subsequent_steps(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    from_step: int,
) -> list[ScenarioStep]:
    """Reset the wizard chain after ``from_step``.

    Called when a previously committed step is re-committed.  Resets the
    sequential wizard flow:

    - Step ``from_step + 1`` → ``available`` (user can work on it next).
    - Steps ``from_step + 2`` through ``6`` → ``disabled`` (locked until
      prior steps are committed again).
    - Clears stale ``output_summary``, ``error_message``, ``input_snapshot``,
      ``committed_at``, and ``commit_hash`` on all invalidated steps.
    - Preserves ``input_draft`` so users don't lose previously entered data.
    - Marks artifacts as ``is_current = false``.

    Cyclomatic complexity: 4
    # Algorithmic complexity: O(N) where N is the number of subsequent steps
    """
    stmt = (
        select(ScenarioStep)
        .where(
            ScenarioStep.scenario_id == scenario_id,
            ScenarioStep.step_number > from_step,
        )
        .order_by(ScenarioStep.step_number)
    )
    result = await db.execute(stmt)
    steps = list(result.scalars().all())

    if not steps:
        return []

    step_ids = [s.id for s in steps]

    next_step_number = from_step + 1
    for step in steps:
        # First subsequent step is available; the rest are disabled.
        if step.step_number == next_step_number:
            step.status = _STATUS_AVAILABLE
        else:
            step.status = _STATUS_DISABLED

        # Clear stale committed data (keep input_draft for convenience).
        step.output_summary = None
        step.error_message = None
        step.input_snapshot = None
        step.committed_at = None
        step.commit_hash = None

    # Mark artifacts as not current
    artifact_stmt = (
        update(Artifact)
        .where(Artifact.step_id.in_(step_ids))
        .values(is_current=False)
    )
    await db.execute(artifact_stmt)

    await db.flush()
    return steps
