"""Single-row consolidated KPI table for one scenario.

Mirrors the refcode `scenario_compilation_data.csv` output (a 1-row × ~42-col
flat table of every relevant scalar across stages 1-5). The refcode writes
this from `stage_6_results_storage`; this service rebuilds the same view
from already-stored `scenario_step.output_summary` rows so the export ZIP
can ship it without re-running the engine.

Cyclomatic complexity: build_compilation_row = 4
Algorithmic complexity: O(1) — fixed key set
"""
from __future__ import annotations

import uuid
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep


async def _load_step_summaries(
    db: AsyncSession, scenario_id: uuid.UUID
) -> dict[int, dict[str, Any]]:
    """Return {step_number: output_summary} for every step of the scenario.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(S) — S = number of steps (≤6)
    """
    rows = (
        await db.execute(
            select(ScenarioStep).where(ScenarioStep.scenario_id == scenario_id)
        )
    ).scalars().all()
    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        if r.output_summary is not None:
            out[int(r.step_number)] = r.output_summary
    return out


async def _load_step_inputs(
    db: AsyncSession, scenario_id: uuid.UUID
) -> dict[int, dict[str, Any]]:
    """Return {step_number: input_snapshot} for every step of the scenario.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(S)
    """
    rows = (
        await db.execute(
            select(ScenarioStep).where(ScenarioStep.scenario_id == scenario_id)
        )
    ).scalars().all()
    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        if r.input_snapshot is not None:
            out[int(r.step_number)] = r.input_snapshot
    return out


