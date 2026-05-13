"""Tests for plant_diagram_service.py — Pillow-composed PFD."""
from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def base_image_path() -> Path:
    """Path to the static PFD base PNG."""
    return Path("app/templates/pdf/PEMPFD1.png")


@pytest.fixture
def overlay_image_path() -> Path:
    """Path to the Calicat brand overlay PNG."""
    return Path("app/templates/pdf/Calicat-PFD.png")


@pytest.fixture
def sample_streams() -> list[dict]:
    """Minimal streams table (4 rows) using real artifact column names."""
    return [
        {"Stream": "S-101", "Components": "H2O", "Phase": "L",
         "Flow (kg/h)": 0.0, "Pressure (bar)": 1, "Temperature (C)": 20,
         "Density (kg/m3)": 1000, "Heat capacity (kJ/kg*K)": 4.184, "Enthalpy (kJ/kg)": 83.68},
        {"Stream": "S-102", "Components": "H2O", "Phase": "L",
         "Flow (kg/h)": 5372.86, "Pressure (bar)": 1.5, "Temperature (C)": 80,
         "Density (kg/m3)": 971.8, "Heat capacity (kJ/kg*K)": 4.196, "Enthalpy (kJ/kg)": 334.91},
        {"Stream": "S-110", "Components": "H2", "Phase": "G",
         "Flow (kg/h)": 17.81, "Pressure (bar)": 30.0, "Temperature (C)": 80,
         "Density (kg/m3)": 2.34, "Heat capacity (kJ/kg*K)": 14.32, "Enthalpy (kJ/kg)": 4132.5},
        {"Stream": "S-111", "Components": "O2", "Phase": "G",
         "Flow (kg/h)": 141.45, "Pressure (bar)": 1.5, "Temperature (C)": 80,
         "Density (kg/m3)": 1.21, "Heat capacity (kJ/kg*K)": 0.921, "Enthalpy (kJ/kg)": 56.3},
    ]


def test_generate_plant_diagram_creates_png_file(
    tmp_path: Path,
    base_image_path: Path,
    overlay_image_path: Path,
    sample_streams: list[dict],
) -> None:
    """generate_plant_diagram returns a Path to a non-empty PNG."""
    from app.services.plant_diagram_service import generate_plant_diagram

    out = generate_plant_diagram(
        base_image_path=base_image_path,
        overlay_image_path=overlay_image_path,
        n_stacks=10,
        n_cells_per_stack=80,
        n_trains=2,
        max_power_kw=3482.0,
        capacity_factor=0.27,
        yearly_h2_ton=156.0,
        yearly_water_ton=1430.7,
        streams_at_peak=sample_streams,
        output_dir=tmp_path,
    )

    assert out.exists()
    assert out.suffix == ".png"
    assert out.stat().st_size > 1000   # non-empty PNG header at minimum


def test_pfd_image_differs_from_base_after_annotation(
    tmp_path: Path,
    base_image_path: Path,
    overlay_image_path: Path,
    sample_streams: list[dict],
) -> None:
    """Annotated PFD must differ from the raw base image (text was drawn)."""
    from app.services.plant_diagram_service import generate_plant_diagram

    out = generate_plant_diagram(
        base_image_path=base_image_path,
        overlay_image_path=overlay_image_path,
        n_stacks=10,
        n_cells_per_stack=80,
        n_trains=2,
        max_power_kw=3482.0,
        capacity_factor=0.27,
        yearly_h2_ton=156.0,
        yearly_water_ton=1430.7,
        streams_at_peak=sample_streams,
        output_dir=tmp_path,
    )

    base_bytes = base_image_path.read_bytes()
    out_bytes = out.read_bytes()
    assert out_bytes != base_bytes, (
        "PFD output should differ from base image after annotation"
    )
