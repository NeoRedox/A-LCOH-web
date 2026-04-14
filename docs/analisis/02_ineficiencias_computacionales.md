# 02 — Ineficiencias Computacionales

**Fecha:** 2026-04-13 | **Propósito:** Identificar hotspots de rendimiento, cálculos redundantes y loops costosos en el motor científico, con foco en el impacto que tendrán al ejecutar ~220 escenarios en modo optimización.

---

## 1. Presupuesto Computacional del Modo Optimización

Para un run de optimización típico:
- **220 escenarios** (4 membranas × ~5 presiones × 11 geometrías)
- Cada escenario ejecuta **stages 1-5 completos**
- Stage 5 simula **~50,000 horas** (vida útil de un stack antes de EOL)
- Cada hora de Stage 5 ejecuta: búsqueda binaria (≤20 iteraciones) + cálculo completo

**Operaciones elementales totales estimadas:**
```
Por hora de simulación:
  búsqueda binaria:  20 × Cell_voltage + 20 × BOP_power_only = 40 evaluaciones
  cálculo completo:   1 × stacks_operation + 1 × BOP_balances  =  2 evaluaciones
  Total/hora: ~42 evaluaciones de funciones core

Por escenario:
  50,000 h × 42 = 2,100,000 evaluaciones

Por optimización completa:
  220 × 2,100,000 = 462,000,000 evaluaciones de Cell_voltage_func + BOP
```

Con el motor actual (no vectorizado), esto puede tomar **horas**. Identificar y eliminar ineficiencias es prerequisito para una optimización usable.

---

## 2. Hotspot #1: Doble Evaluación de Planta por Hora (CRÍTICO)

**Ubicación:** `Plant_operation.hourly_operation_method` (referencia: `modules/objects/Plant_operation.py`)
**Referenciado en:** `docs/reference_code/A-LCOH-software/docs/analisis_optimizacion_codigo.md`, sección R-1

### El problema

Cada hora de simulación evalúa la planta **dos veces**:

1. **Búsqueda binaria** (`iterate_plant_setpoint_method` → `search_cd`):
   - Llama `calculate_plant_power_method` hasta 20 veces
   - Cada llamada evalúa: `stacks_power_only` + `BOP_power_only`
   - La **última iteración** converge al setpoint `j*` correcto
   - **Resultado: se descarta todo** excepto `j*`

2. **Cálculo completo** (post-convergencia):
   - Re-evalúa `stacks_operation_method(j*)` desde cero
   - Re-evalúa `BOP_balances(j*)` desde cero
   - Recalcula `Cell_voltage_func`, `heat_generation`, `hydrodynamic_flow` — todo idéntico al resultado final de la búsqueda

### Cuantificación del desperdicio

```
Por hora:
  Cell_voltage_func evaluada:   20 (búsqueda) + 1 (full path) = 21 veces
  BOP_power evaluada:           20 (búsqueda) + 1 (full path) = 21 veces
  La evaluación #21 repite exactamente la #20 (convergida)

  Desperdicio: 1 evaluación redundante completa por hora
  En Stage 5 (50,000h): 50,000 evaluaciones redundantes
  En optimización (220 escenarios): 11,000,000 evaluaciones redundantes
```

### Solución

Guardar los resultados intermedios de la última iteración de `search_cd` y pasarlos al cálculo completo. El fast-path (`stacks_power_only`) calcula casi todo lo que el full-path necesita — excepto crossover y recombination.

**Ahorro estimado:** ~5% del tiempo total de Stage 5 (modesto por evaluación, pero multiplicado por 220 escenarios).

---

## 3. Hotspot #2: Loop `yearly_balances` — O(H·Y) con 219,000 Iteraciones

**Ubicación:** `modules/yearly_operation.py`, función `yearly_balances`
**Referenciado en:** `docs/reference_code/A-LCOH-software/docs/2026-02-09_13-00_Analisis_Complejidad.md`, sección 1

### El problema

```python
# yearly_operation.py — loop principal
for hour in range(electrolyzer_lifetime_years * 365 * 24):
    cycle_time = hour % (stack_EOL_time + stack_replacement_downtime_h)
    # lookup en record_log[cycle_time]
    # acumulación manual de H2, energía, costos
    # detección de reemplazo de stack (cycle_time == 0)
    # detección de downtime (cycle_time >= stack_EOL_time)
```

Para 25 años: `25 × 365 × 24 = 219,000 iteraciones`. Cada iteración hace un lookup por índice en `record_log` (lista de dicts) y acumula valores en contadores Python escalares.

### Por qué es lento

