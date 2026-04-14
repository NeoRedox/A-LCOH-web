# 04 — Gestión de Parámetros

**Fecha:** 2026-04-13 | **Propósito:** Inventario exhaustivo de valores hardcodeados, acoplamiento entre parámetros, inconsistencias de constantes físicas, y defaults duplicados. Evaluar su impacto en la implementación del modo de optimización.

---

## 1. Inventario de Valores Hardcodeados

### 1.1 Constantes Físicas Duplicadas

| Constante | Valor 1 | Ubicación 1 | Valor 2 | Ubicación 2 | Diferencia |
|---|---|---|---|---|---|
| `_FARADAY` | 96,485.0 | `echem.py` | 96,485.0 | `BOP_functions.py`, `Train_stacks.py` | 0% — pero 3 copias |
| `_WATER_CP` | 4.2 kJ/kg·K | `BOP_functions.py` | 4.184 kJ/kg·K | `BOP_energy_and_mass_balances.py` | **0.38%** |
| `_COP` | 5.0 (`_COP_REFRIG`) | `BOP_functions.py` | 4.5 (`_COP_FACTOR`) | `BOP_energy_and_mass_balances.py` | **10%** |
| `_FARADAY` | 96,485 | `echem.py` (ref) | 96,485 | `output_extractor.py:450` (app) | 0% — pero 4ta copia |

**Impacto en optimización:** Los escenarios que comparan membranas a distintas presiones dependen del balance térmico (BOP). La inconsistencia del Cp del agua (4.2 vs 4.184) introduce un sesgo del 0.38% en el cálculo de calor removido por el chiller, que se propaga al consumo energético BOP y finalmente al LCOH. Este sesgo es **constante** (no varía entre escenarios), por lo que no invalida la comparación relativa, pero sí el valor absoluto del LCOH.

La inconsistencia del COP (5.0 vs 4.5, 10%) es más preocupante: el fast-path usa COP=4.5 para la búsqueda binaria, pero el enfriamiento del compresor usa COP=5.0. Si estos representan equipos distintos (chiller principal vs intercooler), el naming es ambiguo.

### 1.2 Parámetros de Negocio Hardcodeados

| Parámetro | Valor | Ubicación | Exposición al usuario |
|---|---|---|---|
| Downtime cost | $5 USD/kg | `yearly_operation.py:18` | **No** — no parametrizable |
| Catalyst markup | 1.3× | `stage4_capex.py:63` (app) | **No** |
| Defender loading | 0.1 mg/cm² | `stage4_capex.py:86` (app) | **No** |
| BOP labor factor | 0.0 | `stage4_capex.py:166` (app) | **No** |
| Installation factor | 0.12 | `stage4_capex.py:168` (app) | **No** |
| Site prep factor | 0.02 | `stage4_capex.py:169` (app) | **No** |
| Permitting factor | 0.15 | `stage4_capex.py:170` (app) | **No** |
| Contingency factor | 0.15 | `stage4_capex.py:171` (app) | **No** |
| Engineering factor | 0.10 | `stage4_capex.py:172` (app) | **No** |
| O&M power-law coef | 30 | `stage4_capex.py:182` (app) | **No** |
| O&M power-law exp | -0.05 | `stage4_capex.py:182` (app) | **No** |
| Water content lambda | 22 | `stage2_cell_design.py:128` (app) | **No** |
| OCV estándar | 1.23 V | `stage2_cell_design.py:190` (app) | **No** |
| Stack replacement downtime default | 336h (ref) / 48h (app) | `yearly_operation.py:4` / `stage5_lcoh_scenario.py:53` | **Sí** (vía JSON) |

**Impacto en optimización:** Estos parámetros **no varían entre escenarios de la malla** (son constantes del proyecto, no variables de optimización). Sin embargo, el downtime cost ($5/kg) y los factores de instalación afectan significativamente el LCOH absoluto. Si un usuario premium quiere optimizar con un contexto de costos diferente, no puede hacerlo sin modificar código.

### 1.3 Parámetros de la Malla de Optimización Hardcodeados

| Parámetro | Valor | Ubicación (referencia) |
|---|---|---|
| `membrane_mesh` | `["Nafion 212", "Gore 80", "Nafion 115", "Nafion 117"]` | `simulation_driver.py:72` |
| `cathode_pressure_full_mesh` | `[1, 15, 30, 45, 60, 75, 90]` | `simulation_driver.py:74` |
| `power_density_range_min` | 2 W/cm² | `electrode_area_optimization_mesh_loop.py:9` |
| `power_density_range_max` | 10.2 W/cm² | `electrode_area_optimization_mesh_loop.py:10` |
| `stacks_mesh_cases_n` | 11 | `electrode_area_optimization_mesh_loop.py:11` |
| `modular_stack_unit` | 25 | `electrode_area_optimization_mesh_loop.py:14` |

