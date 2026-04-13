#Search for CD.
#Binary search algorithm
from typing import Callable, Tuple

def search_cd(calculate_plant_power_method: Callable[[float], float], plant_power_input: float) -> Tuple[float, float]:
    """Binary search for operating current density matching target power.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(log n) where n = (j_max - j_min) / tolerance
    """

    j_min_operating = 0.1
    j_max = 3.6
    tolerance = 5e-2
    max_iter = 20

    # Check minimum power
    power_at_min = calculate_plant_power_method(j_min_operating)
    #print(plant_power_input,power_at_min)

    if plant_power_input < power_at_min:
        # Electrolyzer OFF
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

        #print(power_mid,plant_power_input)

    searched_current_density = 0.5 * (j_low + j_high)
    searched_plant_power = calculate_plant_power_method(searched_current_density)

    return searched_current_density, searched_plant_power

