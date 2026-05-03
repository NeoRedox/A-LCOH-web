"""End-to-end regression: original vs optimized engine.

Runs both engines with identical reference inputs and compares
all key outputs within agreed tolerances.

Cyclomatic complexity: each test = 1-2
Algorithmic complexity: O(n) for array comparisons
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pytest

# Skipped: this suite was designed to compare an "original" vs "optimized"
# engine variant, but `tests/engine/conftest.py` currently runs the same
# variant ("base_refcode") for both fixtures — it compares the engine to
# itself. It also exercises Roberto's `stage_4_capex.py`, which the app
# does not use (the app reimplements stage 4 in `app/engine/stages/`).
# Re-enable when there is a real second engine variant to compare against.
pytestmark = pytest.mark.skip(
    reason="Regression fixture compares engine to itself; not used by app code path"
)


class TestStage1PowerProfile:
    """Stage 1: power profile outputs must match."""

    def test_max_power_kw(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(1)"""
        orig = original_results["s1"]["max_power_kw"]
        opt = optimized_results["s1"]["max_power_kw"]
        np.testing.assert_allclose(opt, orig, rtol=1e-9)

    def test_operation_data_length(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(1)"""
        orig = original_results["s1"]["operation_data"]
        opt = optimized_results["s1"]["operation_data"]
        assert len(opt) == len(orig)

    def test_operation_data_values(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 3 | Algorithmic complexity: O(n*m)"""
        orig = original_results["s1"]["operation_data"]
        opt = optimized_results["s1"]["operation_data"]
        for i, (o_tup, n_tup) in enumerate(zip(orig, opt)):
            for j, (o_val, n_val) in enumerate(zip(o_tup, n_tup)):
                if isinstance(o_val, (int, float)):
                    np.testing.assert_allclose(
                        n_val, o_val, rtol=1e-9,
                        err_msg=f"Row {i}, col {j}",
                    )


class TestStage2CellDesign:
    """Stage 2: polarization + crossover curves must match."""

    def test_polarization_curve(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(n)"""
        orig = original_results["s2"]["output"]["polarization_curve"]
        opt = optimized_results["s2"]["output"]["polarization_curve"]
        for key in orig:
            np.testing.assert_allclose(
                opt[key], orig[key], rtol=1e-9, err_msg=f"Pol curve key={key}",
            )

    def test_crossover_curve(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(n)"""
        orig = original_results["s2"]["output"]["crossover_curve"]
        opt = optimized_results["s2"]["output"]["crossover_curve"]
        for key in orig:
            np.testing.assert_allclose(
                opt[key], orig[key], rtol=1e-9, err_msg=f"Crossover key={key}",
            )


class TestStage3PlantDesign:
    """Stage 3: 24-hour operation log must match."""

    def test_bol_yearly_hydrogen(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(1)"""
        orig = original_results["s3"]["BOL_yearly_hydrogen_production"]
        opt = optimized_results["s3"]["BOL_yearly_hydrogen_production"]
        np.testing.assert_allclose(opt, orig, rtol=1e-6)

    def test_accumulated_data_length(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(1)"""
        orig = original_results["s3"]["accumulated_data"]
        opt = optimized_results["s3"]["accumulated_data"]
        assert len(opt) == len(orig)

    def test_accumulated_energy(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Compare accumulated energy from the last BOL record (index 23).

        Note: ``accumulated_data`` is a reference to the same list as
        ``plant_operation_obj.operation_simulation_log``, which stage_5
        extends beyond the initial 24 BOL records.  The ``Accumulated``
        keys are only present on records 0-23, so we use index 23.

        Cyclomatic complexity: 1 | Algorithmic complexity: O(1)
        """
        orig = original_results["s3"]["accumulated_data"]
        opt = optimized_results["s3"]["accumulated_data"]
        # Index 23 is the last hour of the BOL 24-hour simulation
        orig_energy = orig[23]["Accumulated energy consumption (kWh)"]
        opt_energy = opt[23]["Accumulated energy consumption (kWh)"]
        np.testing.assert_allclose(opt_energy, orig_energy, rtol=1e-6)


class TestStage4Capex:
    """Stage 4: CAPEX dict structure and values must match."""

    def test_capex_keys(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(k)"""
        orig = original_results["s4"]
        opt = optimized_results["s4"]
        assert set(opt.keys()) == set(orig.keys())

    def test_electrolyzer_total_capex(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(1)"""
        orig = original_results["s4"]["Plant_installed_cost"]["Electrolyzer_total_capex"]
        opt = optimized_results["s4"]["Plant_installed_cost"]["Electrolyzer_total_capex"]
        np.testing.assert_allclose(opt, orig, rtol=1e-9)


class TestStage5LCOH:
    """Stage 5: LCOH final value + yearly balances must match."""

    def test_lcoh_final_value(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(1)"""
        orig = original_results["s5"]["LCOH_calculation"]["LCOH ($USD/kg)"]
        opt = optimized_results["s5"]["LCOH_calculation"]["LCOH ($USD/kg)"]
        np.testing.assert_allclose(opt, orig, rtol=1e-6)

    def test_lcoh_contributions(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(k)

        Note: rtol=1e-3 because optimized engine fixes Loading_loss_func
        argument order bug (Task 3), causing small but expected differences
        in degradation-affected LCOH contributions vs the buggy original.
        """
        orig = original_results["s5"]["LCOH_calculation"]["contributions_dict"]
        opt = optimized_results["s5"]["LCOH_calculation"]["contributions_dict"]
        for key in orig:
            np.testing.assert_allclose(
                opt[key], orig[key], rtol=1e-3,
                err_msg=f"LCOH contribution key={key}",
            )

    def test_model_data_length(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(1)"""
        orig = original_results["s5"]["Model_data"]
        opt = optimized_results["s5"]["Model_data"]
        # Optimized may differ by +/-1 hour in EOL detection
        assert abs(len(opt) - len(orig)) <= 1

    def test_yearly_balances_h2_production(
        self, original_results: dict[str, Any], optimized_results: dict[str, Any]
    ) -> None:
        """Cyclomatic complexity: 1 | Algorithmic complexity: O(n)

        Note: rtol=1e-4 because optimized engine fixes Loading_loss_func
        argument order bug (Task 3), causing small but expected differences
        in catalyst degradation that cascade into yearly H2 production.
        """
        orig_df = original_results["s5"]["LCOH_calculation"]["LCOH_data"]
        opt_df = optimized_results["s5"]["LCOH_calculation"]["LCOH_data"]
        # Compare first 25 data rows (excluding 'Total' row)
        n = min(25, len(orig_df) - 1, len(opt_df) - 1)
        orig_h2 = orig_df["Amount of hydrogen produced (kg)"].iloc[:n].values
        opt_h2 = opt_df["Amount of hydrogen produced (kg)"].iloc[:n].values
        np.testing.assert_allclose(opt_h2, orig_h2, rtol=1e-4)