- **Loop Python puro** sobre 219K iteraciones: overhead de interpretador (~500ns/iter = 110ms solo en overhead de loop).
- **Lookup en lista de dicts por índice:** `record_log[cycle_time]` → acceso O(1) pero con overhead de dict key access por cada campo.
- **Detección de año:** `if (hour > 0 and hour % 8760 == 0)` — branch en cada iteración.
- **.loc en DataFrame dentro del loop** (en versiones previas) añade overhead adicional.

### Cuantificación

```
Por escenario:  219,000 iteraciones × ~2μs/iter ≈ 440ms
Por optimización (220 escenarios): 220 × 440ms ≈ 97 segundos SOLO en yearly_balances
```

### Solución: Vectorización NumPy

```python
# Concepto: reemplazar el loop por operaciones vectoriales
hours = np.arange(lifetime_years * 365 * 24)
cycle_times = hours % (eol_time + downtime)
is_operating = (cycle_times > 0) & (cycle_times < eol_time)
is_replacement = cycle_times == 0

# Mapear valores del log usando cycle_time como índice
h2_per_hour = np.where(is_operating, log_h2_array[cycle_times], 0)
energy_per_hour = np.where(is_operating, log_energy_array[cycle_times], 0)

# Agregar por año
years = hours // 8760
yearly_h2 = np.bincount(years, weights=h2_per_hour, minlength=lifetime_years)
```

**Ahorro estimado:** 50-100× speedup (de 440ms a 4-8ms por escenario).

---

## 4. Hotspot #3: Stage 1 Re-ejecutado 220 Veces Idénticamente

**Ubicación:** `app/engine/stages/stage1_power_profile.py` (app) / `modules/stage_1_power_profile.py` (referencia)

### El problema

En modo optimización, **todos los escenarios usan el mismo perfil de potencia**. Sin embargo:

- En referencia: `run_scenario_func` se llama 220 veces, cada una re-ejecuta Stage 1 internamente.
- En app: `_execute_pipeline` siempre ejecuta desde Stage 1 (`if target_step >= 1`).

Stage 1 con perfil CSV yearly (8,760 puntos):
- Lee CSV bytes
- Detecta resolución temporal
- Aplica softening mensual (groupby + merge)
- Construye 8,760 tuplas

**Costo:** ~50-100ms por ejecución × 220 = 11-22 segundos desperdiciados.

### Solución

Cachear el resultado de Stage 1 y reutilizarlo para todos los escenarios de la malla. En la app, esto es natural: Stage 1 ya está persistido en BD cuando el usuario lo ejecuta en el wizard.

---

## 5. Hotspot #4: Stage 2 Repetido para Misma Combinación Membrana+Presión

**Ubicación:** `app/engine/stages/stage2_cell_design.py`

### El problema

En la malla de optimización:
- 4 membranas × ~5 presiones = **~20 combinaciones únicas** de Stage 2
- Pero se ejecuta **220 veces** (11 geometrías por combinación)
- Las 11 geometrías de una misma combinación membrana+presión producen **el mismo resultado de Stage 2**

Stage 2 genera:
- Curva de polarización (1,500 iteraciones de `Cell_voltage_func`)
- Curva de crossover (16 iteraciones de `H2_crossover_func`)
- Objetos Membrane, Catalyst, Electrolysis_cell

**Costo:** ~200ms por ejecución × 200 ejecuciones redundantes = 40 segundos desperdiciados.

### Solución

Cache por clave `(membrane_name, catalyst_name, temperature, pressure, loading, recombination)`. De las 220 ejecuciones, solo 20 son únicas.

---

## 6. Hotspot #5: Construcción de DataFrame con `.loc` en Loops

**Ubicación:** Múltiples archivos del motor de referencia

### El problema

La referencia usa el antipatrón `.loc[len(df)] = new_row` dentro de loops:

| Archivo | Loop | Iteraciones | Complejidad real |
|---|---|---|---|
| `stage_1_power_profile.py` (ref) | Expansión de perfil diario a anual | 8,760 | O(N²) por copia implícita |
| `stage_2_cell_design.py` (ref) | Curva de polarización | 1,500 | O(N²) por copia implícita |
| `economics.py` (ref) | Loop de descuento | 25 | O(N²) insignificante |

Pandas `.loc[len(df)] = row` copia el DataFrame completo en cada append. Para N=8,760: `Σ(k, k=1..N) = N(N+1)/2 ≈ 38M` copias de celdas.

### Cuantificación

```
stage_1 con .loc loop (8760 iters):  ~500ms
stage_1 con list → DataFrame:        ~5ms   (100× más rápido)

stage_2 con .loc loop (1500 iters):  ~50ms
stage_2 con list → DataFrame:        ~1ms   (50× más rápido)
```

