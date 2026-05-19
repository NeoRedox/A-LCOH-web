"""Artifact storage service.

Manages saving/loading artifacts to/from the Docker volume
and tracking them in the database.

Volume path structure: ``{ARTIFACTS_PATH}/{scenario_id}/step_{n}/{filename}``

Cyclomatic complexity:
Algorithmic complexity:
    save_artifact = CC 1, AC O(B) where B is the number of artifact bytes
    load_artifact = CC 2, AC O(B) where B is the number of artifact bytes
    load_artifact_by_type = CC 3, AC O(B) where B is the number of artifact bytes
    invalidate_artifacts = CC 2, AC O(N) where N is the number of invalidated artifacts
"""
from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.artifact import Artifact

_settings = get_settings()


def _artifact_dir(scenario_id: uuid.UUID, step_number: int) -> Path:
    """Build the filesystem path for a step's artifacts.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return Path(_settings.artifacts_path) / str(scenario_id) / f"step_{step_number}"


async def save_artifact(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    step_id: uuid.UUID,
    step_number: int,
    filename: str,
    data: bytes,
    artifact_type: str,
    content_type: str | None = None,
) -> Artifact:
    """Save artifact bytes to volume and create DB record.

    Deactivates any existing current artifact of the same type for this step
    before inserting the new one, preventing duplicate current rows.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(B) where B is the number of artifact bytes

    Args:
        db: Async database session.
        scenario_id: Parent scenario UUID.
        step_id: Associated step UUID.
        step_number: Step number (1-6) for filesystem layout.
        filename: Name of the file to write.
        data: Raw bytes to persist.
        artifact_type: Classification label (e.g. ``"parquet"``, ``"plot_png"``).
        content_type: Optional MIME type.

    Returns:
        The created Artifact model instance (flushed, not yet committed).
    """
    # Store relative path in DB (portable across volume mounts). Computed
    # before the dedup query so we can key the deactivation by file_path —
    # multiple files of the same artifact_type (e.g. two parquets in step 5)
    # must coexist as current rows; only the previous version of the SAME
    # file should be deactivated.
    relative_path: str = f"{scenario_id}/step_{step_number}/{filename}"

    # Deactivate previous current artifact of this exact file for this step.
    await db.execute(
        update(Artifact)
        .where(
            Artifact.step_id == step_id,
            Artifact.file_path == relative_path,
            Artifact.is_current == True,  # noqa: E712
        )
        .values(is_current=False)
    )

    # Write to filesystem
    artifact_dir: Path = _artifact_dir(scenario_id, step_number)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    file_path: Path = artifact_dir / filename
    file_path.write_bytes(data)

    # Compute integrity hash
    sha256: str = hashlib.sha256(data).hexdigest()

    artifact = Artifact(
        scenario_id=scenario_id,
        step_id=step_id,
        artifact_type=artifact_type,
        file_path=relative_path,
        content_type=content_type,
        size_bytes=len(data),
        sha256=sha256,
    )
    db.add(artifact)
    await db.flush()
    return artifact


async def load_artifact(
    db: AsyncSession,
    artifact_id: uuid.UUID,
) -> tuple[Artifact, bytes] | None:
    """Load artifact metadata from DB and bytes from volume.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(B) where B is the number of artifact bytes

    Args:
        db: Async database session.
        artifact_id: UUID of the artifact to load.

    Returns:
        Tuple of (Artifact, bytes) or None if not found or file missing.
    """
    stmt = select(Artifact).where(Artifact.id == artifact_id)
    result = await db.execute(stmt)
    artifact: Artifact | None = result.scalar_one_or_none()
    if artifact is None:
        return None

    file_path: Path = Path(_settings.artifacts_path) / artifact.file_path
    if not file_path.exists():
        return None

    return artifact, file_path.read_bytes()


async def load_artifact_by_type(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    step_number: int,
    artifact_type: str,
) -> tuple[Artifact, bytes] | None:
    """Load the current artifact of a given type for a step.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(B) where B is the number of artifact bytes

    Args:
        db: Async database session.
        scenario_id: Parent scenario UUID.
        step_number: Step number to look up.
        artifact_type: Classification label to filter on.

    Returns:
        Tuple of (Artifact, bytes) or None if not found or file missing.
    """
    from app.models.scenario_step import ScenarioStep

    step_stmt = select(ScenarioStep).where(
        ScenarioStep.scenario_id == scenario_id,
        ScenarioStep.step_number == step_number,
    )
    step_result = await db.execute(step_stmt)
    step = step_result.scalar_one_or_none()
    if step is None:
        return None

    stmt = (
        select(Artifact)
        .where(
            Artifact.scenario_id == scenario_id,
            Artifact.step_id == step.id,
            Artifact.artifact_type == artifact_type,
            Artifact.is_current == True,  # noqa: E712
        )
        .order_by(Artifact.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    artifact: Artifact | None = result.scalar_one_or_none()
    if artifact is None:
        return None

    file_path: Path = Path(_settings.artifacts_path) / artifact.file_path
    if not file_path.exists():
        return None

    return artifact, file_path.read_bytes()


async def load_all_current_artifacts(
    db: AsyncSession,
    scenario_id: uuid.UUID,
) -> list[tuple[Artifact, int, bytes]]:
    """Load every current artifact for a scenario, joined with its step number.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N * B) where N is artifact count and B avg bytes
    """
    from app.models.scenario_step import ScenarioStep

    stmt = (
        select(Artifact, ScenarioStep.step_number)
        .join(ScenarioStep, Artifact.step_id == ScenarioStep.id)
        .where(
            Artifact.scenario_id == scenario_id,
            Artifact.is_current == True,  # noqa: E712
        )
        .order_by(ScenarioStep.step_number.asc(), Artifact.created_at.asc())
    )
    result = await db.execute(stmt)
    base_path: Path = Path(_settings.artifacts_path)
    out: list[tuple[Artifact, int, bytes]] = []
    for artifact, step_number in result.all():
        file_path: Path = base_path / artifact.file_path
        if not file_path.exists():
            continue
        out.append((artifact, int(step_number), file_path.read_bytes()))
    return out


async def invalidate_artifacts(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    from_step: int,
) -> int:
    """Mark artifacts from steps after *from_step* as not current.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) where N is the number of invalidated artifacts

    When a user re-runs or edits a step, all downstream artifacts become
    stale. This function sets ``is_current = False`` on those artifacts
    so they are no longer served as the latest version.

    Args:
        db: Async database session.
        scenario_id: Parent scenario UUID.
        from_step: Step number threshold; artifacts for steps **greater
            than** this value are invalidated.

    Returns:
        The number of artifacts invalidated.
    """
    from app.models.scenario_step import ScenarioStep

    # Get step IDs for steps after from_step
    stmt = select(ScenarioStep.id).where(
        ScenarioStep.scenario_id == scenario_id,
        ScenarioStep.step_number > from_step,
    )
    result = await db.execute(stmt)
    step_ids: list[uuid.UUID] = [row[0] for row in result.all()]

    if not step_ids:
        return 0

    upd = (
        update(Artifact)
        .where(
            Artifact.step_id.in_(step_ids),
            Artifact.is_current == True,  # noqa: E712
        )
        .values(is_current=False)
    )
    upd_result = await db.execute(upd)
    await db.flush()
    return upd_result.rowcount  # type: ignore[return-value]
