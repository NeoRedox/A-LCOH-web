"""Backfill is_current=True on artifacts that were wrongly deactivated.

Context: until the artifact_service dedup fix (commit pending, 2026-05-19),
`save_artifact` deduplicated by `(step_id, artifact_type)`. When a single
step wrote two files of the same type (e.g. step 5's `modeling_data.parquet`
and `lcoh_yearly.parquet`, both `artifact_type='parquet'`), saving the
second silently deactivated the first. The on-disk bytes survived but the
row had `is_current=False`, so `load_all_current_artifacts` and the user
ZIP omitted the file.

This script identifies orphaned groups — distinct `(scenario_id, step_id,
file_path)` triples where every row has `is_current=False` — and
reactivates the most recent row per group whose file still exists on disk.

Usage (inside container):
    docker exec devel_a_lcoh-lcoh-web-1 python -m scripts.backfill_artifact_is_current          # dry-run
    docker exec devel_a_lcoh-lcoh-web-1 python -m scripts.backfill_artifact_is_current --apply  # write

# Cyclomatic complexity: see per-function annotations
# Algorithmic complexity: see per-function annotations
"""
from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import async_session_factory
from app.models.artifact import Artifact
from app.models.scenario_step import ScenarioStep

# Statuses for which a step's artifacts are considered valid output. If a
# step is in `disabled`, `running`, `failed`, etc., its artifacts may have
# been invalidated by an upstream re-run and must NOT be silently
# reactivated by the backfill.
_VALID_STEP_STATUSES: frozenset[str] = frozenset({"ready_to_commit", "locked"})


async def _orphan_groups(db: AsyncSession) -> list[tuple[uuid.UUID, uuid.UUID, str]]:
    """Find `(scenario_id, step_id, file_path)` groups with no current row,
    restricted to steps whose status indicates valid output (so re-runs that
    legitimately invalidated downstream artifacts are not reactivated).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is the number of artifact rows
    """
    stmt = (
        select(Artifact.scenario_id, Artifact.step_id, Artifact.file_path)
        .join(ScenarioStep, ScenarioStep.id == Artifact.step_id)
        .where(
            Artifact.step_id.isnot(None),
            ScenarioStep.status.in_(_VALID_STEP_STATUSES),
        )
        .group_by(Artifact.scenario_id, Artifact.step_id, Artifact.file_path)
        .having(~func.bool_or(Artifact.is_current))
    )
    result = await db.execute(stmt)
    return [(r[0], r[1], r[2]) for r in result.all()]


async def _latest_in_group(
    db: AsyncSession,
    scenario_id: uuid.UUID,
    step_id: uuid.UUID,
    file_path: str,
) -> Artifact | None:
    """Return the most recent Artifact row in a `(scenario, step, file)` group.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(K log K) where K is the group size
    """
    stmt = (
        select(Artifact)
        .where(
            Artifact.scenario_id == scenario_id,
            Artifact.step_id == step_id,
            Artifact.file_path == file_path,
        )
        .order_by(Artifact.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def _backfill(dry_run: bool) -> dict[str, Any]:
    """Reactivate the most recent row per orphan group, if file is on disk.

    # Cyclomatic complexity: 5
    # Algorithmic complexity: O(N) where N is the number of orphan groups
    """
    settings = get_settings()
    artifacts_root = Path(settings.artifacts_path)
    reactivated: list[str] = []
    missing_on_disk: list[str] = []
    async with async_session_factory() as db:
        groups = await _orphan_groups(db)
        print(f"Found {len(groups)} orphan groups (no current row).")
        for scenario_id, step_id, file_path in groups:
            disk_path = artifacts_root / file_path
            if not disk_path.exists():
                missing_on_disk.append(file_path)
                continue
            row = await _latest_in_group(db, scenario_id, step_id, file_path)
            if row is None:
                continue
            if dry_run:
                reactivated.append(file_path)
                continue
            await db.execute(
                update(Artifact)
                .where(Artifact.id == row.id)
                .values(is_current=True)
            )
            reactivated.append(file_path)
        if not dry_run:
            await db.commit()
    return {
        "orphan_groups": len(groups),
        "reactivated": reactivated,
        "missing_on_disk": missing_on_disk,
        "dry_run": dry_run,
    }


def main() -> int:
    """Entry point — parses --apply flag and runs the backfill.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N is the number of orphan groups
    """
    apply = "--apply" in sys.argv
    summary = asyncio.run(_backfill(dry_run=not apply))
    mode = "APPLY" if apply else "DRY-RUN"
    print(f"\n=== Backfill summary ({mode}) ===")
    print(f"  Orphan groups detected: {summary['orphan_groups']}")
    print(f"  Reactivated:            {len(summary['reactivated'])}")
    print(f"  Missing on disk:        {len(summary['missing_on_disk'])}")
    if summary["reactivated"]:
        print("\n  Reactivated file_paths:")
        for fp in summary["reactivated"]:
            print(f"    + {fp}")
    if summary["missing_on_disk"]:
        print("\n  Missing on disk (skipped):")
        for fp in summary["missing_on_disk"]:
            print(f"    ! {fp}")
    if not apply:
        print("\n  (Dry-run — re-run with --apply to commit.)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
