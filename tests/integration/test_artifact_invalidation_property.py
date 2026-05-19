"""EFTDD property + contract tests for the artifact_service lifecycle.

Locks the invariants that downstream code relies on:
 - `invalidate_artifacts(scenario, from_step=N)` marks every step > N
   as `is_current=False`, and never touches steps <= N.
 - `save_artifact` populates the SHA-256 + size fields so the dedup
   write protection downstream stays meaningful.
 - `load_artifact_by_type` returns a SINGLE row even when multiple
   same-type artifacts exist (latent ambiguity surface — guards against
   silent regressions if a future caller assumes uniqueness).

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(N) where N is rows persisted
"""
from __future__ import annotations

import hashlib
import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.artifact import Artifact
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.user import User
from app.services.artifact_service import (
    invalidate_artifacts,
    load_artifact_by_type,
    save_artifact,
)


@pytest.fixture
async def db_session():
    """# Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    Maker = async_sessionmaker(engine, expire_on_commit=False)
    async with Maker() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


async def _scaffold(db) -> tuple[Scenario, dict[int, ScenarioStep]]:
    """Create a scenario with steps 1-5 attached.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    user = User(
        email=f"art-inv-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=False,
    )
    db.add(user)
    await db.flush()

    scenario = Scenario(user_id=user.id, name="invalidation-test")
    db.add(scenario)
    await db.flush()

    steps: dict[int, ScenarioStep] = {}
    for n in range(1, 6):
        step = ScenarioStep(scenario_id=scenario.id, step_number=n, status="locked")
        db.add(step)
        await db.flush()
        steps[n] = step
    return scenario, steps


async def test_invalidate_artifacts_only_touches_downstream(db_session) -> None:
    """`invalidate_artifacts(scenario, from_step=2)` deactivates artifacts
    on steps 3, 4, 5 only, never on steps 1 and 2.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N is the number of artifacts created
    """
    scenario, steps = await _scaffold(db_session)
    saved: dict[int, Artifact] = {}
    for n in (1, 2, 3, 4, 5):
        saved[n] = await save_artifact(
            db_session, scenario.id, steps[n].id, n,
            f"step_{n}_data.parquet", b"payload",
            artifact_type="parquet",
        )

    invalidated = await invalidate_artifacts(db_session, scenario.id, from_step=2)
    assert invalidated == 3, (
        f"Expected to invalidate steps 3+4+5 = 3 rows; got {invalidated}."
    )
    for n in (1, 2):
        await db_session.refresh(saved[n])
        assert saved[n].is_current is True, f"Step {n} unexpectedly deactivated."
    for n in (3, 4, 5):
        await db_session.refresh(saved[n])
        assert saved[n].is_current is False, f"Step {n} should be invalidated."


async def test_save_artifact_populates_integrity_fields(db_session) -> None:
    """SHA-256 + size_bytes + content_type are populated correctly so the
    artifact row carries enough information for download integrity checks
    and ZIP exports without re-reading the file from disk.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(B) where B is len(data)
    """
    scenario, steps = await _scaffold(db_session)
    payload = b"hello-world-artifact"
    art = await save_artifact(
        db_session, scenario.id, steps[1].id, 1,
        "uploaded_profile.csv", payload,
        artifact_type="csv", content_type="text/csv",
    )
    assert art.size_bytes == len(payload)
    assert art.sha256 == hashlib.sha256(payload).hexdigest()
    assert art.content_type == "text/csv"
    assert art.is_current is True


async def test_load_artifact_by_type_returns_some_artifact_when_ambiguous(db_session) -> None:
    """After the dedup-by-file_path fix, multiple same-type artifacts can
    coexist as current rows. `load_artifact_by_type` still uses
    `LIMIT 1` so it returns *one* of them; with same-transaction inserts
    the ORDER BY created_at DESC tiebreaker is non-deterministic at the
    DB level.

    This locks the *current* observable contract — non-None when at
    least one current artifact exists, and the returned row is one of
    the genuine ones (not garbage). Audit finding: callers that need a
    deterministic single result should switch to a file_path lookup or
    use `load_all_current_artifacts`.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    scenario, steps = await _scaffold(db_session)
    first = await save_artifact(
        db_session, scenario.id, steps[5].id, 5,
        "modeling_data.parquet", b"A",
        artifact_type="parquet",
    )
    second = await save_artifact(
        db_session, scenario.id, steps[5].id, 5,
        "lcoh_yearly.parquet", b"BB",
        artifact_type="parquet",
    )
    found = await load_artifact_by_type(db_session, scenario.id, 5, "parquet")
    assert found is not None, (
        "load_artifact_by_type must return one current row when at least one exists."
    )
    artifact, _data = found
    assert artifact.id in {first.id, second.id}, (
        "Returned artifact must be one of the two we just saved."
    )
