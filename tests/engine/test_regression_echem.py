"""Regression tests for echem and domain object functions.

Compares individual function outputs between original and optimized engines.
Tolerance: rtol=1e-9 (deterministic scalar math).

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import numpy as np
import pytest


class TestLoadingLossArgumentOrder:
    """Verify Catalyst.loading_loss_method passes args in correct order."""

    def test_loading_loss_matches_direct_call(self) -> None:
        """Calling loading_loss_method should produce same result as
        calling Loading_loss_func with explicit named arguments."""
        import sys, os
        base = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "base_refcode"))
        sys.path.insert(0, base)
        try:
            mods_to_remove = [k for k in sys.modules if k.startswith("modules")]
            for m in mods_to_remove:
                del sys.modules[m]

            from modules.echem import Loading_loss_func
            from modules.objects.Catalyst import Catalyst

            cat = Catalyst(
                name="Iridium",
                loading_mg_per_cm2=2.0,
                contact_resistance=0.05,
                active_catalyst_fraction=1.0,
                I0_anode_standard_t0=1e-6,
                I0_inf_anode_60C_t0=1e-4,
                peak_loss_rate=0.5,
                potential_step_dissolution=0.01,
                shutdown_degradation_factor=0.999,
                HFR_growth_const=0.0002,
                operating_temperature_K=353,
            )

            time_h = 1.0
            cd = 1.5
            prev_cd = 1.5
            anode_overpot = 0.35

            # Direct call with correct argument names
            direct_loss = Loading_loss_func(
                peak_loss_rate=cat.peak_loss_rate,
                potential_step_dissolution=cat.potential_step_dissolution,
                Anode_overpotential=anode_overpot,
                time_interval_h=time_h,
                current_density=cd,
                previous_current_density=prev_cd,
            )

            # Method call (should match)
            original_loading = cat.loading_mg_per_cm2
            cat.loading_loss_method(time_h, cd, prev_cd, anode_overpot)
            method_loss = original_loading - cat.loading_mg_per_cm2

            np.testing.assert_allclose(method_loss, direct_loss, rtol=1e-9)

        finally:
            sys.path.remove(base)
