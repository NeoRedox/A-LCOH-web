"""Lock stage 2's cell-layer imports to the migrated package.

Prevents accidental regression back to the refcode `from modules.objects.…`
path or to `setup_engine_path()`.
"""
from __future__ import annotations

import inspect


def test_stage2_imports_from_app_engine_cell_only() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    from app.engine.stages import stage2_cell_design

    src = inspect.getsource(stage2_cell_design)
    assert "modules.objects" not in src, (
        "stage2_cell_design must import from app.engine.cell, not from refcode modules.objects.*"
    )
    assert "setup_engine_path()" not in src, (
        "stage2_cell_design must not invoke setup_engine_path() — the cell layer is migrated"
    )
    assert "from app.engine.cell.membrane import Membrane" in src
    assert "from app.engine.cell.catalyst import Catalyst" in src
    assert "from app.engine.cell.electrolysis_cell import Electrolysis_cell" in src
