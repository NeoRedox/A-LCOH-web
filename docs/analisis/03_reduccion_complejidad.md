# 03 — Reducción de Complejidad

**Fecha:** 2026-04-13 | **Propósito:** Identificar oportunidades concretas para simplificar el motor científico y el adapter layer, reduciendo la superficie de error antes de implementar la modalidad de optimización.

---

## 1. Antipatrón Principal: "Tuple Hell" — Retornos Posicionales de 14+ Elementos

### Dónde ocurre

| Función | Elementos en tupla | Archivo |
|---|---|---|
| `stacks_operation_method` | 14 | `modules/objects/Train_stacks.py:32-86` |
| `stacks_power_only` | 7 | `modules/objects/Train_stacks.py:88-117` |
| `BOP_balances` | 11 PFD records + 5 valores | `modules/BOP_energy_and_mass_balances.py` |
| `BOP_power_only` | 5 | `modules/BOP_energy_and_mass_balances.py` |

### Por qué es un problema para optimización

En modo optimización, estos retornos se propagan a través de 220 escenarios. Un índice incorrecto en una tupla produce resultados silenciosamente erróneos. Ejemplo actual del riesgo:

```python
# Plant_operation.py — ¿qué es Train_stacks_results_tuple[9]?
bop_power_consumption_list = BOP_balances(
    Train_stacks_results_tuple[3],   # ¿H2O_reacting? ¿H2O_inlet?
    Train_stacks_results_tuple[4],   # ¿H2O_inlet? ¿H2O_outlet?
    Train_stacks_results_tuple[5],   # ...
    Train_stacks_results_tuple[9],   # Temperature? Crossover?
    ...
```

El análisis de `analisis_optimizacion_codigo.md` ya documentó que **AP-3** (parámetros H2/O2 invertidos) y **AP-7** (argumentos de `Loading_loss_func` en orden incorrecto) son bugs activos causados por este patrón.

### Solución: NamedTuples

```python
from typing import NamedTuple

class StacksResult(NamedTuple):
    stacks_power_kW: float
    power_supply_kW: float
    stacks_and_ps_kW: float
    H2O_reacting_kg_h: float
    H2O_inlet_kg_h: float
    H2O_outlet_kg_h: float
    H2_reacting_kg_h: float
    O2_reacting_kg_h: float
    heat_released_kW: float
    temperature_outlet_C: float
    crossover_loss_kg_h: float
    net_H2_kg_h: float
    pct_H2_in_O2_before: float
    pct_H2_in_O2_after: float
```

**Beneficio:** Los callers acceden por nombre (`result.H2O_reacting_kg_h`) en vez de por índice (`result[3]`). Compatible con código existente (NamedTuple sigue siendo indexable).

**Esfuerzo:** Bajo. Cambio mecánico; no altera lógica ni resultados numéricos.

---

## 2. Duplicación Fast-Path / Slow-Path

### Dónde ocurre

El motor implementa un patrón de "dos velocidades" donde existe una versión rápida (para búsqueda binaria) y una completa (para resultado final). El patrón es correcto, pero la implementación **duplica código verbatim**:

| Fast-path | Slow-path | Líneas duplicadas | Archivo |
|---|---|---|---|
| `stacks_power_only` | `stacks_operation_method` | ~30 líneas | `Train_stacks.py` |
| `multistage_comp_power_only` | `multistage_comp` | ~20 líneas | `BOP_functions.py` |
| `BOP_power_only` | `BOP_balances` | ~15 líneas | `BOP_energy_and_mass_balances.py` |

### Riesgo concreto

Si se corrige un bug en `multistage_comp` (slow-path) pero no en `multistage_comp_power_only` (fast-path), la búsqueda binaria converge a un setpoint diferente del que el cálculo completo produce. Esto causa una **inconsistencia silenciosa** donde:
- La búsqueda binaria encuentra `j* = 1.5 A/cm²`
- El cálculo completo con `j* = 1.5` produce potencia diferente a la esperada
- El error se propaga al LCOH sin ningún warning

