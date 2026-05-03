"""Tests for stage 3 yearly profile handling (Bug 1A).

The reference engine (modules/stage_3_plant_design.py:56-86) handles two
modes for the 24-hour Beginning-of-Life (BOL) simulation:

  - representative_length_h == 24:        simulate operation_data[0..23] directly.
  - representative_length_h == 24*365:    group operation_data by hour-of-day,
                                          AVERAGE power AND price across all
                                          365 days, then simulate the resulting
                                          24-tuple sequence.

The app's stage 3 (app/engine/stages/stage3_plant_design.py) skipped the
yearly branch and naively used operation_data[0..23] for both cases, meaning
yearly profiles were simulated using only January-1 data — physically wrong
and the cause of zero/near-zero electricity cost in BOL when Jan-1 hours
happen to coincide with low PV output.

This test suite enforces:
  1. The yearly averaging branch exists in stage3_plant_design.run.
  2. Functionally, BOL output for a yearly profile differs from
     operation_data[0..23] (so the bug fix is actually reflected in numbers).

Cyclomatic complexity: each test = 1
Algorithmic complexity: as noted per test
"""
from __future__ import annotations

import inspect

import app.engine.stages.stage3_plant_design as stage3_module


def test_bug_1a_stage3_handles_yearly_representative_length() -> None:
    """Bug 1A (structural): stage3 module must contain handling for
    representative_length_h == 24*365 (yearly profile averaging).

    Inspects the entire module source rather than just `run()` because the
    yearly-handling logic may live in a helper function.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    source = inspect.getsource(stage3_module)
    assert "representative_length_h" in source, (
        "BUG 1A: stage3 module does not reference representative_length_h. "
        "It must branch on this value to support yearly profiles."
    )
    has_yearly_constant = ("24*365" in source) or ("24 * 365" in source) or ("8760" in source)
    assert has_yearly_constant, (
        "BUG 1A: stage3 module does not contain the yearly-profile constant "
        "(24*365 or 8760). The yearly averaging branch is missing."
    )


def test_bug_1a_stage3_groupby_for_yearly_average() -> None:
    """Bug 1A (structural): stage3 module yearly branch must average
    operation_data across days.

    Reference uses pandas groupby + mean. App may use either pandas groupby+mean
    or numpy reshape+mean (mathematically equivalent).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    source = inspect.getsource(stage3_module)
    has_groupby = "groupby" in source and "mean" in source
    has_reshape_mean = "reshape" in source and "mean" in source
    assert has_groupby or has_reshape_mean, (
        "BUG 1A: stage3 module yearly branch must average operation_data across days. "
        "Use either pandas groupby+mean or numpy reshape+mean. Source contains: "
        f"groupby={('groupby' in source)}, reshape={('reshape' in source)}, "
        f"mean={('mean' in source)}."
    )


def test_bug_1a_yearly_simulation_produces_different_result_than_first_24h() -> None:
    """Bug 1A (functional): for a yearly profile where Jan-1 PV is low,
    the new yearly-averaged simulation must produce greater BOL energy
    consumption than the buggy "first 24 hours" approach.

    Construct a synthetic yearly operation_data where:
      - Jan-1 (hours 0-23) has zero power for ALL 24 hours.
      - Other days have nonzero power.

    With the bug: BOL accumulated cost = 0 (Jan-1 only).
    With the fix: BOL accumulated cost > 0 (averaged across the year).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(H) where H = 8760

    Note: This test exercises the public app stage 3 with a minimal
    plant_obj created via the full pipeline. We use Generated profile
    via stage 1 to obtain a valid s2 result (cheaper than CSV upload).
    """
    import os

    from app.engine.stages._engine_imports import setup_engine_path
    from app.engine.stages.stage1_power_profile import run as s1_run
    from app.engine.stages.stage2_cell_design import run as s2_run
    from app.engine.stages.stage3_plant_design import run as s3_run

    setup_engine_path()
    data_path = os.environ.get("LCOH_ENGINE_DATA_PATH", "/app/engine_data")

    # Build a synthetic yearly profile: Jan-1 zero, rest of year nonzero.
    # We do this by post-processing s1's operation_data after running with
    # a CSV that has 8760 hours.
    s1 = s1_run({
        "used_power_profile": "Generated",
        "power_profile_type": "Constant",
        "plant_design_capacity_kw": 1000.0,
        "electricity_price_usd_kwh": 0.05,
        "generated_capacity_factor": 0.5,  # required, but ignored for Constant
    })
    # Generated path always produces 24 hours, not yearly. We synthesize yearly:
    daily_data = list(s1["operation_data"])
    yearly_data: list[tuple] = []
    for day_idx in range(365):
        for hour in range(24):
            ot = daily_data[hour]
            # ot = (Operation time (h), Time of the day (h), month, Power, Price)
            new_op_time = day_idx * 24 + hour
            new_month = -1
            if day_idx == 0:
                # Force Jan-1 power and price to zero (simulate the bug trigger)
                yearly_data.append((float(new_op_time), float(hour), new_month, 0.0, 0.0))
            else:
                yearly_data.append((float(new_op_time), float(hour), new_month, ot[3], ot[4]))

    yearly_s1 = {
        **s1,
        "representative_length_h": 24 * 365,
        "operation_data": yearly_data,
    }

    s2 = s2_run("/app/base_refcode", {
        "operating_temperature_C": 80,
        "membrane_name": "Gore 80",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": 2,
        "cathode_pressure_bar": 30,
        "add_recombination_catalyst": "Yes",
    })

    s3 = s3_run(
        {"electrode_area_cm2": 1000, "n_cells_per_stack": 80,
         "n_stacks_per_train": 10, "n_trains": 1, "plant_pressure_target_bar": 100},
        yearly_s1,
        s2["objects"]["electrolysis_cell_obj"],
    )

    accumulated_cost = float(
        s3["accumulated_data"][-1]["Accumulated electricity cost ($USD)"]
    )
    accumulated_energy = float(
        s3["accumulated_data"][-1]["Accumulated energy consumption (kWh)"]
    )

    # If the bug fix is in place, Jan-1's zeros are diluted by averaging across
    # the year, so accumulated cost MUST be > 0.
    assert accumulated_cost > 0, (
        f"BUG 1A: BOL accumulated cost = $0.00 for a yearly profile where only "
        f"Jan-1 has zero power. The fix must average operation_data across the year "
        f"so the simulated 24h day reflects yearly-mean conditions, not Jan-1 only. "
        f"Got accumulated_cost=${accumulated_cost}, accumulated_energy={accumulated_energy} kWh."
    )
