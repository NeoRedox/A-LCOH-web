"""Lock stage5 imports to app.engine.economics + confirm cell rename."""
from __future__ import annotations
import inspect


def test_stage5_imports_from_app_engine_economics_only() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    from app.engine.stages import stage5_lcoh_scenario
    src = inspect.getsource(stage5_lcoh_scenario)
    assert "modules.yearly_operation" not in src
    assert "modules.economics" not in src
    assert "setup_engine_path" not in src
    assert "from app.engine.economics.yearly_operation import yearly_balances" in src
    assert "from app.engine.economics.economics import economics" in src


def test_electrolysis_cell_has_no_pascalcase_methods() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    from app.engine.cell.electrolysis_cell import Electrolysis_cell
    for old_name in ("Cell_HFR_method", "Cell_voltage_method", "H2_crossover_method", "Recombination_method"):
        assert not hasattr(Electrolysis_cell, old_name), (
            f"Electrolysis_cell still has PascalCase method {old_name!r}"
        )
    for new_name in ("cell_hfr_method", "cell_voltage_method", "h2_crossover_method", "recombination_method"):
        assert hasattr(Electrolysis_cell, new_name), (
            f"Electrolysis_cell missing snake_case method {new_name!r}"
        )
