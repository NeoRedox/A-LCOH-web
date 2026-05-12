"""Input schemas for /api/v1/sessions/{id}/steps/{n}/run.

Mirrors the form fields of the web wizard. Optional fields are None
and the engine fills defaults at the service layer.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ProfileType(str, Enum):
    flat = "Flat"
    sinusoidal = "Sinusoidal"
    day_night = "Day/Night"
    customized = "Customized"


class Step1Input(BaseModel):
    profile_type: ProfileType
    plant_design_capacity_kw: float = Field(..., gt=0)
    generated_capacity_factor: Optional[float] = Field(None, ge=0, le=1)
    electricity_price_usd_kwh: Optional[float] = Field(None, ge=0)


class Step2Input(BaseModel):
    membrane_name: str
    catalyst_name: str
    operating_temperature_C: Optional[float] = None
    initial_loading_mg_per_cm2: Optional[float] = Field(None, gt=0)
    cathode_pressure_bar: Optional[float] = Field(None, gt=0)


class Step3Input(BaseModel):
    electrode_area_cm2: float = Field(..., gt=0)
    n_cells_per_stack: int = Field(..., ge=1)
    n_stacks_per_train: int = Field(..., ge=1)
    n_trains: int = Field(..., ge=1)
    plant_pressure_target_bar: float = Field(..., ge=1)


class Step4Input(BaseModel):
    mea_upfront_per_cm2: Optional[float] = Field(None, ge=0)
    mea_replacement_per_cm2: Optional[float] = Field(None, ge=0)
    installed_capex_per_kw_usd: Optional[float] = Field(None, ge=0)
    extra_cost_usd: Optional[float] = Field(None, ge=0)


class Step5Input(BaseModel):
    electrolyzer_lifetime_years: Optional[int] = Field(None, ge=1)
    stack_replacement_downtime_h: Optional[int] = Field(None, ge=0)
    selling_price_hydrogen_USD_per_kg: Optional[float] = Field(None, ge=0)
    discount_rate: Optional[float] = Field(None, ge=0, le=1)
    efficiency_degradation_percentage_of_EOL: Optional[float] = Field(
        None, ge=0, le=100,
    )


STEP_INPUT_SCHEMAS: dict[int, type[BaseModel]] = {
    1: Step1Input, 2: Step2Input, 3: Step3Input,
    4: Step4Input, 5: Step5Input,
}
