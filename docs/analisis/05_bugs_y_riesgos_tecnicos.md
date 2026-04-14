# 05 — Bugs Conocidos y Riesgos Técnicos

**Fecha:** 2026-04-13 | **Propósito:** Catalogar todos los bugs conocidos, riesgos latentes y deuda técnica que impactan directamente la implementación del modo de optimización. Cada item incluye su efecto específico en la malla de 220 escenarios.

---

## 1. Bugs Activos — Afectan Resultados Numéricos

### BUG-01: Argumentos de `Loading_loss_func` en Orden Incorrecto (CRÍTICO)

**Ubicación:** `modules/objects/Catalyst.py` → llamada a `Loading_loss_func` de `echem.py`
**Documentado en:** `analisis_optimizacion_codigo.md`, sección AP-7
**Severidad:** CRÍTICA — afecta el cálculo de degradación del catalizador en cada hora de simulación

**El problema:**
```python
# Firma de Loading_loss_func en echem.py:
def Loading_loss_func(peak_loss_rate, potential_step_dissolution,
                      Anode_overpotential, time_interval_h,
                      current_density, previous_current_density):

# Llamada en Catalyst.loading_loss_method:
loading_loss = Loading_loss_func(
    self.peak_loss_rate,
    self.potential_step_dissolution,
    time_interval_h,          # ← posición 3: debería ser Anode_overpotential
    current_density,          # ← posición 4: debería ser time_interval_h
    previous_current_density, # ← posición 5: debería ser current_density
    Anode_overpotential)      # ← posición 6: debería ser previous_current_density
```

Los argumentos 3-6 están rotados. `time_interval_h` (típicamente 1.0) se usa donde debería ir `Anode_overpotential` (típicamente 0.3-0.5 V), y viceversa.

**Efecto en optimización:** La tasa de disolución del catalizador se calcula con parámetros incorrectos. Esto cambia cuándo se alcanza el EOL del stack, lo que afecta el número de reemplazos de stack, que es uno de los componentes principales del LCOH. **Todos los escenarios de la malla tienen este error**, por lo que la comparación relativa puede seguir siendo válida (sesgo constante), pero el LCOH absoluto es incorrecto.

**Estado de corrección:** El test `test_regression_echem.py:test_loading_loss_matches_direct_call` verifica este comportamiento. El plan de optimización (`2026-03-10-base-refcode-optimization-impl.md`, Task 3) lista esta corrección como P1.

---

### BUG-02: `NameError` en `H2_recombination_func` para Catalizador "Amplifier"

**Ubicación:** `modules/echem.py:155` (referencia)
**Documentado en:** `analisis_optimizacion_codigo.md`, sección M-3; `Arquitectura.md`, sección 9 bug #1
**Severidad:** ALTA — crash en tiempo de ejecución

**El problema:**
```python
# echem.py, rama "Amplifier"
elif catalyst_name == "Amplifier":
    kinetic_constant = 6.0
    recombination_catalyst_thickness = _PLAT_SPEC_VOL * initial_loading
    # ← initial_loading NO está definida en el scope de H2_recombination_func
```

Si un escenario de optimización usa el catalizador "Amplifier" (posible con "Defended Iridium"), la función lanza `NameError` y el escenario falla.

**Efecto en optimización:** Si la malla incluye escenarios con "Defended Iridium" (que internamente usa "Amplifier" para la capa de recombinación), esos escenarios crashean. El modo optimización debe ser robusto ante fallos de escenarios individuales — actualmente no hay manejo de este caso.

---

### BUG-03: BOL Yearly Hydrogen Calculado con Costo en vez de Producción

**Ubicación:** `app/engine/stages/stage3_plant_design.py:80-84`
**Documentado en:** Comentario inline en el código de la app

**El problema:**
```python
# stage3_plant_design.py (app, líneas 80-84)
# Reference code uses accumulated cost * 365 (appears to be a bug using cost
# instead of hydrogen, but we replicate it as ground truth)
bol_yearly_hydrogen_production = (
    bol_list_of_dict[-1]["Accumulated electricity cost ($USD)"] * 365
)
```

