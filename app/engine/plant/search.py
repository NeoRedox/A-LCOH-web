"""Binary search for the operating current density matching a power target.

Port of docs/reference_code/A-LCOH-software/modules/Current_density_search_agorithm.py
(Roberto). Function name search_cd preserved verbatim.
"""
from __future__ import annotations

from collections.abc import Callable


def search_cd(
    calculate_plant_power_method: Callable[[float], float],
    plant_power_input: float,
) -> tuple[float, float]:
    """Binary search for the current density (A/cm²) that matches plant_power_input.

    Returns (current_density, plant_power_at_cd). Returns (0.0, 0.0) when
    plant_power_input is below the minimum operating power.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(log(1/tolerance)) = O(1) for fixed tolerance
    """
    j_min_operating: float = 0.2
    j_max: float = 3.8
    tolerance: float = 5e-2
    max_iter: int = 20

    power_at_min = calculate_plant_power_method(j_min_operating)

    if plant_power_input < power_at_min:
        return 0.0, 0.0

    j_low = j_min_operating
    j_high = j_max

    for _ in range(max_iter):
        j_mid = 0.5 * (j_low + j_high)
        power_mid = calculate_plant_power_method(j_mid)

        if abs(power_mid - plant_power_input) < tolerance:
            return j_mid, power_mid

        if power_mid < plant_power_input:
            j_low = j_mid
        else:
            j_high = j_mid

    searched_current_density = 0.5 * (j_low + j_high)
    searched_plant_power = calculate_plant_power_method(searched_current_density)
    return searched_current_density, searched_plant_power
