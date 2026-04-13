#!/usr/bin/env python
"""Standalone benchmark: runs both engines and prints timing comparison.

Usage:
    python tests/engine/run_benchmark.py

Cyclomatic complexity: main = 3
Algorithmic complexity: O(n) per engine run
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any

# ---------------------------------------------------------------------------
# Reference inputs (same as conftest.py)
# ---------------------------------------------------------------------------
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

REFERENCE_INPUTS: dict[str, Any] = {
    "stage_1_power_profile": {
        "used_power_profile": "Customized",
        "power_profile_path": os.path.join(
            REPO_ROOT, "base_refcode_doNotModify", "sessions", "Designer",
            "Santa_Barbara_PV_3500kW_June.csv",
        ),
    },
    "stage_2_cell_design": {
        "initial_loading_mg_per_cm2": 2,
        "operating_temperature_C": 80,
        "membrane_name": "Gore 80",
        "catalyst_name": "Iridium",
        "add_recombination_catalyst": "Yes",
        "cathode_pressure_bar": 30,
    },
    "stage_3_plant_design": {
        "electrode_area_cm2": 1000,
        "n_cells_per_stack": 80,
        "n_stacks_per_train": 10,
        "n_trains": 1,
        "plant_pressure_target_bar": 100,
    },
    "stage_5_LCOH_scenario": {
        "electrolyzer_lifetime_years": 25,
        "stack_replacement_downtime_h": 48,
        "selling_price_hydrogen_USD_per_kg": 15,
        "discount_rate": 0.08,
        "efficiency_degradation_percentage_of_EOL": 0.1,
    },
}


def _run_timed(variant: str) -> dict[str, float]:
    """Run full pipeline for a variant, timing each stage.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(n) where n is total engine runtime

    Returns dict of stage_name -> elapsed_seconds.
    """
    base_path = os.path.join(REPO_ROOT, variant)
    a_lcoh_path = REPO_ROOT

    original_path = sys.path.copy()
    sys.path.insert(0, base_path)

    try:
        # Clear cached modules
        for k in list(sys.modules.keys()):
            if k.startswith("modules"):
                del sys.modules[k]

        from modules.stage_1_power_profile import stage_1_power_profile
        from modules.stage_2_cell_design import stage_2_cell_design
        from modules.stage_3_plant_design import stage_3_plant_design
        from modules.stage_4_capex import stage_4_capex
        from modules.stage_5_LCOH_scenario import stage_5_LCOH_scenario

        inputs = REFERENCE_INPUTS
        timings: dict[str, float] = {}

        # Stage 1
        t0 = time.perf_counter()
        s1 = stage_1_power_profile(inputs["stage_1_power_profile"])
        timings["Stage 1 (Power Profile)"] = time.perf_counter() - t0

        # Stage 2
        t0 = time.perf_counter()
        s2 = stage_2_cell_design(
            a_lcoh_path,
            inputs["stage_2_cell_design"]["operating_temperature_C"],
            inputs["stage_2_cell_design"]["membrane_name"],
            inputs["stage_2_cell_design"]["catalyst_name"],
            inputs["stage_2_cell_design"]["initial_loading_mg_per_cm2"],
            inputs["stage_2_cell_design"]["cathode_pressure_bar"],
            inputs["stage_2_cell_design"]["add_recombination_catalyst"],
        )
        timings["Stage 2 (Cell Design)"] = time.perf_counter() - t0

        # Stage 3
        t0 = time.perf_counter()
        s3 = stage_3_plant_design(
            inputs["stage_3_plant_design"],
            s1,
            s2["objects"]["electrolysis_cell_obj"],
        )
        timings["Stage 3 (Plant Design)"] = time.perf_counter() - t0

        # Stage 4
        t0 = time.perf_counter()
        s4 = stage_4_capex(a_lcoh_path, s3["plant_operation_obj"], s1["max_power_kw"])
        timings["Stage 4 (CAPEX)"] = time.perf_counter() - t0

        # Stage 5
        s5_inputs = inputs["stage_5_LCOH_scenario"]
        t0 = time.perf_counter()
        s5 = stage_5_LCOH_scenario(
            s3["plant_operation_obj"],
            s3["BOL_yearly_hydrogen_production"],
            s4,
            s1["operation_data"],
            s1["representative_length_h"],
            s5_inputs["electrolyzer_lifetime_years"],
            s5_inputs["stack_replacement_downtime_h"],
            s5_inputs["selling_price_hydrogen_USD_per_kg"],
            s5_inputs["discount_rate"],
            s5_inputs["efficiency_degradation_percentage_of_EOL"],
        )
        timings["Stage 5 (LCOH)"] = time.perf_counter() - t0

        timings["TOTAL"] = sum(timings.values())

        # Extract LCOH for sanity check
        timings["_lcoh"] = s5["LCOH_calculation"]["LCOH ($USD/kg)"]

        return timings

    finally:
        sys.path = original_path


def main() -> None:
    """Run benchmark and print comparison table.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(n)
    """
    print("=" * 78)
    print("  LCOH Engine Benchmark: Original vs Optimized")
    print("=" * 78)

    print("\nRunning ORIGINAL engine (base_refcode_doNotModify)...")
    orig = _run_timed("base_refcode_doNotModify")

    print("Running OPTIMIZED engine (base_refcode)...")
    opt = _run_timed("base_refcode")

    # Print results
    stages = [k for k in orig if not k.startswith("_")]

    print(f"\n{'Stage':<30} {'Original':>12} {'Optimized':>12} {'Speedup':>10}")
    print("-" * 64)

    for stage in stages:
        o = orig[stage]
        n = opt[stage]
        speedup = o / n if n > 0 else float("inf")
        marker = " ***" if speedup > 2.0 else ""
        print(f"{stage:<30} {o:>10.4f}s {n:>10.4f}s {speedup:>8.1f}x{marker}")

    print("-" * 64)
    print(f"\nLCOH Original:  ${orig['_lcoh']}/kg")
    print(f"LCOH Optimized: ${opt['_lcoh']}/kg")
    print(f"Match: {'YES' if abs(orig['_lcoh'] - opt['_lcoh']) < 0.01 else 'NO (MISMATCH!)'}")
    print()


if __name__ == "__main__":
    main()
