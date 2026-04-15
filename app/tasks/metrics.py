"""Celery Beat periodic task: recompute avg_case_seconds from actual run history.

Runs hourly via beat schedule. Computes P50 of started_at→completed_at
durations for OptimizationCase rows completed in the last 7 days.
Writes (or updates) the 'avg_case_seconds' row in system_metrics.

Cyclomatic complexity: recompute_avg_case_seconds=4
Algorithmic complexity: O(1) (single aggregate query)
"""
from __future__ import annotations

import logging

from sqlalchemy import text

from app.tasks._sync_db import _get_sync_session
from app.worker import celery_app

logger = logging.getLogger(__name__)

_P50_QUERY = text("""
    SELECT EXTRACT(EPOCH FROM
      percentile_cont(0.5) WITHIN GROUP (ORDER BY (completed_at - started_at))
    )::float AS p50_seconds
    FROM optimization_cases
    WHERE status = 'completed'
      AND completed_at IS NOT NULL
      AND started_at IS NOT NULL
      AND completed_at >= NOW() - INTERVAL '7 days'
""")

_UPSERT_QUERY = text("""
    INSERT INTO system_metrics (key, value, computed_at)
    VALUES ('avg_case_seconds', :p50, NOW())
    ON CONFLICT (key)
    DO UPDATE SET value = EXCLUDED.value, computed_at = EXCLUDED.computed_at
""")


@celery_app.task(name="recompute_avg_case_seconds")
def recompute_avg_case_seconds() -> None:
    """Compute P50 of recent case durations and persist to system_metrics.

    Queries completed optimization cases from the last 7 days, computes
    the median (P50) duration via PostgreSQL percentile_cont, and upserts
    the result into the system_metrics table under the key 'avg_case_seconds'.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(1)
    """
    db = _get_sync_session()
    try:
        row = db.execute(_P50_QUERY).fetchone()
        p50: float | None = row.p50_seconds if row is not None else None

        if p50 is None:
            logger.info(
                "recompute_avg_case_seconds: no completed cases in the last 7 days — skipping"
            )
            return

        if p50 <= 0:
            logger.warning(
                "recompute_avg_case_seconds: P50 value %.4f is non-positive — "
                "skipping write (malformed data guard)",
                p50,
            )
            return

        db.execute(_UPSERT_QUERY, {"p50": p50})
        db.commit()
        logger.info("Recomputed avg_case_seconds: %.2f s (P50, last 7 days)", p50)
    except Exception:
        logger.exception("recompute_avg_case_seconds: unhandled exception — skipping write")
        db.rollback()
    finally:
        db.close()