async def build_compilation_row(
    db: AsyncSession, scenario: Scenario
) -> dict[str, Any]:
    """Build the single-row consolidated KPI dict for a finished scenario.

    Reads each step's stored `output_summary` (JSONB) and flattens the
    KPIs the refcode's `scenario_compilation_data.csv` reports. Falls back
    to step input snapshots when a KPI isn't in the output summary (e.g.
    catalyst name, which is an input, not a computed output).

    Cyclomatic complexity: 4
    Algorithmic complexity: O(1) — fixed key set
    """
    step_summaries = await _load_step_summaries(db, scenario.id)
    step_inputs = await _load_step_inputs(db, scenario.id)

    s1 = step_summaries.get(1, {})
    s2 = step_summaries.get(2, {})
    s3 = step_summaries.get(3, {})
    s4 = step_summaries.get(4, {})
    s5 = step_summaries.get(5, {})
    in2 = step_inputs.get(2, {})
    in3 = step_inputs.get(3, {})
    in5 = step_inputs.get(5, {})

    contributions = s5.get("contributions") or {}

    # Stage 5 output_summary post-Fix-2 includes pipeline_kpis (flattened
    # upstream stage 1-4 KPIs). For older scenarios that ran before that
    # change, fall back to reading from individual step summaries / inputs.
    def pick(key: str, *fallbacks: Any) -> Any:
        if key in s5 and s5.get(key) is not None:
            return s5[key]
        for fb in fallbacks:
            if fb is not None:
                return fb
        return None

    row: dict[str, Any] = {
        # Identity
        "scenario_id": str(scenario.id),
        "scenario_name": scenario.name or "",
        "session_id": str(scenario.session_id) if scenario.session_id else "",
        # Cell design (stage 2)
        "catalyst_name": pick("catalyst_name", s2.get("catalyst_name"), in2.get("catalyst_name")),
        "membrane_name": pick("membrane_name", s2.get("membrane_name"), in2.get("membrane_name")),
        "membrane_thickness_um": pick(
            "membrane_thickness_um",
            (s2.get("membrane_thickness_cm") or 0) * 10_000 if s2.get("membrane_thickness_cm") else None,
        ),
        "catalyst_loading_mg_per_cm2": pick(
            "initial_loading_mg_per_cm2",
            s2.get("catalyst_loading_mg_per_cm2"),
            in2.get("initial_loading_mg_per_cm2"),
        ),
        "operating_temperature_C": pick(
            "operating_temperature_C", in2.get("operating_temperature_C")
        ),
        "cathode_pressure_bar": pick(
            "cathode_pressure_bar", in2.get("cathode_pressure_bar")
        ),
        "add_recombination_catalyst": pick(
            "add_recombination_catalyst", in2.get("add_recombination_catalyst")
        ),
        # Plant geometry (stage 3)
        "electrode_area_cm2": pick("electrode_area_cm2", in3.get("electrode_area_cm2")),
        "n_cells_per_stack": pick("n_cells_per_stack", in3.get("n_cells_per_stack")),
        "n_stacks_per_train": pick("n_stacks_per_train", in3.get("n_stacks_per_train")),
        "n_trains": pick("n_trains", in3.get("n_trains")),
        "n_total_stacks": s5.get("n_total_stacks"),
        "plant_pressure_target_bar": pick(
            "plant_pressure_target_bar", in3.get("plant_pressure_target_bar")
        ),
        "catalyst_total_g": s5.get("catalyst_total_g"),
        # Power profile (stage 1)
        "max_power_kw": pick("max_power_kw", s1.get("max_power_kw")),
        "capacity_factor": s5.get("capacity_factor"),
        "representative_length_h": pick(
            "representative_length_h", s1.get("representative_length_h")
        ),
        # BOL operating point (stage 3)
        "BOL_yearly_hydrogen_production_kg": pick(
            "BOL_yearly_hydrogen_production_kg",
            s3.get("BOL_yearly_hydrogen_production"),
        ),
        # Stack lifetime & degradation (stage 5)
        "eol_hours": s5.get("eol_hours"),
        "eol_lifetime_years": s5.get("eol_lifetime_years"),
        "eol_efficiency_kwh_per_kg": s5.get("eol_efficiency_kwh_per_kg"),
        "eol_final_hfr": s5.get("eol_final_hfr"),
        "eol_membrane_thickness_um": s5.get("eol_membrane_thickness_um"),
        "eol_remaining_loading": s5.get("eol_remaining_loading"),
        "voltage_drift_uvh": s5.get("voltage_drift_uvh"),
        "first_year_h2_production_kg": s5.get("first_year_h2_production_kg"),
        "h2_production_yearly_drop_kg": s5.get("h2_production_yearly_drop_kg"),
        "first_year_water_consumption_ton": s5.get("first_year_water_consumption_ton"),
        "n_shutdowns": s5.get("n_shutdowns"),
        # CAPEX breakdown (stage 4)
        "BOP_cost_USD": pick(
            "BOP_cost_USD",
            (s4.get("BOP_cost_reference") or {}).get("Plant_system_cost"),
        ),
        "electrolyzer_total_capex_USD": pick(
            "electrolyzer_total_capex_USD",
            s4.get("Electrolyzer_total_CAPEX_USD"),
            (s4.get("Plant_installed_cost") or {}).get("Electrolyzer_total_capex"),
        ),
        "installed_capex_per_kW_USD": pick(
            "installed_capex_per_kW_USD",
            s4.get("Installed_CAPEX_per_kW_USD"),
            (s4.get("Plant_installed_cost") or {}).get("Installed_Electrolyzer_CAPEX_cost_kW"),
        ),
        "MEA_upfront_per_cm2_USD": pick(
            "MEA_upfront_per_cm2_USD", s4.get("MEA_upfront_per_cm2"),
        ),
        "MEA_upfront_in_plant_USD": pick(
            "MEA_upfront_in_plant_USD", s4.get("MEA_upfront_plant"),
        ),
        "MEA_replacement_per_cm2_USD": pick(
            "MEA_replacement_per_cm2_USD", s4.get("MEA_replacement_per_cm2"),
        ),
        "MEA_replacement_total_USD": pick(
            "MEA_replacement_total_USD", s4.get("MEA_replacement_plant"),
        ),
        "om_per_kW_USD_per_year": s5.get("om_per_kW_USD_per_year"),
        "om_total_USD_per_year": pick(
            "om_total_USD_per_year", s4.get("O_and_M_cost_per_year_USD"),
        ),
        # LCOH contributions (stage 5)
        "electricity_LCOH_contribution": contributions.get("electricity_LCOH_contribution"),
        "capex_LCOH_contribution": contributions.get("CAPEX_LCOH_contribution"),
        "replacement_LCOH_contribution": contributions.get("stackreposition_LCOH_contribution"),
        "om_LCOH_contribution": contributions.get("OandM_LCOH_contribution"),
        "lcoh_usd_per_kg": s5.get("lcoh_usd_per_kg"),
        "nav_musd": s5.get("net_actual_value_musd"),
        "selling_price_hydrogen_USD_per_kg": pick(
            "selling_price_hydrogen_USD_per_kg",
            in5.get("selling_price_hydrogen_USD_per_kg"),
        ),
        # Project parameters (stage 5 inputs)
        "electrolyzer_lifetime_years": pick(
            "electrolyzer_lifetime_years", in5.get("electrolyzer_lifetime_years"),
        ),
        "discount_rate": pick("discount_rate", in5.get("discount_rate")),
        "efficiency_degradation_percentage_of_EOL": pick(
            "efficiency_degradation_percentage_of_EOL",
            in5.get("efficiency_degradation_percentage_of_EOL"),
        ),
        "stack_replacement_downtime_h": pick(
            "stack_replacement_downtime_h",
            in5.get("stack_replacement_downtime_h"),
        ),
    }
    return row


async def build_compilation_csv_bytes(
    db: AsyncSession, scenario: Scenario
) -> bytes:
    """Return the scenario_compilation.csv content as bytes (UTF-8).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    row = await build_compilation_row(db, scenario)
    df = pd.DataFrame([row])
    return df.to_csv(index=False).encode("utf-8")