### Solución: Función compartida con flag

```python
def _stacks_core(self, current_density, *, full_output=False):
    """Cálculos compartidos entre fast-path y slow-path.
    
    Cyclomatic complexity: 2
    Algorithmic complexity: O(S) donde S = etapas de compresión
    """
    # Cálculos comunes (siempre ejecutados)
    cell_voltage = self.electrolysis_cell_obj.Cell_voltage_method(current_density)
    stacks_power = cell_voltage[0] * current_density * self._voltage_to_power
    heat = heat_generation_per_stack(...)
    hydro = hydrodynamic_flow_requirement_per_stack(...)
    
    if not full_output:
        return FastStacksResult(stacks_power, heat, hydro, ...)
    
    # Cálculos adicionales solo para full path
    crossover = self.electrolysis_cell_obj.H2_crossover_method(current_density)
    recombination = self.electrolysis_cell_obj.Recombination_method(current_density)
    return FullStacksResult(stacks_power, heat, hydro, crossover, recombination, ...)
```

**Beneficio:** Una sola fuente de verdad. Cualquier corrección aplica a ambos paths.

---

## 3. Conversión de Temperatura Dispersa (K ↔ C)

### Dónde ocurre

La conversión `T(K) = T(°C) + 273` se realiza en **al menos 5 lugares distintos**:

| Módulo | Variable de entrada | Conversión |
|---|---|---|
| `Cell_voltage_func` (`echem.py`) | `Temperature_of_Water_K` | Recibe K directamente |
| `BOP_balances` (`BOP_energy_and_mass_balances.py`) | `Operating_Temperature_C` | Suma 273 internamente |
| `H2_crossover_func` (`echem.py`) | `Temperature_of_Water_K` | Recibe K directamente |
| `Membrane.conductivity_method` | `operating_temperature_K` | Usa K directamente |
| `Catalyst.exchange_current_method` | `operating_temperature_K` | Usa K directamente |
| `stage2_cell_design.py` (app, línea 98) | `operating_temperature_C` | `+ 273` para crear objetos |
| `BOP_power_only` | `Operating_Temperature_C` | Suma 273 para densidad del agua |

### Riesgo

Un refactoring que cambie la unidad en una interfaz pero no en otra produce un error de 273 grados — un factor catastrófico en todos los cálculos termoquímicos (Arrhenius, Nernst, conductividad).

### Solución

Definir una unidad canónica (Kelvin) y convertir solo en la capa de presentación:

```python
# En objetos de dominio: siempre K
class PlantConfig:
    temperature_K: float  # Canónico

    @property
    def temperature_C(self) -> float:
        return self.temperature_K - 273.15
    
    @classmethod
    def from_celsius(cls, temp_c: float) -> PlantConfig:
        return cls(temperature_K=temp_c + 273.15)
```

---

## 4. `executor.py` — Re-ejecución Completa en Cada Step

### El problema

`StepExecutor._execute_pipeline` (líneas 178-279) re-ejecuta **todos los stages** desde el 1 hasta el solicitado:

```python
if target_step >= 1: s1_result = stage1_power_profile.run(...)
if target_step >= 2: s2_result = stage2_cell_design.run(...)
if target_step >= 3: s3_result = stage3_plant_design.run(...)
if target_step >= 4: s4_result = stage4_capex.run(...)
if target_step >= 5: s5_result = stage5_lcoh_scenario.run(...)
```

Para el wizard (un usuario editando paso a paso), esto es aceptable: el usuario espera ~10s por step.

Para optimización (220 escenarios, cada uno con 5 stages), esto significa **1,100 ejecuciones de pipeline** secuenciales sin ningún cacheo.

### Impacto en optimización

```
Sin cacheo:   220 × (S1 + S2 + S3 + S4 + S5)
Con cacheo:   1×S1 + 20×S2 + 220 × (S3 + S4 + S5)

Ahorro: 219 × S1 + 200 × S2 ≈ 219 × 100ms + 200 × 200ms = 62 segundos
```

