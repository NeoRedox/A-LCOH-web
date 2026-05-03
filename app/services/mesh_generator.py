"""Mesh generator for plant optimization grid search.

Ports electrode_area_optimization_mesh_loop_func from
docs/reference_code/A-LCOH-software/Core/electrode_area_optimization_mesh_loop.py
into a testable, configurable class with no filesystem dependencies.

Cyclomatic complexity: class-level documented per method
Algorithmic complexity: documented per method
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class GeometryPoint:
    """One point in the geometry mesh.

    Cyclomatic complexity: 0 (data only)
    Algorithmic complexity: O(1)
    """

    n_stacks_per_train: int
    n_trains: int


@dataclass(frozen=True)
class MeshPoint:
    """One point in the full optimization mesh (membrane x pressure x geometry).

    Cyclomatic complexity: 0 (data only)
    Algorithmic complexity: O(1)
    """

    membrane_name: str
    cathode_pressure_bar: float
    n_stacks_per_train: int
    n_trains: int


@dataclass
class OptimizationConfig:
    """User-configurable optimization parameters with reference-code defaults.

    Cyclomatic complexity: 0 (data only)
    Algorithmic complexity: O(1)
    """

    objective: str = "min_lcoh"
    membrane_candidates: list[str] = field(default_factory=lambda: [
        "Nafion 212", "Gore 80", "Nafion 115", "Nafion 117",
    ])
    pressure_range_bar: list[float] = field(default_factory=lambda: [
        1, 15, 30, 45, 60, 75, 90,
    ])
    power_density_min: float = 2.0
    power_density_max: float = 10.2
    mesh_points: int = 11
    modular_stack_unit: int = 25

    def to_dict(self) -> dict:
        """Serialize to JSON-compatible dict for JSONB storage.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        return {
            "objective": self.objective,
            "membrane_candidates": self.membrane_candidates,
            "pressure_range_bar": self.pressure_range_bar,
            "power_density_min": self.power_density_min,
            "power_density_max": self.power_density_max,
            "mesh_points": self.mesh_points,
            "modular_stack_unit": self.modular_stack_unit,
        }


class MeshGenerator:
    """Generate discrete geometry meshes for plant optimization.

    Port of electrode_area_optimization_mesh_loop_func with magic numbers
    extracted to OptimizationConfig.

    Cyclomatic complexity: generate=3, expand_full_mesh=1
    Algorithmic complexity: generate=O(mesh_points), expand_full_mesh=O(M*P*G)
    """

    def generate(
        self,
        baseline_geometry: dict[str, float],
        plant_max_power_kw: float,
        config: OptimizationConfig,
    ) -> list[GeometryPoint]:
        """Generate geometry points spanning the power density range.

        Exact port of electrode_area_optimization_mesh_loop_func:
        - Calculates min/max stacks from power density range
        - Generates evenly-spaced mesh between min and max
        - Rounds to modular_stack_unit for n_trains

        Cyclomatic complexity: 3
        Algorithmic complexity: O(mesh_points)
        """
        # input_snapshot values are stored as strings (HTML form → JSONB); coerce here
        # to prevent TypeError when doing float arithmetic.
        n_cells: float = float(baseline_geometry["baseline_n_cells_per_stack"])
        area_cm2: float = float(baseline_geometry["baseline_electrode_area_cm2"])
        modular: int = int(config.modular_stack_unit)

        min_stacks: float = (
            plant_max_power_kw * 1000 * 0.9
            / (config.power_density_max * n_cells * area_cm2)
        )
        max_stacks: float = (
            plant_max_power_kw * 1000 * 0.9
            / (config.power_density_min * n_cells * area_cm2)
        )

        step: float = (max_stacks - min_stacks) / (config.mesh_points - 1)
        stacks_mesh: list[float] = [
            min_stacks + i * step for i in range(config.mesh_points)
        ]

        n_trains_list: list[int] = [
            math.ceil(s / modular) for s in stacks_mesh
        ]
        n_stacks_per_train_list: list[int] = [
            int(stacks_mesh[i] / n_trains_list[i])
            for i in range(config.mesh_points)
        ]

        return [
            GeometryPoint(
                n_stacks_per_train=n_stacks_per_train_list[i],
                n_trains=n_trains_list[i],
            )
            for i in range(config.mesh_points)
        ]

    def expand_full_mesh(
        self,
        membranes: list[str],
        pressures: list[float],
        geometry_points: list[GeometryPoint],
    ) -> list[MeshPoint]:
        """Cartesian product of membranes x pressures x geometry_points.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(M * P * G)
        """
        return [
            MeshPoint(
                membrane_name=m,
                cathode_pressure_bar=p,
                n_stacks_per_train=g.n_stacks_per_train,
                n_trains=g.n_trains,
            )
            for m in membranes
            for p in pressures
            for g in geometry_points
        ]


def compute_geometry_baseline_defaults(
    max_power_kw: float,
    area_cm2: float = 1000.0,
    n_cells: int = 80,
    pressure_bar: float = 30.0,
) -> dict[str, int | float]:
    """Compute sensible Step 3 defaults from the geometry baseline algorithm.

    Runs MeshGenerator.generate() with reference-code constants and takes the
    midpoint of the resulting mesh as the baseline operating point.  This gives
    a n_stacks_per_train / n_trains pair that sits in the middle of the
    power-density range [2 – 10.2 W/cm²], which is a reasonable starting
    geometry for a new scenario.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(mesh_points)
    """
    config = OptimizationConfig()
    baseline_geometry: dict[str, float] = {
        "baseline_electrode_area_cm2": area_cm2,
        "baseline_n_cells_per_stack": float(n_cells),
    }
    points = MeshGenerator().generate(baseline_geometry, max_power_kw, config)
    mid = points[len(points) // 2]
    return {
        "electrode_area_cm2": int(area_cm2),
        "n_cells_per_stack": n_cells,
        "n_stacks_per_train": mid.n_stacks_per_train,
        "n_trains": mid.n_trains,
        "plant_pressure_target_bar": int(pressure_bar),
    }
