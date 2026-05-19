"""Engine executor adapter: wraps the scientific LCOH simulation engine.

This module provides the adapter layer between the web application and
the underlying scientific calculation engine. The engine has 6 sequential
steps; running step N requires re-executing steps 1..N internally.

Step 6 is a consolidation step with no engine computation — it aggregates
all prior outputs for PDF generation.

Cyclomatic complexity: StepExecutor.run_step = 8
Algorithmic complexity: O(N) where N is the current step number
"""
from __future__ import annotations

import copy
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from app.core.errors import UserFacingError
from app.engine.input_builder import cast_step_inputs
from app.engine.output_extractor import extract_step_output

# Map internal field names → display labels used in error messages.
# When adding a new required field to `_REQUIRED_FIELDS`, add its label here
# so validation errors stay human-readable. Keep labels in English.
_FIELD_LABELS: dict[str, str] = {
    "used_power_profile": "Power Profile Type",
    "plant_design_capacity_kw": "Plant Design Capacity",
    "electricity_price_usd_kwh": "Electricity Price",
    "operating_temperature_C": "Operating Temperature",
    "membrane_name": "Membrane",
    "catalyst_name": "Catalyst",
    "initial_loading_mg_per_cm2": "Initial Catalyst Loading",
    "cathode_pressure_bar": "Cathode Pressure",
    "electrode_area_cm2": "Electrode Area",
    "n_cells_per_stack": "Cells per Stack",
    "n_stacks_per_train": "Stacks per Train",
    "n_trains": "Number of Trains",
    "plant_pressure_target_bar": "Plant Pressure Target",
    "electrolyzer_lifetime_years": "Electrolyzer Lifetime",
    "selling_price_hydrogen_USD_per_kg": "Hydrogen Selling Price",
    "discount_rate": "Discount Rate",
    "efficiency_degradation_percentage_of_EOL": "EOL Efficiency Degradation Threshold",
}


def _label_for(field_name: str) -> str:
    """Return a UI-safe label for `field_name`, falling back to a humanized form.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(F) where F is len of field_name (str ops)
    """
    return _FIELD_LABELS.get(field_name) or field_name.replace("_", " ").title()

logger = logging.getLogger(__name__)


