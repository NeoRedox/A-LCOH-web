"""Tests for stage3 and stage5 bug fixes.

TDD tests for:
  - BUG-04: stage5 loop must use lifetime-based bound, not 10,000h hardcoded
  - BUG-03: stage3 BOL yearly H2 must use H2 generation, not electricity cost
  - LAT-01: stage5 loop has lifetime-based upper bound (structural check)

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(1) — all tests inspect source text only
"""
from __future__ import annotations

import inspect

import app.engine.stages.stage5_lcoh_scenario as stage5_module
import app.engine.stages.stage3_plant_design as stage3_module


# ---------------------------------------------------------------------------
# BUG-04: 10,000h hardcoded safety break must be gone
# ---------------------------------------------------------------------------

def test_stage5_no_hardcoded_10000h_break() -> None:
    """stage5 run() must not contain the literal '10000' safety break.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    source = inspect.getsource(stage5_module.run)
    assert "10000" not in source, (
        "BUG-04: stage5.run still contains the hardcoded '10000' safety break. "
        "Replace it with a lifetime-based bound."
    )


def test_stage5_uses_lifetime_based_bound() -> None:
    """stage5 run() must reference 'electrolyzer_lifetime_years' and '8760'.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    source = inspect.getsource(stage5_module.run)
    assert "electrolyzer_lifetime_years" in source, (
        "BUG-04: stage5.run does not reference 'electrolyzer_lifetime_years'."
    )
    assert "8760" in source, (
        "BUG-04: stage5.run does not contain '8760' (hours per year constant)."
    )


# ---------------------------------------------------------------------------
# BUG-03: BOL yearly hydrogen must use H2 generation, not electricity cost
# ---------------------------------------------------------------------------

def test_stage3_bol_uses_hydrogen_generation_not_cost() -> None:
    """stage3 run() bol_yearly_hydrogen_production must use H2 generation, not cost.

    The bug: `bol_yearly_hydrogen_production = bol_list_of_dict[-1]
        ["Accumulated electricity cost ($USD)"] * 365`
    The fix: use `"Accumulated hydrogen generation (kg H2)"` instead.

    We verify:
    1. The assignment line does NOT pair 'bol_yearly_hydrogen_production' with
       'Accumulated electricity cost' (checked via a combined pattern).
    2. The assignment line DOES use 'Accumulated hydrogen generation (kg H2)'.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    import re

    source = inspect.getsource(stage3_module.run)

    # The bug pattern: assigning bol_yearly_hydrogen_production from cost
    bug_pattern = re.compile(
        r"bol_yearly_hydrogen_production\s*=.*?Accumulated electricity cost",
        re.DOTALL,
    )
    assert not bug_pattern.search(source), (
        "BUG-03: stage3.run still derives 'bol_yearly_hydrogen_production' from "
        "'Accumulated electricity cost'. Use 'Accumulated hydrogen generation (kg H2)' instead."
    )

    # The correct pattern: assignment must reference hydrogen generation
    fix_pattern = re.compile(
        r"bol_yearly_hydrogen_production\s*=.*?Accumulated hydrogen generation \(kg H2\)",
        re.DOTALL,
    )
    assert fix_pattern.search(source), (
        "BUG-03: stage3.run does not assign 'bol_yearly_hydrogen_production' from "
        "'Accumulated hydrogen generation (kg H2)'."
    )


# ---------------------------------------------------------------------------
# LAT-01: stage5 loop has lifetime-based upper bound (structural check)
# ---------------------------------------------------------------------------

def test_stage5_loop_has_max_simulation_hours_and_break() -> None:
    """stage5 run() must contain 'max_simulation_hours' and 'break'.

    Ensures LAT-01: the degradation loop has a lifetime-based safety ceiling.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    source = inspect.getsource(stage5_module.run)
    assert "max_simulation_hours" in source, (
        "LAT-01: stage5.run does not define 'max_simulation_hours'."
    )
    assert "break" in source, (
        "LAT-01: stage5.run does not contain a 'break' statement in the loop."
    )


# ---------------------------------------------------------------------------
# BUG-01: Loading_loss_func argument order in Catalyst.loading_loss_method
# ---------------------------------------------------------------------------

def test_bug01_loading_loss_func_argument_order() -> None:
    """Catalyst.loading_loss_method passes Anode_overpotential before time_interval_h.

    Verifies our migrated app.engine.cell.catalyst.Catalyst preserves the correct
    argument order to Loading_loss_func (BUG-01 fix).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is length of source string
    """
    from app.engine.cell.catalyst import Catalyst

    source = inspect.getsource(Catalyst.loading_loss_method)
    call_start = source.index("Loading_loss_func(")
    call_fragment = source[call_start:]
    pos_anode = call_fragment.index("Anode_overpotential")
    pos_time = call_fragment.index("time_interval_h")
    assert pos_anode < pos_time, (
        "BUG-01: In Catalyst.loading_loss_method, Anode_overpotential appears AFTER "
        "time_interval_h in the Loading_loss_func call."
    )


# ---------------------------------------------------------------------------
# BUG-02: NameError for initial_loading in H2_recombination_func (Amplifier)
# ---------------------------------------------------------------------------

def test_bug02_h2_recombination_func_amplifier_no_name_error() -> None:
    """H2_recombination_func does not raise errors — uses GRC params instead of name switch.

    Verifies our migrated app.engine.cell.echem has the Amplifier branch
    fully defined (BUG-02 fix).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.cell.echem import H2_recombination_func

    result = H2_recombination_func(
        grc_thickness_cm3_per_mg=12e-5,
        grc_kinetic_constant=6.0,
        flux_H2_inlet=0.5,
        flux_O2_gen=0.25,
        Operating_Temperature_K=353.0,
        add_recombination_catalyst="No",
    )
    assert isinstance(result, tuple) and len(result) == 2
    before, after = result
    assert isinstance(before, float)
    assert isinstance(after, float)


# ---------------------------------------------------------------------------
# RIESGO-01: executor must deepcopy plant_obj before stage 5
# ---------------------------------------------------------------------------

def test_executor_deepcopies_plant_obj_before_stage5() -> None:
    """RIESGO-01: executor must deepcopy plant_operation_obj before passing
    to stage 5, since stage 5 mutates the object during degradation.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine import executor

    source = inspect.getsource(executor.StepExecutor._execute_pipeline)
    stage5_section = source[source.index("Stage 5"):]
    assert "deepcopy" in stage5_section or "copy.deepcopy" in stage5_section, (
        "plant_operation_obj must be deepcopied before stage 5"
    )