### Estado en la app

Los stages de la app (`app/engine/stages/`) **no replican este antipatrón directamente** — usan list accumulation y construyen DataFrames al final. Pero importan los módulos de referencia que sí lo hacen internamente (`modules/stage_1_power_profile.py`, `modules/stage_2_cell_design.py`).

---

## 7. Hotspot #6: Stage 5 — Loop `while True` sin Cota Máxima

**Ubicación:** `modules/stage_5_LCOH_scenario.py:38-74` (referencia) / `app/engine/stages/stage5_lcoh_scenario.py:71-85` (app)

### El problema en referencia

```python
# stage_5_LCOH_scenario.py (referencia, línea 38)
while True:
    plant_obj.hourly_operation_method(operation_time, ...)
    # check EOL conditions
    if voltage_degraded or membrane_thin:
        break
    operation_time += 1
    # NO hay cota máxima
```

Si las condiciones de EOL nunca se cumplen (parámetros extremos), el loop es **infinito**.

### El parche en la app

```python
# stage5_lcoh_scenario.py (app, líneas 84-85)
if operation_time > 10000:
    break
```

La app agrega un safety break en 10,000 horas (~1.14 años). Esto **trunca artificialmente** la simulación si el stack dura más de 10,000h. En condiciones normales, un stack dura 30,000-87,000 horas (3.5-10 años).

**Impacto:** Con el safety break actual, la mayoría de los escenarios se truncan prematuramente, produciendo resultados incorrectos de LCOH. Esto necesita revisarse antes de implementar optimización.

---

## 8. Hotspot #7: `economics.py` — Loop con `.loc` sobre 25 Años

**Ubicación:** `modules/economics.py` (referencia)

### El problema

```python
# Dos loops consecutivos sobre 25 años
for year in range(electrolyzer_lifetime_years):
    LCOH_df.loc[year, "Levelyzed X"] = value / (1 + discount_rate)**year
    ...

for year in range(electrolyzer_lifetime_years):
    LCOH_df.loc[year, "Accumulated X"] = LCOH_df.loc[:year, "Levelyzed X"].sum()
```

Impacto: insignificante en sí (25 iteraciones), pero ejecutado 220 veces = 5,500 loops totales.

### Solución

```python
# Vectorización completa
years = np.arange(lifetime_years)
discount_factors = (1 + discount_rate) ** years
levelized = values / discount_factors
accumulated = np.cumsum(levelized)
```

---

## 9. Tabla de Prioridades de Optimización

| # | Hotspot | Ahorro/escenario | Ahorro total (220) | Esfuerzo | Prioridad |
|---|---|---|---|---|---|
| 1 | Stage 5 safety break a 10,000h | Correctitud, no velocidad | Resultados correctos | Bajo | **P0** |
| 2 | Cache Stage 1 entre escenarios | ~100ms | 22s | Bajo | **P1** |
| 3 | Cache Stage 2 por (membrana,presión) | ~200ms × 200 | 40s | Bajo | **P1** |
| 4 | Vectorizar `yearly_balances` | ~400ms | 97s | Medio | **P1** |
| 5 | Eliminar doble evaluación/hora | ~5% de Stage 5 | Variable | Medio | **P2** |
| 6 | Vectorizar `.loc` loops en ref | ~500ms (stage1) | Marginal (si se cachea) | Bajo | **P2** |
| 7 | Vectorizar `economics.py` | ~5ms | 1.1s | Bajo | **P3** |

**Ahorro total estimado con P0+P1:** ~160 segundos + resultados correctos.
**Ahorro total estimado con P0+P1+P2:** ~200+ segundos.

---

## 10. Impacto en Experiencia de Usuario

### Sin optimización de código:
```
220 escenarios × (Stage1 + Stage2 + Stage3 + Stage4 + Stage5)
≈ 220 × 15-30 segundos = 55-110 minutos por optimización
```

### Con cacheo de Stage 1+2 y vectorización de yearly_balances:
```
1 × Stage1 + 20 × Stage2 + 220 × (Stage3 + Stage4 + Stage5_optimizado)
≈ 1 × 0.5s + 20 × 0.2s + 220 × 10s = 2,204 segundos ≈ 37 minutos
```

### Con paralelismo (Celery workers):
```
Con 4 workers: ~37 min / 4 = ~9 minutos
Con 8 workers: ~37 min / 8 = ~5 minutos
```

Esto pone la optimización en rango aceptable para un usuario premium que espera resultados en minutos, no horas.
