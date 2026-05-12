"""Unit tests for API v1 Pydantic schemas.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.api_v1.inputs import (
    STEP_INPUT_SCHEMAS, Step1Input, Step3Input, ProfileType,
)


def test_step1_accepts_minimal_valid_payload() -> None:
    m = Step1Input(profile_type=ProfileType.flat, plant_design_capacity_kw=5000)
    assert m.plant_design_capacity_kw == 5000


def test_step1_rejects_negative_capacity() -> None:
    with pytest.raises(ValidationError):
        Step1Input(profile_type=ProfileType.flat, plant_design_capacity_kw=-1)


def test_step3_requires_positive_integers() -> None:
    with pytest.raises(ValidationError):
        Step3Input(electrode_area_cm2=100, n_cells_per_stack=0,
                   n_stacks_per_train=1, n_trains=1,
                   plant_pressure_target_bar=1)


def test_dispatcher_resolves_each_step_number() -> None:
    assert set(STEP_INPUT_SCHEMAS) == {1, 2, 3, 4, 5}
