"""Lock stage3 imports to app.engine.plant."""
from __future__ import annotations
import inspect


def test_stage3_imports_from_app_engine_plant_only() -> None:
    """Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    from app.engine.stages import stage3_plant_design
    src = inspect.getsource(stage3_plant_design)
    assert "modules.objects" not in src
    assert "setup_engine_path" not in src
    assert "from app.engine.plant.train_stacks import Train_stacks" in src
    assert "from app.engine.plant.plant_operation import Plant_operation" in src
