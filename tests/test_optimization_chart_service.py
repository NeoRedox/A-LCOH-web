"""Smoke tests for optimization chart generators."""
from __future__ import annotations

from pathlib import Path
import tempfile

import pandas as pd
from PIL import Image

from app.services.chart_service import (
    optimization_3d_voxel_plot,
)


def _sample_mesh_df() -> pd.DataFrame:
    """Build a minimal but realistic mesh DataFrame (3 membranes × 2 pressures × 2 stacks).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(M·P·S)
    """
    records = []
    for membrane, thickness in [("Nafion 212", 50.0), ("Gore 80", 80.0), ("Nafion 115", 125.0)]:
        for pressure in [15.0, 30.0]:
            for stacks in [20, 40]:
                records.append({
                    "membrane_name": membrane,
                    "membrane_thickness_um": thickness,
                    "cathode_pressure_bar": pressure,
                    "n_total_stacks": stacks,
                    "lcoh_usd_per_kg": 5.0 + (stacks / 20) + (pressure / 30),
                    "nav_musd": 10.0 + (stacks / 4),
                    "electricity_LCOH_contribution": 1.9,
                    "capex_LCOH_contribution": 2.8,
                    "replacement_LCOH_contribution": 1.97,
                    "om_LCOH_contribution": 0.5,
                })
    return pd.DataFrame.from_records(records)


def test_optimization_3d_voxel_plot_smoke():
    df = _sample_mesh_df()
    with tempfile.TemporaryDirectory() as tmp:
        out = optimization_3d_voxel_plot(df, Path(tmp), objective="min_lcoh")
        assert out.exists()
        img = Image.open(out)
        assert img.width > 100 and img.height > 100
        assert img.format == "PNG"


def test_optimization_3d_voxel_plot_handles_max_nav():
    df = _sample_mesh_df()
    with tempfile.TemporaryDirectory() as tmp:
        out = optimization_3d_voxel_plot(df, Path(tmp), objective="max_nav")
        assert out.exists()


def test_optimization_faceted_heatmap_smoke():
    from app.services.chart_service import optimization_faceted_heatmap
    df = _sample_mesh_df()
    with tempfile.TemporaryDirectory() as tmp:
        out = optimization_faceted_heatmap(df, Path(tmp), objective="min_lcoh")
        assert out.exists()
        img = Image.open(out)
        assert img.width > 200


def test_optimization_top_n_chart_smoke():
    from app.services.chart_service import optimization_top_n_chart
    df = _sample_mesh_df().sort_values("lcoh_usd_per_kg").head(5).reset_index(drop=True)
    with tempfile.TemporaryDirectory() as tmp:
        out = optimization_top_n_chart(df, Path(tmp), n=5)
        assert out.exists()
        img = Image.open(out)
        assert img.width > 200