**Impacto:** Estos definen el espacio de búsqueda. Si se implementa como feature web, deberían ser configurables por el usuario (al menos las membranas y presiones). El rango de densidad de potencia y el número de puntos de malla podrían tener defaults razonables pero ser overridables.

---

## 2. Acoplamiento de Parámetros

### 2.1 Cadena de Dependencias Stage 3 → Stage 5

```
electrode_area_cm2 ──┐
n_cells_per_stack ───┤
n_stacks_per_train ──┼── Train_stacks.__init__ → pre-computa 6 constantes de escala
n_trains ────────────┤
                     ↓
              Plant_operation.__init__
                     │
                     ├── stacks_per_train_obj.stacks_operation_method()
                     │     → retorna tupla de 14 elementos
                     │     → alimenta BOP_balances()
                     │
                     └── hourly_operation_method()  ← llamado 50,000 veces en Stage 5
                           → iterate_plant_setpoint_method()
                                → search_cd()
                                     → calculate_plant_power_method()
                                          → stacks_power_only() + BOP_power_only()
```

**El acoplamiento crítico:** Los 4 parámetros geométricos (electrode_area, n_cells, n_stacks, n_trains) se inyectan una sola vez en `Train_stacks.__init__` y se pre-computan como constantes de escala. Si se quisiera hacer una optimización que varíe estos parámetros **sin re-crear el objeto**, no es posible — el objeto es inmutable después de la construcción.

**Implicación para optimización:** Cada punto de la malla geométrica (11 puntos) requiere instanciar un nuevo `Train_stacks` + `Plant_operation`. Esto es correcto y no es un problema de rendimiento (la instanciación es O(1)), pero **sí requiere que el código de optimización gestione correctamente el ciclo de vida de estos objetos**.

### 2.2 Stage 4 recibe `Plant_obj` + `plant_max_capacity_input_kw` por separado

```python
# stage4_capex.py (app, líneas 19-20)
def run(engine_base_path: str, plant_obj: Any, plant_max_capacity_input_kw: float):
```

`plant_obj` contiene toda la información de geometría (n_trains, n_stacks, area, etc.) y `plant_max_capacity_input_kw` proviene de Stage 1. Estos dos argumentos pueden ser inconsistentes si alguien los pasa de fuentes diferentes.

**Ejemplo del riesgo:**
```python
# Si max_power viene de Stage 1 (3500 kW) pero plant_obj es de Stage 3
# con n_trains=2 (porque la malla cambió la geometría), el cálculo de
# cost_per_kW usa 3500 kW como denominador pero el objeto tiene
# stacks dimensionados para una fracción de esa potencia.
```

En la referencia, esto funciona porque `plant_max_capacity_input_kw` siempre es la potencia máxima del perfil de Stage 1, que es constante. Pero si en el futuro se quisiera optimizar también la potencia, esta inconsistencia sería un bug.

### 2.3 Defaults que Difieren entre Módulo y JSON

| Parámetro | Default en módulo | Default en JSON/app | Factor |
|---|---|---|---|
| `stack_replacement_downtime_h` | 336h (14 días) en `yearly_operation.py` | 48h (2 días) en app | **7×** |
| `membrane_eol_pct` | 0.30 en `stage_5_LCOH_scenario.py` | 0.30 en app | OK |
| `efficiency_degradation_pct` | 0.10 en referencia | 0.10 en app | OK |

El default de downtime es particularmente peligroso: si alguien llama `yearly_balances()` directamente sin pasar el parámetro, obtiene 14 días en vez de 2 días de downtime por reemplazo de stack. Esto cambia significativamente el LCOH (más downtime = menos producción de H₂ = LCOH más alto).

---

## 3. Inconsistencias que Afectan la Malla de Optimización

### 3.1 `_WATER_CP` con dos valores (R-4)

**Dónde se manifiesta en optimización:**

El fast-path (`BOP_power_only`) y el slow-path (`BOP_balances`) usan el mismo Cp (4.184). Pero `heat_generation_per_stack` (que alimenta a ambos) usa Cp=4.2.

```
Calor generado por stack:
  Q = m_dot × 4.2 × ΔT   ← BOP_functions.py

Calor removido por chiller:
  Q_cool = m_dot × 4.184 × ΔT  ← BOP_energy_and_mass_balances.py

Discrepancia: el chiller "no remove" el 0.38% del calor que el stack genera.
```

En modo optimización, esto significa que la potencia BOP calculada es ligeramente optimista (el chiller consume menos energía de la que debería). El sesgo es constante (0.38%), por lo que no distorsiona la comparación relativa entre escenarios, pero contamina el LCOH absoluto.

### 3.2 COP del chiller vs COP del intercooler (R-4 bis)

```python
# BOP_functions.py
_COP_REFRIG = 5.0  # usado en enfriamiento del compresor

# BOP_energy_and_mass_balances.py
_COP_FACTOR = 4.5  # usado en chiller principal
```

Si representan equipos distintos, el naming es correcto pero ambiguo. Si representan el mismo equipo, hay un error del 10% en uno de los dos paths.