Se usa el **costo acumulado de electricidad** (en $USD) multiplicado por 365 para estimar la producción anual de H₂. Debería usar `"Accumulated hydrogen generation (kg H2)"`.

**Efecto en optimización:** Este valor se pasa a `economics.py` como `BOL_yearly_hydrogen_production` y se usa para calcular el denominador del LCOH. Si el costo de electricidad varía entre escenarios (porque diferentes geometrías consumen distinta potencia), este bug introduce una distorsión no uniforme en la comparación entre escenarios.

---

### BUG-04: Safety Break en 10,000h Trunca Simulación

**Ubicación:** `app/engine/stages/stage5_lcoh_scenario.py:84-85`
**Detallado en:** Análisis 02, sección 7; Análisis 03, sección 5

```python
if operation_time > 10000:
    break
```

**Efecto en optimización:** Con stacks que duran 30,000-87,000h, todos los escenarios se truncan al mismo punto. Las diferencias de durabilidad entre membranas (el eje principal de optimización) quedan anuladas. **Este bug invalida completamente el modo optimización.**

---

## 2. Bugs Latentes — No Manifestados Actualmente

### LAT-01: Loop `while True` sin Cota Máxima en Stage 5 (Referencia)

**Ubicación:** `modules/stage_5_LCOH_scenario.py:38` (referencia)
**Documentado en:** `Arquitectura.md`, sección 9 bug #2

La referencia no tiene ni cota máxima ni safety break. Con parámetros extremos (catalizador muy resistente, membrana gruesa), las condiciones de EOL podrían nunca cumplirse, produciendo un loop infinito.

**Efecto en optimización:** Un solo escenario con loop infinito bloquea toda la malla. La implementación necesita tanto una cota máxima razonable (lifetime × 8760h) como timeout por escenario.

### LAT-02: `Membrane.FRR_list` — Inconsistencia de Tipos (ndarray vs list)

**Ubicación:** `modules/objects/Membrane.py`
**Documentado en:** `2026-03-10-base-refcode-optimization-design.md`, Bug 3

`FRR_list` se crea como `numpy.ndarray` pero después de un `numpy.insert` se convierte silenciosamente a `list`. Las operaciones posteriores (`round()`, indexación) se comportan diferente en ndarray vs list para edge cases (e.g., índice fuera de rango retorna diferente error).

### LAT-03: Clave Duplicada en `scenario_compilation_dict`

**Ubicación:** `Core/run_scenario.py:136-138`
**Documentado en:** `Arquitectura.md`, sección 9 bug #3

```python
scenario_compilation_dict["Electricity BOL yearly energy consumption (kWh/year)"] = value_1
# ... más abajo ...
scenario_compilation_dict["Electricity BOL yearly energy consumption (kWh/year)"] = value_2
```

La segunda asignación sobreescribe la primera silenciosamente. En el CSV de compilación de la malla, una de las dos métricas se pierde.

---

## 3. Riesgos Técnicos para la Implementación de Optimización

### RIESGO-01: Estado Mutable de `plant_obj` entre Escenarios

**Detallado en:** Análisis 03, sección 6

Si se reutiliza `plant_obj` entre escenarios de la malla sin `deepcopy`, los objetos `Catalyst` y `Membrane` retienen la degradación del escenario anterior. El segundo escenario arrancaría con un catalizador parcialmente degradado.

**Mitigación:** `deepcopy` obligatorio antes de cada ejecución de Stage 5, o creación de nuevo `plant_obj` por escenario (más seguro pero más lento por la re-ejecución de Stage 3).

### RIESGO-02: `sys.path` Manipulation

**Ubicación:** `app/engine/stages/_engine_imports.py:20-30`

```python
def setup_engine_path() -> str:
    # Adds engine base path to sys.path if not already present
```

El motor de referencia se importa dinámicamente via `sys.path`. Si dos escenarios se ejecutan en paralelo (Celery workers), podrían importar módulos de diferentes versiones si `sys.path` se manipula concurrentemente.