def _aggregate_pipeline_kpis(
    *,
    inputs: dict[int, dict[str, Any]],
    s1_result: dict[str, Any] | None,
    s2_result: dict[str, Any] | None,
    s3_result: dict[str, Any] | None,
    s4_result: dict[str, Any] | None,
) -> dict[str, Any]:
    """Flatten upstream stage outputs + user inputs into a single KPI dict.

    The keys match the column names used by refcode
    `scenarios_compilation.csv` so the optimization mesh CSV and
    per-scenario `scenario_compilation.csv` are directly comparable
    against the reference output.

    Returns an empty dict if any required upstream result is missing
    (only step 5 calls this — earlier targets never reach here).

    Cyclomatic complexity: 4
    Algorithmic complexity: O(1) — fixed key set
    """
    kpis: dict[str, Any] = {}
    s2_inputs = inputs.get(2, {})
    s3_inputs = inputs.get(3, {})

    if s1_result is not None:
        kpis["max_power_kw"] = s1_result.get("max_power_kw")
        kpis["capacity_factor"] = s1_result.get("capacity_factor")
        kpis["representative_length_h"] = s1_result.get("representative_length_h")

    # Stage 2 inputs (catalyst/membrane choice + cell config)
    kpis["catalyst_name"] = s2_inputs.get("catalyst_name")
    kpis["membrane_name"] = s2_inputs.get("membrane_name")
    kpis["initial_loading_mg_per_cm2"] = s2_inputs.get("initial_loading_mg_per_cm2")
    kpis["operating_temperature_C"] = s2_inputs.get("operating_temperature_C")
    kpis["cathode_pressure_bar"] = s2_inputs.get("cathode_pressure_bar")
    kpis["add_recombination_catalyst"] = s2_inputs.get("add_recombination_catalyst")

    if s2_result is not None:
        membrane_obj = s2_result.get("objects", {}).get("membrane_obj")
        if membrane_obj is not None:
            thickness_cm = getattr(membrane_obj, "initial_thickness_cm", None)
            if thickness_cm is not None:
                kpis["membrane_thickness_um"] = float(thickness_cm) * 10_000.0

    if s3_result is not None:
        electrode_area_cm2 = s3_inputs.get("electrode_area_cm2")
        n_cells = s3_inputs.get("n_cells_per_stack")
        n_stacks = s3_inputs.get("n_stacks_per_train")
        n_trains = s3_inputs.get("n_trains")
        plant_pressure_target = s3_inputs.get("plant_pressure_target_bar")
        kpis["electrode_area_cm2"] = electrode_area_cm2
        kpis["n_cells_per_stack"] = n_cells
        kpis["n_stacks_per_train"] = n_stacks
        kpis["n_trains"] = n_trains
        kpis["plant_pressure_target_bar"] = plant_pressure_target
        if all(v is not None for v in (n_stacks, n_trains)):
            kpis["n_total_stacks"] = int(n_stacks) * int(n_trains)
        if all(v is not None for v in (
            electrode_area_cm2, n_cells, n_stacks, n_trains,
            kpis.get("initial_loading_mg_per_cm2"),
        )):
            kpis["catalyst_total_g"] = round(
                float(electrode_area_cm2) * int(n_cells) * int(n_stacks)
                * int(n_trains) * float(kpis["initial_loading_mg_per_cm2"]) / 1000.0,
                1,
            )
        kpis["BOL_yearly_hydrogen_production_kg"] = s3_result.get(
            "BOL_yearly_hydrogen_production"
        )

    if s4_result is not None:
        installed = s4_result.get("Plant_installed_cost", {})
        mea_up = s4_result.get("MEA_upfront_costs", {})
        mea_repl = s4_result.get("MEA_replacement_costs", {})
        om = s4_result.get("Operation_and_maintenance_cost", {})
        bop = s4_result.get("BOP_cost_reference", {})
        kpis["BOP_cost_USD"] = bop.get("Plant_system_cost")
        kpis["electrolyzer_total_capex_USD"] = installed.get("Electrolyzer_total_capex")
        kpis["installed_capex_per_kW_USD"] = installed.get(
            "Installed_Electrolyzer_CAPEX_cost_kW"
        )
        kpis["MEA_upfront_per_cm2_USD"] = mea_up.get("MEA_upfront_cost_per_cm2")
        kpis["MEA_upfront_in_plant_USD"] = mea_up.get("MEA_upfront_cost_in_plant")
        kpis["MEA_replacement_per_cm2_USD"] = mea_repl.get("MEA_replacement_cost_per_cm2")
        kpis["MEA_replacement_total_USD"] = mea_repl.get("MEA_replacement_cost")
        kpis["om_per_kW_USD_per_year"] = om.get("operation_and_maintenance_per_kW")
        kpis["om_total_USD_per_year"] = om.get(
            "Operation_and_maintenance_cost_USD_per_year"
        )

    # Stage 5 inputs (LCOH parameters) — needed for the compilation row
    s5_inputs = inputs.get(5, {})
    kpis["electrolyzer_lifetime_years"] = s5_inputs.get("electrolyzer_lifetime_years")
    kpis["discount_rate"] = s5_inputs.get("discount_rate")
    kpis["selling_price_hydrogen_USD_per_kg"] = s5_inputs.get(
        "selling_price_hydrogen_USD_per_kg"
    )
    kpis["efficiency_degradation_percentage_of_EOL"] = s5_inputs.get(
        "efficiency_degradation_percentage_of_EOL"
    )
    kpis["stack_replacement_downtime_h"] = s5_inputs.get(
        "stack_replacement_downtime_h"
    )

    return kpis


@dataclass
class StepResult:
    """Immutable result returned after executing one engine step.

    Attributes:
        output_summary: Key-value pairs of computed KPIs / scalar outputs.
        artifacts: Optional binary artifacts keyed by filename
                   (e.g. Parquet snapshots, plot PNGs).
    """

    output_summary: dict[str, Any]
    artifacts: dict[str, bytes] = field(default_factory=dict)