**Impacto en optimización:** La presión catódica es una variable de la malla. A presiones altas, el compresor multietapa domina el consumo BOP. Un COP incorrecto sesga los escenarios de alta presión respecto a los de baja presión, distorsionando la selección del óptimo.

---

## 4. Parámetros Necesarios para el Modo Optimización (No Existen)

Para implementar la modalidad de optimización, la app necesita **nuevos parámetros** que actualmente no existen en ninguna parte:

| Parámetro | Tipo | Default sugerido | Descripción |
|---|---|---|---|
| `run_optimization` | bool | False | Activar modo optimización |
| `optimization_objective` | enum | "LCOH" | "LCOH" (minimizar) o "NAV" (maximizar) |
| `membrane_candidates` | list[str] | Todas disponibles en BD | Membranas a evaluar en la malla |
| `pressure_range_bar` | list[float] | [1, 15, 30, 45, 60, 75, 90] | Presiones catódicas a evaluar |
| `power_density_range` | tuple[float, float] | (2.0, 10.2) | Rango de densidad de potencia W/cm² |
| `mesh_points` | int | 11 | Puntos en la malla geométrica |
| `modular_stack_unit` | int | 25 | Granularidad de agrupación de stacks |

Estos parámetros deberían:
1. Tener defaults razonables (replicando la referencia)
2. Ser editables por el usuario premium en la UI
3. Persistirse en la BD como parte del escenario (para reproducibilidad)
4. Validarse antes de la ejecución (e.g., presiones ≤ plant_pressure_target)

---

## 5. Propuesta de Centralización

### 5.1 `constants.py` — Constantes Físicas

```python
"""Constantes físicas compartidas por todos los módulos del motor.

Fuente de verdad única. Cada constante incluye:
- Valor con precisión conocida
- Unidades
- Referencia bibliográfica o source
"""
FARADAY: float = 96_485.332_12  # C/mol (CODATA 2018)
WATER_CP: float = 4.184         # kJ/kg·K (a 25°C, 1 atm)
WATER_MW: float = 18.015        # g/mol
H2_MW: float = 2.016            # g/mol
O2_MW: float = 32.0             # g/mol
GAS_CONSTANT: float = 8.314     # J/(mol·K)
```

### 5.2 `defaults.py` — Defaults de Negocio

```python
"""Defaults de negocio configurables.

Estos NO son constantes físicas — son supuestos de negocio
que pueden cambiar entre proyectos o regiones.
"""
DOWNTIME_COST_USD_PER_KG: float = 5.0
CATALYST_MARKUP: float = 1.3
INSTALLATION_FACTOR: float = 0.12
SITE_PREP_FACTOR: float = 0.02
PERMITTING_FACTOR: float = 0.15
CONTINGENCY_FACTOR: float = 0.15
ENGINEERING_FACTOR: float = 0.10
OM_POWER_LAW_COEFF: float = 30.0
OM_POWER_LAW_EXPONENT: float = -0.05
STACK_REPLACEMENT_DOWNTIME_H: int = 48
```

### 5.3 `optimization_defaults.py` — Defaults del Modo Optimización

```python
"""Defaults para la malla de optimización.

Configurables por el usuario premium.
"""
DEFAULT_MEMBRANE_MESH: list[str] = [
    "Nafion 212", "Gore 80", "Nafion 115", "Nafion 117",
]
DEFAULT_PRESSURE_MESH_BAR: list[float] = [1, 15, 30, 45, 60, 75, 90]
DEFAULT_POWER_DENSITY_RANGE: tuple[float, float] = (2.0, 10.2)
DEFAULT_MESH_POINTS: int = 11
DEFAULT_MODULAR_STACK_UNIT: int = 25
```

---

## 6. Tabla Resumen

| Categoría | Hallazgos | Impacto en Optimización | Acción |
|---|---|---|---|
| Constantes duplicadas | `_FARADAY` en 3+ archivos | Riesgo de divergencia futura | Centralizar en `constants.py` |
| Constantes inconsistentes | `_WATER_CP` (4.2 vs 4.184), `_COP` (5.0 vs 4.5) | Sesgo en LCOH absoluto; COP distorsiona comparación a alta presión | Unificar valores |
| Defaults divergentes | `stack_replacement_downtime_h` (336h vs 48h) | 7× error si se llama sin parámetro | Centralizar en `defaults.py` |
| Parámetros de malla hardcodeados | Membranas, presiones, power density | No configurable por usuario | Exponer como inputs del modo optimización |
| Parámetros de negocio hardcodeados | 10+ factores de costo en stage4 | No afecta comparación relativa, sí LCOH absoluto | Mover a `defaults.py`, eventual exposición en UI |
| Acoplamiento `plant_obj` + `max_kW` | Dos fuentes de verdad para potencia | Riesgo de inconsistencia si se varía potencia | Derivar max_kW del plant_obj o validar coherencia |
