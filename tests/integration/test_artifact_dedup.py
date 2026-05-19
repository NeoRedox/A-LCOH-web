"""Integration tests for save_artifact deduplication semantics.

Regression coverage for the bug where two artifacts of the same artifact_type
saved for the same step would silently deactivate each other, dropping the
first one from `load_all_current_artifacts` (and therefore from the user-facing
ZIP download).

The semantically correct unique key for "the current version of a file" is
(scenario_id, step_id, file_path) — not (step_id, artifact_type).

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.user import User
from app.services.artifact_service import (
    load_all_current_artifacts,
    save_artifact,
)


@pytest.fixture
async def db_session():
    """Async DB session that rolls back at teardown.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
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


async def _make_scenario_with_step(db, step_number: int) -> tuple[Scenario, ScenarioStep]:
    """Create a throwaway user/scenario/step trio for the test.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    user = User(
        email=f"art-dedup-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=False,
    )
    db.add(user)
    await db.flush()

    scenario = Scenario(user_id=user.id, name="dedup-test")
    db.add(scenario)
    await db.flush()

    step = ScenarioStep(
        scenario_id=scenario.id,
        step_number=step_number,
        status="ready_to_commit",
    )
    db.add(step)
    await db.flush()
    return scenario, step


async def test_two_same_type_artifacts_both_current(db_session) -> None:
    """Two distinct files of the same artifact_type for the same step must
    both remain `is_current=True` and appear in `load_all_current_artifacts`.

    Reproduces the step-5 bug: `modeling_data.parquet` and
    `lcoh_yearly.parquet` both saved under artifact_type='parquet' for the
    same step_id; the second save used to silently deactivate the first.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is the number of saved artifacts
    """
    scenario, step = await _make_scenario_with_step(db_session, step_number=5)

    await save_artifact(
        db_session, scenario.id, step.id, 5,
        "modeling_data.parquet", b"PARQUETMOD",
        artifact_type="parquet",
    )
    await save_artifact(
        db_session, scenario.id, step.id, 5,
        "lcoh_yearly.parquet", b"PARQUETYEAR",
        artifact_type="parquet",
    )

    arts = await load_all_current_artifacts(db_session, scenario.id)
    filenames = sorted(a.file_path.rsplit("/", 1)[-1] for a, _, _ in arts)
    assert filenames == ["lcoh_yearly.parquet", "modeling_data.parquet"], (
        "Both same-type parquets for the same step must remain current; "
        f"got {filenames}"
    )


async def test_resaving_same_filepath_deactivates_old_version(db_session) -> None:
    """Re-saving the SAME filename for the same step must still deactivate
    the previous version (only one current row per file_path).

    Guards the fix from over-correcting: dedup must be keyed by file_path,
    not removed entirely.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    scenario, step = await _make_scenario_with_step(db_session, step_number=3)

    a1 = await save_artifact(
        db_session, scenario.id, step.id, 3,
        "modeling_data.parquet", b"V1",
        artifact_type="parquet",
    )
    a2 = await save_artifact(
        db_session, scenario.id, step.id, 3,
        "modeling_data.parquet", b"V2",
        artifact_type="parquet",
    )

    await db_session.refresh(a1)
    await db_session.refresh(a2)
    assert a1.is_current is False, "Previous version of same file must be deactivated"
    assert a2.is_current is True, "Latest version of same file must be current"
