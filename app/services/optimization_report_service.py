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


async def load_mesh_dataframe(
    db: AsyncSession, run_id: uuid.UUID
) -> pd.DataFrame:
    """Load completed OptimizationCases for a run as a flat DataFrame.

    Tolerates both pruned and unpruned result_summary shapes by extracting
    the four contributions defensively. Time-series arrays in unpruned JSON
    are ignored (no harm done — we just don't read them).

    OptimizationCase has no created_at column (uses UUIDPrimaryKeyMixin without
    TimestampMixin), so ordering falls back to id (UUID v4, monotonically
    inserted for practical purposes within a single run).

    Cyclomatic complexity: 4
    Algorithmic complexity: O(N) where N = completed cases (≤308 default mesh)
    """
    stmt = (
        select(OptimizationCase)
        .where(OptimizationCase.run_id == run_id)
        .where(OptimizationCase.status == "completed")
        .order_by(
            OptimizationCase.created_at.asc()  # type: ignore[attr-defined]
            if hasattr(OptimizationCase, "created_at")
            else OptimizationCase.id
        )
    )
    rows = (await db.execute(stmt)).scalars().all()
    if not rows:
        return pd.DataFrame()

    records: list[dict[str, Any]] = []
    for case in rows:
        rs: dict[str, Any] = case.result_summary or {}
        contrib: dict[str, Any] = rs.get("contributions") or {}
        # All scalars from result_summary survive the new prune (drop-lists-only).
        # Mirror the refcode scenarios_compilation.csv column set so the
        # exported mesh CSV is directly comparable against the reference.
        records.append({
            # Identity
            "case_id": str(case.id),
            "status": case.status,
            # Cell design (stage 2 inputs)
            "catalyst_name": rs.get("catalyst_name"),
            "membrane_name": case.membrane_name,
            "membrane_thickness_um": rs.get("membrane_thickness_um"),
            "catalyst_loading_mg_per_cm2": rs.get("initial_loading_mg_per_cm2"),
            "operating_temperature_C": rs.get("operating_temperature_C"),
            "cathode_pressure_bar": float(case.cathode_pressure_bar),
            "plant_pressure_target_bar": rs.get("plant_pressure_target_bar"),
            "add_recombination_catalyst": rs.get("add_recombination_catalyst"),
            # Plant geometry (stage 3)
            "electrode_area_cm2": rs.get("electrode_area_cm2"),
            "n_cells_per_stack": rs.get("n_cells_per_stack"),
            "n_stacks_per_train": int(case.n_stacks_per_train),
            "n_trains": int(case.n_trains),
            "n_total_stacks": int(case.n_stacks_per_train) * int(case.n_trains),
            "catalyst_total_g": rs.get("catalyst_total_g"),
            # Power profile (stage 1)
            "max_power_kw": rs.get("max_power_kw"),
            "capacity_factor": rs.get("capacity_factor"),
            # BOL operating point (stage 3)
            "BOL_yearly_hydrogen_production_kg": rs.get("BOL_yearly_hydrogen_production_kg"),
            # Stack lifetime & degradation (stage 5)
            "eol_hours": rs.get("eol_hours"),
            "eol_lifetime_years": rs.get("eol_lifetime_years"),
            "eol_efficiency_kwh_per_kg": rs.get("eol_efficiency_kwh_per_kg"),
            "eol_final_hfr": rs.get("eol_final_hfr"),
            "eol_membrane_thickness_um": rs.get("eol_membrane_thickness_um"),
            "eol_remaining_loading": rs.get("eol_remaining_loading"),
            "voltage_drift_uvh": rs.get("voltage_drift_uvh"),
            "first_year_h2_production_kg": rs.get("first_year_h2_production_kg"),
            "h2_production_yearly_drop_kg": rs.get("h2_production_yearly_drop_kg"),
            "first_year_water_consumption_ton": rs.get("first_year_water_consumption_ton"),
            "n_shutdowns": rs.get("n_shutdowns"),
            # CAPEX breakdown (stage 4)
            "BOP_cost_USD": rs.get("BOP_cost_USD"),
            "electrolyzer_total_capex_USD": rs.get("electrolyzer_total_capex_USD"),
            "installed_capex_per_kW_USD": rs.get("installed_capex_per_kW_USD"),
            "MEA_upfront_per_cm2_USD": rs.get("MEA_upfront_per_cm2_USD"),
            "MEA_upfront_in_plant_USD": rs.get("MEA_upfront_in_plant_USD"),
            "MEA_replacement_per_cm2_USD": rs.get("MEA_replacement_per_cm2_USD"),
            "MEA_replacement_total_USD": rs.get("MEA_replacement_total_USD"),
            "om_per_kW_USD_per_year": rs.get("om_per_kW_USD_per_year"),
            "om_total_USD_per_year": rs.get("om_total_USD_per_year"),
            # LCOH contributions (stage 5)
            "electricity_LCOH_contribution": contrib.get("electricity_LCOH_contribution"),
            "capex_LCOH_contribution": contrib.get("CAPEX_LCOH_contribution"),
            "replacement_LCOH_contribution": contrib.get("stackreposition_LCOH_contribution"),
            "om_LCOH_contribution": contrib.get("OandM_LCOH_contribution"),
            "lcoh_usd_per_kg": float(case.lcoh_usd_per_kg) if case.lcoh_usd_per_kg is not None else None,
            "nav_musd": float(case.nav_musd) if case.nav_musd is not None else None,
            "selling_price_hydrogen_USD_per_kg": rs.get("selling_price_hydrogen_USD_per_kg"),
            # Project parameters (stage 5 inputs)
            "electrolyzer_lifetime_years": rs.get("electrolyzer_lifetime_years"),
            "discount_rate": rs.get("discount_rate"),
        })
    return pd.DataFrame.from_records(records)


