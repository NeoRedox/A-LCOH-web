"""Backfill chart_lt_* arrays in scenario_steps.output_summary (step 5).

Re-executes stage 5 of the engine using each scenario's committed inputs,
extracts the fresh output via _extract_step5, and merges *only* the
chart_lt_* keys into the existing output_summary. All scalar KPIs
(LCOH, EOL, contributions, etc.) are preserved bit-for-bit.

Context: scenarios promoted from optimization runs while the Celery worker
was running stale code (pre-commit da7fafd, 2026-05-17) didn't get the
chart_lt_* arrays written to case.result_summary, so the promoted
ScenarioStep.output_summary lacks them and the three "over time" PDF charts
fall back to chart_deg_* (saw-tooth from diurnal profile).

Usage (inside container):
    docker exec devel_a_lcoh-lcoh-web-1 python -m scripts.backfill_chart_lt          # dry-run
    docker exec devel_a_lcoh-lcoh-web-1 python -m scripts.backfill_chart_lt --apply  # write
"""
from __future__ import annotations

import asyncio
import sys
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.config import get_settings
from app.db import async_session_factory
from app.engine.executor import StepExecutor
from app.models.scenario_step import ScenarioStep

_CHART_LT_KEYS: tuple[str, ...] = (
    "chart_lt_hours",
    "chart_lt_cell_voltage",
    "chart_lt_hfr_free_voltage",
    "chart_lt_current_density",
    "chart_lt_h2_production",
    "chart_lt_h2_production_mol",
)


async def _backfill_one(
    db: AsyncSession,
    scenario_id: str,
    executor: StepExecutor,
    dry_run: bool,
) -> dict[str, Any]:
    """Re-extract chart_lt_* for one scenario and merge into output_summary.

    Cyclomatic complexity: 7
    Algorithmic complexity: O(N) where N is the engine timestep count
    """
    steps = (await db.execute(
        select(ScenarioStep).where(ScenarioStep.scenario_id == scenario_id)
    )).scalars().all()
    by_num: dict[int, ScenarioStep] = {s.step_number: s for s in steps}

    step5 = by_num.get(5)
    if step5 is None or not step5.output_summary:
        return {"status": "skipped", "reason": "no step5 output"}
    if "chart_lt_hours" in step5.output_summary:
        return {"status": "skipped", "reason": "already has chart_lt_*"}

    step1 = by_num.get(1)
    if step1 and (step1.input_snapshot or {}).get("used_power_profile") == "Customized":
        return {"status": "skipped", "reason": "customized profile (no CSV bytes available)"}

    inputs_by_step: dict[int, dict[str, Any]] = {}
    for n in (1, 2, 3, 5):
        s = by_num.get(n)
        if s and s.input_snapshot:
            inputs_by_step[n] = dict(s.input_snapshot)

    try:
        result = executor.run_step(5, inputs_by_step)
    except Exception as exc:
        return {"status": "error", "reason": f"engine: {exc!s}"[:200]}

    new_summary = result.output_summary
    missing = [k for k in _CHART_LT_KEYS if k not in new_summary]
    if missing:
        return {"status": "error", "reason": f"engine did not produce: {missing}"}

    merged = dict(step5.output_summary)
    for k in _CHART_LT_KEYS:
        merged[k] = new_summary[k]

    lt_len = len(new_summary["chart_lt_hours"])
    if dry_run:
        return {"status": "would_update", "lt_hours_len": lt_len}

    step5.output_summary = merged
    flag_modified(step5, "output_summary")
    await db.commit()
    return {"status": "updated", "lt_hours_len": lt_len}


async def main(dry_run: bool) -> int:
    """Iterate over all scenarios with step5 missing chart_lt_hours and backfill.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N * S) where N is scenarios needing backfill and
        S is the stage5 cost per scenario (dominated by the degradation loop).
    """
    settings = get_settings()
    executor = StepExecutor(engine_base_path=settings.engine_base_path)

    async with async_session_factory() as db:
        rows = (await db.execute(text("""
            SELECT s.id::text, COALESCE(s.name, '')
            FROM scenarios s
            JOIN scenario_steps ss
              ON ss.scenario_id = s.id AND ss.step_number = 5
            WHERE ss.output_summary IS NOT NULL
              AND NOT (ss.output_summary ? 'chart_lt_hours')
            ORDER BY s.created_at DESC
        """))).all()

        mode = "DRY-RUN" if dry_run else "APPLY"
        print(f"[{mode}] Found {len(rows)} scenarios needing backfill")
        for scenario_id, name in rows:
            result = await _backfill_one(db, scenario_id, executor, dry_run)
            short_name = (name[:45] + "…") if len(name) > 45 else name
            print(f"  {scenario_id} | {short_name:<46} | {result}")

    if dry_run:
        print("\nDry-run complete. Re-run with --apply to write changes.")
    return 0


if __name__ == "__main__":
    is_dry = "--apply" not in sys.argv
    sys.exit(asyncio.run(main(dry_run=is_dry)))
