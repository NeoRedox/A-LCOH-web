"""Engine executor adapter: wraps the scientific LCOH simulation engine.

This module provides the adapter layer between the web application and
the underlying scientific calculation engine. The engine has 6 sequential
steps; running step N requires re-executing steps 0..N internally.

Cyclomatic complexity: StepExecutor.run_step = 4
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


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

    The engine is stateless: each invocation re-runs from step 0 up to
    the requested step, using committed inputs for every prior step plus
    the current step's own inputs.

    Args:
        engine_base_path: Filesystem path to the engine's Model Database
                          Input directory (contains reference data files).
    """

    VALID_STEPS: range = range(1, 7)  # steps 1 through 6

    def __init__(self, engine_base_path: str) -> None:
        # Cyclomatic complexity: 1
        self._engine_base_path: str = engine_base_path

    def run_step(
        self,
        step_number: int,
        inputs_by_step: dict[int, dict[str, Any]],
    ) -> StepResult:
        """Execute the engine up to *step_number* and return its results.

        Cyclomatic complexity: 4

        Args:
            step_number: Which step to run (1-6 inclusive).
            inputs_by_step: Mapping ``{step_n: {param: value, ...}}`` with
                committed user inputs for every step from 1 up to
                *step_number*.

        Returns:
            StepResult with the outputs of the requested step.

        Raises:
            ValueError: If *step_number* is outside 1-6 or if committed
                inputs for any prior step are missing.
            NotImplementedError: Until the engine bridge is wired up.
        """
        # --- validation -------------------------------------------------
        if step_number not in self.VALID_STEPS:
            raise ValueError(
                f"step_number must be between 1 and 6, got {step_number}"
            )

        required_prior_steps: set[int] = set(range(1, step_number))
        provided_steps: set[int] = set(inputs_by_step.keys())
        missing: set[int] = required_prior_steps - provided_steps
        if missing:
            raise ValueError(
                f"Missing committed inputs for steps: "
                f"{sorted(missing)}"
            )

        # --- engine invocation (not yet connected) ----------------------
        # TODO [2026-02-28] Wire up the actual scientific engine.
        #
        # Expected workflow:
        #   1. Read Model Database Input files from self._engine_base_path
        #      (e.g. cost tables, weather profiles, equipment specs).
        #   2. Merge committed user inputs (inputs_by_step) with those
        #      reference files to build the full parameter set.
        #   3. Call the engine sequentially for steps 0 → step_number,
        #      passing each step's outputs as context to the next.
        #   4. Collect scalar KPIs into output_summary and any binary
        #      artifacts (Parquet, plots) into artifacts.
        #
        # Expected inputs per step (high-level):
        #   Step 1 – Power profile selection / generation parameters
        #   Step 2 – Electrolyzer sizing & operating parameters
        #   Step 3 – Storage (H2 buffer) configuration
        #   Step 4 – Compression / liquefaction parameters
        #   Step 5 – Balance-of-plant auxiliaries
        #   Step 6 – Economic / financial assumptions (CAPEX, OPEX, WACC)
        #
        # Expected outputs:
        #   output_summary – dict of KPIs (e.g. LCOH in USD/kg, capacity
        #                    factor, annual H2 production, etc.)
        #   artifacts      – optional Parquet/CSV snapshots of hourly
        #                    profiles and PNG plots for the dashboard.
        raise NotImplementedError(
            f"Engine execution for step {step_number} is not yet "
            f"implemented. See TODO above for the integration plan."
        )
