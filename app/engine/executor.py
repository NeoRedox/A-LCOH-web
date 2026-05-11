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

from app.engine.input_builder import cast_step_inputs
from app.engine.output_extractor import extract_step_output

logger = logging.getLogger(__name__)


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
            raise ValueError(
                f"Missing committed inputs for steps: {sorted(missing)}"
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
                    raise ValueError(
                        "Step 1: Customized profile requires a CSV file upload."
                    )

            missing_fields = required - set(step_inputs.keys())
            empty_fields = {
                k for k in required & set(step_inputs.keys())
                if isinstance(step_inputs[k], str) and not step_inputs[k].strip()
            }
            invalid = missing_fields | empty_fields
            if invalid:
                field_names = ", ".join(sorted(invalid))
                raise ValueError(
                    f"Step {step_num}: missing or empty required fields: {field_names}. "
                    f"Please fill in all fields before running."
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