**Mitigación:** Cada worker debe tener su propio `sys.path` setup (lo cual es natural con procesos separados de Celery). No usar threads para paralelismo de escenarios.

### RIESGO-03: Acumulación de Memoria en `operation_simulation_log`

**Documentado en:** `analisis_optimizacion_codigo.md`, sección M-2

Cada hora agrega un dict con ~28 claves al log. Para H=50,000h: ~100 MB en RAM por escenario.
Para 220 escenarios secuenciales: el GC de Python debería liberar memoria entre escenarios, pero si se ejecutan en paralelo con 4 workers: 4 × 100 MB = 400 MB simultáneos solo en logs.

**Mitigación:** Liberar `operation_simulation_log` después de calcular `yearly_balances`. En modo optimización, solo se necesitan los KPIs finales (LCOH, NAV), no el log completo de cada escenario.

### RIESGO-04: Fallo de un Escenario Individual

Si un escenario de la malla falla (exception no capturada, timeout, OOM), ¿qué pasa con los demás?

**En referencia:** No hay manejo de errores. Un fallo aborta toda la optimización.

**Requerimiento para la app:** Try/catch por escenario. Si un escenario falla, registrar el error y continuar con los demás. Al final, reportar cuántos escenarios completaron vs fallaron.

### RIESGO-05: Concurrencia en Acceso a CSVs de `Model Database Input/`

Stage 2 y Stage 4 leen CSVs de catálogos de materiales (`Membrane Library/`, `Catalyst Library/`, `CAPEX library/`). Si múltiples workers leen los mismos archivos simultáneamente, no hay race condition (son reads), pero el overhead de I/O puede ser significativo.

**Mitigación:** Cargar los CSVs una vez en memoria compartida al inicio de la optimización y pasarlos como parámetro a cada escenario.

---

## 4. Matriz de Impacto: Bug × Impacto en Optimización

| Bug | Afecta LCOH Absoluto | Afecta Comparación Relativa | Bloquea Optimización | Prioridad de Fix |
|---|---|---|---|---|
| BUG-01 (Loading_loss args) | Sí | Probablemente no (sesgo constante) | No | P1 — corregir antes de producción |
| BUG-02 (NameError Amplifier) | N/A (crash) | N/A | Sí, si malla incluye Amplifier | P0 — fix o excluir de malla |
| BUG-03 (H₂ vs cost) | Sí | Sí (distorsión no uniforme) | No, pero distorsiona resultados | P0 — corregir |
| BUG-04 (Safety break 10,000h) | Sí (trunca) | Sí (elimina eje de durabilidad) | **Sí** | **P0 — bloqueante** |
| LAT-01 (while True sin cota) | N/A (cuelga) | N/A | Sí, si un escenario cuelga | P0 — agregar cota |
| LAT-02 (FRR_list types) | Improbable | No | Improbable | P2 |
| LAT-03 (clave duplicada) | No | No (solo afecta reporte) | No | P3 |

---

## 5. Plan de Estabilización Pre-Optimización

Antes de implementar cualquier lógica de optimización, estos bugs deben resolverse:

### Bloque 0 — Bloqueantes (sin esto, optimización es imposible)

1. **Reemplazar safety break 10,000h** por cota basada en lifetime: `electrolyzer_lifetime_years × 8760`
2. **Agregar timeout por escenario** para proteger contra loop infinito (LAT-01)
3. **Corregir BUG-03** (H₂ vs cost en BOL yearly production)

### Bloque 1 — Correctitud (sin esto, resultados son incorrectos)

4. **Corregir BUG-01** (Loading_loss_func argument order)
5. **Corregir BUG-02** (NameError en Amplifier) o excluir "Amplifier" de la malla
6. **Agregar deepcopy** de plant_obj antes de Stage 5

### Bloque 2 — Robustez (sin esto, la malla es frágil)

7. **Try/catch por escenario** con logging de fallos
8. **Validar coherencia** entre `plant_max_kW` y geometría del plant_obj
9. **Agregar cota máxima al loop** de Stage 5 en referencia
