"""Optimization report context builder.

Single source of truth for: "is this scenario optimized?", "what mesh
points belong to its promoting run?", "what is the top-N comparison?"

Consumed by:
- app/routers/wizard.py: step 6 view, PNG endpoint, mesh CSV endpoint, CSV ZIP builder
- app/services/pdf_service.py: PDF builder injects the context for the
  Optimization Report section

Cyclomatic complexity: per-function documented
Algorithmic complexity: per-function documented
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

import pandas as pd
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.optimization_run import OptimizationCase, OptimizationRun

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OptimizationReportContext:
    """Frozen snapshot of everything the three surfaces need to render the report."""

    run: OptimizationRun
    mesh_df: pd.DataFrame
    top_n: pd.DataFrame
    objective: str
    objective_label: str
    best_case_id: uuid.UUID | None
    is_legacy: bool
    membrane_thickness_map: dict[str, float]


async def get_promoting_run(
    db: AsyncSession, scenario_id: uuid.UUID
) -> OptimizationRun | None:
    """Return the OptimizationRun that promoted this scenario, or None.

    Defensive against multiple matching rows: takes the most recent and
    emits a warning. Only considers status='completed'.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(log N) with ix_opt_runs_promoted_completed
    """
    stmt = (
        select(OptimizationRun)
        .where(OptimizationRun.promoted_scenario_id == scenario_id)
        .where(OptimizationRun.status == "completed")
        .order_by(desc(OptimizationRun.completed_at))
        .limit(2)
    )
    rows = (await db.execute(stmt)).scalars().all()
    if len(rows) > 1:
        logger.warning(
            "Multiple completed OptimizationRuns promote scenario %s; using most recent",
            scenario_id,
        )
    return rows[0] if rows else None