_OBJECTIVE_LABELS: dict[str, str] = {
    "min_lcoh": "minimum LCOH",
    "max_nav": "maximum NAV",
}


def select_top_n(
    mesh_df: pd.DataFrame, n: int, objective: str
) -> pd.DataFrame:
    """Return top-N cases ranked by the objective.

    NaN values for the ranking column are excluded before sorting.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N log N) sort
    """
    if mesh_df.empty:
        return mesh_df
    if objective == "max_nav":
        col, ascending = "nav_musd", False
    else:
        col, ascending = "lcoh_usd_per_kg", True
    filtered = mesh_df.dropna(subset=[col])
    return filtered.sort_values(by=col, ascending=ascending).head(n).reset_index(drop=True)


async def _load_membrane_thickness_map(
    db: AsyncSession, membrane_names: list[str]
) -> dict[str, float]:
    """Lookup thickness (μm) for each membrane name from the catalog.

    The Membrane model stores `initial_thickness_cm`; we convert to μm by
    multiplying by 10 000 (1 cm = 10 000 μm).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(M) — one query for M distinct membrane names
    """
    if not membrane_names:
        return {}
    from app.models.membrane import Membrane  # local import to avoid circular
    stmt = select(Membrane.name, Membrane.initial_thickness_cm).where(
        Membrane.name.in_(membrane_names)
    )
    rows = (await db.execute(stmt)).all()
    return {
        name: float(thickness_cm) * 10_000
        for name, thickness_cm in rows
        if thickness_cm is not None
    }


async def build_report_context(
    db: AsyncSession, scenario_id: uuid.UUID
) -> OptimizationReportContext | None:
    """Single entry point for all three surfaces.

    Returns None if scenario is not promoted by any completed OptimizationRun.
    Returns a context with is_legacy=True if the promoting run exists but has
    zero completed OptimizationCase rows (pre-fix historical runs).

    Cyclomatic complexity: 4
    Algorithmic complexity: O(N) — N = completed cases of the promoting run
    """
    run = await get_promoting_run(db, scenario_id)
    if run is None:
        return None

    mesh_df = await load_mesh_dataframe(db, run.id)
    objective = run.objective or "min_lcoh"
    objective_label = _OBJECTIVE_LABELS.get(objective, objective)

    if mesh_df.empty:
        return OptimizationReportContext(
            run=run, mesh_df=mesh_df, top_n=mesh_df,
            objective=objective, objective_label=objective_label,
            best_case_id=run.best_case_id,
            is_legacy=True, membrane_thickness_map={},
        )

    top_n = select_top_n(mesh_df, n=5, objective=objective)
    membranes: list[str] = sorted(mesh_df["membrane_name"].dropna().unique().tolist())
    thickness_map = await _load_membrane_thickness_map(db, membranes)

    mesh_df = mesh_df.assign(
        membrane_thickness_um=mesh_df["membrane_name"].map(thickness_map)
    )
    top_n = top_n.assign(
        membrane_thickness_um=top_n["membrane_name"].map(thickness_map)
    )

    return OptimizationReportContext(
        run=run, mesh_df=mesh_df, top_n=top_n,
        objective=objective, objective_label=objective_label,
        best_case_id=run.best_case_id,
        is_legacy=False, membrane_thickness_map=thickness_map,
    )