class StepExecutor:
    """Adapter that validates inputs and delegates to the scientific engine.

    The engine is stateless: each invocation re-runs from step 1 up to
    the requested step, using committed inputs for every prior step plus
    the current step's own inputs.

    Args:
        engine_base_path: Filesystem path to the engine's reference code
                          directory (for importing Python modules).
    """

    VALID_STEPS: range = range(1, 7)  # steps 1 through 6

    def __init__(self, engine_base_path: str) -> None:
        """Initialize executor with engine base path.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        self._engine_base_path: str = engine_base_path

    def run_step(
        self,
        step_number: int,
        inputs_by_step: dict[int, dict[str, Any]],
        *,
        csv_bytes: bytes | None = None,
    ) -> StepResult:
        """Execute the engine up to *step_number* and return its results.

        Cyclomatic complexity: 9
        Algorithmic complexity: O(N) where N is the current step number

        Args:
            step_number: Which step to run (1-6 inclusive).
            inputs_by_step: Mapping ``{step_n: {param: value, ...}}`` with
                committed user inputs for every step from 1 up to
                *step_number*.
            csv_bytes: Optional raw CSV bytes for Customized power profile
                (step 1 only).

        Returns:
            StepResult with the outputs of the requested step.

        Raises:
            ValueError: If *step_number* is outside 1-6 or if committed
                inputs for any prior step are missing.
            RuntimeError: If an engine stage fails.
        """
        # --- validation -------------------------------------------------
        if step_number not in self.VALID_STEPS:
            raise ValueError(
                f"step_number must be between 1 and 6, got {step_number}"
            )

        # Steps 4 and 6 have no user inputs — allow them to be absent
        steps_with_no_user_input = {4, 6}
        required_prior_steps: set[int] = {
            s for s in range(1, step_number)
            if s not in steps_with_no_user_input
        }
        provided_steps: set[int] = set(inputs_by_step.keys())
        missing: set[int] = required_prior_steps - provided_steps
        if missing:
            ordinal = ", ".join(str(s) for s in sorted(missing))
            raise UserFacingError(
                f"Please complete and commit step {ordinal} before running this step."
            )

        # --- validate required fields per step -------------------------
        self._validate_required_fields(
            step_number, inputs_by_step, csv_bytes=csv_bytes,
        )

        # --- cast string form values to proper types --------------------
        casted_inputs: dict[int, dict[str, Any]] = {}
        for s, raw in inputs_by_step.items():
            casted_inputs[s] = cast_step_inputs(s, raw)

        # --- engine invocation ------------------------------------------
        raw_result = self._execute_pipeline(
            step_number, casted_inputs, csv_bytes=csv_bytes,
        )

        # --- extract summary + artifacts --------------------------------
        output_summary, artifacts = extract_step_output(step_number, raw_result)

        return StepResult(output_summary=output_summary, artifacts=artifacts)

    # Required fields per step. Empty sets mean no user input expected.
    # Step 1 common field only — Generated-specific fields validated conditionally
    _REQUIRED_FIELDS: dict[int, set[str]] = {
        1: {"used_power_profile"},
        2: {"operating_temperature_C", "membrane_name", "catalyst_name",
            "initial_loading_mg_per_cm2", "cathode_pressure_bar"},
        3: {"electrode_area_cm2", "n_cells_per_stack", "n_stacks_per_train",
            "n_trains", "plant_pressure_target_bar"},
        4: set(),
        5: {"electrolyzer_lifetime_years", "selling_price_hydrogen_USD_per_kg",
            "discount_rate", "efficiency_degradation_percentage_of_EOL"},
        6: set(),
    }

    def _validate_required_fields(
        self,
        target_step: int,
        inputs_by_step: dict[int, dict[str, Any]],
        *,
        csv_bytes: bytes | None = None,
    ) -> None:
        """Check that all required form fields are present AND non-empty for each step.

        Empty/whitespace-only string values are rejected here because cast_step_inputs
        strips them later, which would then silently fall through to engine defaults.
        See Bug 1B in test_stage1_price_validation.py.

        Cyclomatic complexity: 8
        Algorithmic complexity: O(S * F) where S is steps, F is fields per step
        """
        for step_num in range(1, target_step + 1):
            required = set(self._REQUIRED_FIELDS.get(step_num, set()))
            if not required:
                continue
            step_inputs = inputs_by_step.get(step_num, {})

            # Step 1: conditional validation based on profile type
            if step_num == 1:
                profile_type = step_inputs.get("used_power_profile", "Generated")
                if profile_type == "Generated":
                    required |= {"plant_design_capacity_kw", "electricity_price_usd_kwh"}
                elif profile_type == "Customized" and not csv_bytes:
                    raise UserFacingError(
                        "Customized power profile requires a CSV file upload."
                    )

            missing_fields = required - set(step_inputs.keys())
            empty_fields = {
                k for k in required & set(step_inputs.keys())
                if isinstance(step_inputs[k], str) and not step_inputs[k].strip()
            }
            invalid = missing_fields | empty_fields
            if invalid:
                labels = ", ".join(sorted({_label_for(f) for f in invalid}))
                raise UserFacingError(
                    f"The following fields are required: {labels}. "
                    f"Please fill them in before running."
                )

    def _execute_pipeline(
        self,
        target_step: int,
        inputs: dict[int, dict[str, Any]],
        *,
        csv_bytes: bytes | None = None,
    ) -> dict[str, Any]:
        """Run engine stages 1 through target_step, returning the last stage's raw output.

        Cyclomatic complexity: 7
        Algorithmic complexity: O(N) where N is target_step

        Each stage produces state objects consumed by subsequent stages.
        Stage 6 is a consolidation pass that gathers prior outputs without
        running additional scientific computation.
        """
        from app.engine.stages import (
            stage1_power_profile,
            stage2_cell_design,
            stage3_plant_design,
            stage4_capex,
            stage5_lcoh_scenario,
        )
        from app.engine.stages._engine_imports import get_engine_data_path

        engine_path = get_engine_data_path()

        # Intermediate state carried between stages
        s1_result: dict[str, Any] | None = None
        s2_result: dict[str, Any] | None = None
        s3_result: dict[str, Any] | None = None
        s4_result: dict[str, Any] | None = None
        s5_result: dict[str, Any] | None = None
        last_result: dict[str, Any] = {}

        # --- Stage 1: Power Profile ------------------------------------
        if target_step >= 1:
            logger.info("Running stage 1: Power Profile")
            t0 = time.monotonic()
            s1_result = stage1_power_profile.run(
                inputs.get(1, {}), csv_bytes=csv_bytes,
            )
            logger.info("stage_timing stage=1 seconds=%.3f", time.monotonic() - t0)
            last_result = s1_result

        # --- Stage 2: Cell Design --------------------------------------
        if target_step >= 2:
            logger.info("Running stage 2: Cell Design")
            t0 = time.monotonic()
            s2_result = stage2_cell_design.run(engine_path, inputs.get(2, {}))
            logger.info("stage_timing stage=2 seconds=%.3f", time.monotonic() - t0)
            last_result = s2_result

        # --- Stage 3: Plant Design -------------------------------------
        if target_step >= 3:
            logger.info("Running stage 3: Plant Design")
            t0 = time.monotonic()
            s3_result = stage3_plant_design.run(
                inputs.get(3, {}),
                s1_result,
                s2_result["objects"]["electrolysis_cell_obj"],
            )
            logger.info("stage_timing stage=3 seconds=%.3f", time.monotonic() - t0)
            last_result = s3_result

        # --- Stage 4: CAPEX --------------------------------------------
        if target_step >= 4:
            logger.info("Running stage 4: CAPEX")
            t0 = time.monotonic()
            s4_result = stage4_capex.run(
                engine_path,
                s3_result["plant_operation_obj"],
                s1_result["max_power_kw"],
            )
            logger.info("stage_timing stage=4 seconds=%.3f", time.monotonic() - t0)
            last_result = s4_result

        # --- Stage 5: LCOH Scenario ------------------------------------
        if target_step >= 5:
            logger.info("Running stage 5: LCOH Scenario")
            t0 = time.monotonic()
            # deepcopy plant_obj — stage 5 mutates it during degradation loop
            plant_obj_for_s5 = copy.deepcopy(s3_result["plant_operation_obj"])
            s5_result = stage5_lcoh_scenario.run(
                plant_obj_for_s5,
                s3_result["BOL_yearly_hydrogen_production"],
                s4_result,
                s1_result["operation_data"],
                s1_result["representative_length_h"],
                inputs.get(5, {}),
            )
            logger.info("stage_timing stage=5 seconds=%.3f", time.monotonic() - t0)
            # Aggregate upstream pipeline KPIs into the step-5 raw result so
            # _extract_step5 can surface them as flat scalars in the summary.
            # This is what enables the optimization mesh CSV to match the
            # refcode `scenarios_compilation.csv` column set without
            # re-running the engine or storing per-stage parquets per case.
            s5_result["pipeline_kpis"] = _aggregate_pipeline_kpis(
                inputs=inputs,
                s1_result=s1_result,
                s2_result=s2_result,
                s3_result=s3_result,
                s4_result=s4_result,
            )
            last_result = s5_result

        # --- Stage 6: Consolidation ------------------------------------
        if target_step >= 6:
            logger.info("Running stage 6: Consolidation (no computation)")
            last_result = {
                "stage_1": {
                    "max_power_kw": s1_result["max_power_kw"],
                    "representative_length_h": s1_result["representative_length_h"],
                },
                "stage_2": s2_result["output"] if s2_result else {},
                "stage_3": {
                    "BOL_yearly_hydrogen_production": s3_result["BOL_yearly_hydrogen_production"],
                    "accumulated_data": s3_result.get("accumulated_data", {}),
                },
                "stage_4": s4_result,
                "stage_5": {
                    "LCOH_calculation": s5_result["LCOH_calculation"],
                },
            }

        return last_result
