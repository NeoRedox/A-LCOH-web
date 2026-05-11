"""Baseline plant geometry derived from target max power.

Port of `modules/total_electrode_area_distribution.py` from the LCOH reference
codebase (Roberto, commit `de72567`, 2026-05). Returns the nominal plant layout
(trains, stacks per train, cells per stack, electrode area per cell) that meets
a given `max_power_kw` at a target nominal power density.

The current version uses the sqrt-based cell sizing rule
`A_cell = floor(sqrt(A_stack / slope_cells_per_area))`, which replaces the
earlier linear heuristic and matches the Excel model Roberto maintains.
"""
from __future__ import annotations


def compute_baseline_geometry(
    max_power_kw: float,
    *,
    modular_stack_unit: int = 50,
    max_cells_per_stack: int = 250,
    nominal_power_density_w_per_cm2: float = 3.5,
) -> dict[str, int | float]:
    """Compute baseline plant geometry from target max power.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)

    Parameters
    ----------
    max_power_kw:
        Target plant max power in kW (e.g. 350_000 for a 350 MW plant).
    modular_stack_unit:
        Number of stacks grouped per train. Roberto's default is 50 (was 20 in
        earlier versions). Do not confuse with `OptimizationConfig.modular_stack_unit`
        in `app/services/mesh_generator.py`, which is the mesh-sampling resolution
        for the optimization grid, not the nominal-plant train size.
    max_cells_per_stack:
        Upper bound on cells per stack, enforced as a cap on the derived value.
    nominal_power_density_w_per_cm2:
        Target nominal power density. Drives the total electrode area required.

    Returns
    -------
    Dict with the same keys the reference engine produces (preserved verbatim
    so a future direct-swap remains trivial):
    `max_power_kW`, `stack_power_kW`, `n_trains`, `n_stacks_per_train`,
    `n_cells_per_stack`, `electrode_area_per_cell_cm2`.
    """
    # Physical model constants — part of Roberto's electrochemistry model, not
    # configuration knobs. Source: `total_electrode_area_distribution.py`.
    power_law_coeff: float = 2.3
    power_law_exponent: float = 0.5
    slope_cells_per_area: float = 0.1

    stack_power_kw: float = power_law_coeff * max_power_kw**power_law_exponent
    # Ceiling-division idiom from refcode: `int(-(-a // b))` == ceil(a / b).
    n_stacks: int = int(-(-max_power_kw // stack_power_kw))
    n_trains: int = int(-(-n_stacks // modular_stack_unit))
    n_stacks_per_train: float = round(n_stacks / n_trains, 0)

    total_electrode_area_cm2: float = (
        max_power_kw * 1000 / nominal_power_density_w_per_cm2
    )
    area_per_stack_cm2: float = total_electrode_area_cm2 / (
        n_stacks_per_train * n_trains
    )
    # Excel logic (Roberto 2026-05): A_cell = floor(sqrt(A_stack / slope)).
    electrode_area_per_cell_cm2: int = int(
        (area_per_stack_cm2 / slope_cells_per_area) ** 0.5
    )
    n_cells_per_stack: int = min(
        round(area_per_stack_cm2 / electrode_area_per_cell_cm2),
        max_cells_per_stack,
    )

    return {
        "max_power_kW": max_power_kw,
        "stack_power_kW": stack_power_kw,
        "n_trains": n_trains,
        "n_stacks_per_train": n_stacks_per_train,
        "n_cells_per_stack": n_cells_per_stack,
        "electrode_area_per_cell_cm2": electrode_area_per_cell_cm2,
    }
