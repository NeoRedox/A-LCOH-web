"""Tests for optimization state labels service."""
from app.models.enums import OptimizationState
from app.services.optimization_state_labels import label_for


def test_label_for_executing_with_counts():
    lbl = label_for(OptimizationState.executing, completed=142, total=308)
    assert "142" in lbl and "308" in lbl and "46" in lbl
