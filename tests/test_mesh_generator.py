"""Tests for MeshGenerator and BaselineCalculator.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import pytest


def test_optimization_config_defaults():
    """OptimizationConfig has correct defaults matching reference code.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import OptimizationConfig

    config = OptimizationConfig()
    assert config.membrane_candidates == [
        "Nafion 212", "Gore 80", "Nafion 115", "Nafion 117",
    ]
    assert config.pressure_range_bar == [1, 15, 30, 45, 60, 75, 90]
    assert config.power_density_min == 2.0
    assert config.power_density_max == 10.2
    assert config.mesh_points == 11
    assert config.modular_stack_unit == 25
    assert config.objective == "min_lcoh"


def test_mesh_generator_generate_returns_correct_count():
    """MeshGenerator.generate must return mesh_points geometry points.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import MeshGenerator, OptimizationConfig

    config = OptimizationConfig(mesh_points=11)
    gen = MeshGenerator()
    baseline = {
        "baseline_electrode_area_cm2": 1000.0,
        "baseline_n_cells_per_stack": 80,
    }
    points = gen.generate(baseline, plant_max_power_kw=3500.0, config=config)
    assert len(points) == 11
    for pt in points:
        assert pt.n_stacks_per_train > 0
        assert pt.n_trains > 0


def test_mesh_generator_generate_5_points():
    """MeshGenerator.generate with 5 mesh_points produces 5 geometry points.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import MeshGenerator, OptimizationConfig

    config = OptimizationConfig(mesh_points=5)
    gen = MeshGenerator()
    baseline = {
        "baseline_electrode_area_cm2": 1000.0,
        "baseline_n_cells_per_stack": 80,
    }
    points = gen.generate(baseline, plant_max_power_kw=3500.0, config=config)
    assert len(points) == 5


def test_expand_full_mesh_cartesian_product():
    """expand_full_mesh returns cartesian product of all dimensions.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import (
        MeshGenerator, GeometryPoint,
    )

    gen = MeshGenerator()
    membranes = ["Nafion 212", "Gore 80"]
    pressures = [1.0, 30.0]
    geometries = [
        GeometryPoint(n_stacks_per_train=10, n_trains=1),
        GeometryPoint(n_stacks_per_train=20, n_trains=2),
    ]

    mesh = gen.expand_full_mesh(membranes, pressures, geometries)
    assert len(mesh) == 2 * 2 * 2  # 8
    combos = {(m.membrane_name, m.cathode_pressure_bar, m.n_stacks_per_train) for m in mesh}
    assert ("Nafion 212", 1.0, 10) in combos
    assert ("Gore 80", 30.0, 20) in combos


def test_optimization_config_to_dict():
    """OptimizationConfig.to_dict produces JSON-serializable dict for JSONB storage.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import OptimizationConfig
    import json

    config = OptimizationConfig()
    d = config.to_dict()
    json.dumps(d)  # must not raise
    assert d["mesh_points"] == 11
