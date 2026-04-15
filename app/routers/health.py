"""Health and status endpoints for the optimization subsystem.

GET /health/optimization — returns a JSON snapshot of optimization activity.

Cyclomatic complexity: optimization_health=1
Algorithmic complexity: O(1) (3 scalar aggregate queries)
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models.optimization_run import OptimizationCase, OptimizationRun
from app.services import metrics_service

router = APIRouter(tags=["health"])


@router.get("/health/optimization")
async def optimization_health(
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Return a JSON snapshot of current optimization subsystem activity.

    Queries three scalar aggregates from the DB and combines them with
    in-memory config/metrics to produce a lightweight status payload suitable
    for monitoring consumers.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1) — 3 scalar aggregate queries
    """
    active_statuses = ("pending", "running", "finalizing")
    one_hour_ago = datetime.now(tz=timezone.utc) - timedelta(hours=1)

    # 1. Active runs: any run in an in-progress state
    active_runs_result = await db.execute(
        select(func.count())
        .select_from(OptimizationRun)
        .where(OptimizationRun.status.in_(active_statuses))
    )
    active_runs: int = active_runs_result.scalar() or 0

    # 2. Pending cases: cases not yet dispatched to a worker
    pending_cases_result = await db.execute(
        select(func.count())
        .select_from(OptimizationCase)
        .where(OptimizationCase.status == "pending")
    )
    pending_cases: int = pending_cases_result.scalar() or 0

    # 3. Failed runs in the last hour
    failed_runs_result = await db.execute(
        select(func.count())
        .select_from(OptimizationRun)
        .where(
            OptimizationRun.status == "failed",
            OptimizationRun.completed_at >= one_hour_ago,
        )
    )
    failed_runs_last_hour: int = failed_runs_result.scalar() or 0

    avg_case_seconds: float = metrics_service.get_avg_case_seconds()
    worker_concurrency: int = get_settings().worker_concurrency

    return JSONResponse(
        content={
            "active_runs": active_runs,
            "pending_cases": pending_cases,
            "failed_runs_last_hour": failed_runs_last_hour,
            "avg_case_seconds": avg_case_seconds,
            "worker_concurrency": worker_concurrency,
        }
    )