### Solución

Para el modo optimización, el executor necesita un modo "batch" que:
1. Ejecute Stage 1 una vez y guarde el resultado
2. Ejecute Stage 2 una vez por combinación (membrana, presión) y cachee
3. Ejecute Stages 3-5 por cada geometría de la malla

Esto no requiere modificar el executor actual (que sigue sirviendo al wizard). Se crea un nuevo `OptimizationExecutor` que orquesta el batch.

---

## 5. `stage5_lcoh_scenario.py` (App) — Safety Break en 10,000h

### El problema

```python
# app/engine/stages/stage5_lcoh_scenario.py:84-85
if operation_time > 10000:
    break
```

Un stack PEM típico dura 30,000-87,000 horas antes de EOL. El safety break trunca la simulación a ~1.14 años de operación continua, lo que significa:

- La degradación calculada es **parcial** (solo los primeros 10,000h de ~50,000h)
- El LCOH calculado es **incorrecto** (no refleja el costo real de reemplazo de stacks)
- La comparación entre escenarios de optimización sería **inválida**

### Impacto en optimización

Si se ejecuta optimización con este safety break, **todos los escenarios** se truncan al mismo punto (10,000h), eliminando las diferencias de durabilidad entre membranas/presiones. La optimización pierde sentido: el eje principal de trade-off (eficiencia BOL vs durabilidad) queda anulado.

### Solución

Reemplazar el safety break arbitrario por una cota física razonable:

```python
MAX_LIFETIME_HOURS = electrolyzer_lifetime_years * 365 * 24  # e.g., 219,000h para 25 años
if operation_time > MAX_LIFETIME_HOURS:
    logger.warning("EOL not reached within project lifetime; truncating simulation")
    break
```

---

## 6. Estado Mutable Compartido de `plant_obj`

### El problema

`Plant_operation` contiene objetos `Catalyst` y `Membrane` que son **mutables** — sus atributos cambian en cada hora de simulación (degradación de loading, adelgazamiento de membrana, crecimiento de HFR).

En `executor.py:250-257`, el mismo `plant_obj` (creado en Stage 3) se pasa a Stage 5:

```python
s5_result = stage5_lcoh_scenario.run(
    s3_result["plant_operation_obj"],  # ← MUTADO durante Stage 5
    ...
)
```

La referencia (`Core/run_scenario.py:165`) usa `copy.deepcopy` antes de pasar a Stage 5. La app **no hace deepcopy** — depende de que el wizard no re-ejecute Stage 3 sin re-crear el objeto.

### Impacto en optimización

Si se reutiliza `plant_obj` entre escenarios sin deepcopy, el segundo escenario arranca con el catalizador degradado del primero. Esto produce resultados completamente incorrectos.

### Solución

Hacer `deepcopy` explícito antes de cada ejecución de Stage 5, o crear un nuevo `plant_obj` por escenario.

---

## 7. Resumen de Intervenciones por Impacto

| # | Intervención | Tipo | Impacto en Optimización | Esfuerzo |
|---|---|---|---|---|
| 1 | Corregir safety break 10,000h → lifetime completo | Correctitud | **Crítico** — sin esto, optimización no funciona | Bajo |
| 2 | Agregar `deepcopy` de `plant_obj` antes de Stage 5 | Correctitud | **Crítico** — sin esto, escenarios se contaminan | Bajo |
| 3 | NamedTuples para retornos de stacks/BOP | Legibilidad | **Alto** — reduce bugs por índice incorrecto | Bajo |
| 4 | Unificar fast-path/slow-path con función compartida | Mantenibilidad | **Alto** — elimina desincronización de bugs | Medio |
| 5 | Centralizar conversión K↔C | Seguridad | **Medio** — previene errores en refactoring | Medio |
| 6 | Crear `OptimizationExecutor` con cacheo | Performance | **Alto** — ahorra ~60s de cómputo redundante | Medio |
