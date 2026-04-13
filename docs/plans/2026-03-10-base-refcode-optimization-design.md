# base_refcode Optimization — Design Document

> **Ground truth:** `base_refcode_doNotModify/` — read-only, never modified (except benchmark timers).
> **Optimized copy:** `base_refcode/` — same structure, optimized internals.

**Goal:** Create a performance-optimized copy of the LCOH scientific engine that produces numerically identical results, replacing scalar Python loops with numpy vectorization and fixing latent bugs.

**Approach:** Progressive — Phase 1 (bugs + types + structural cleanup), Phase 2 (vectorization of hot paths). 75% focus on performance, 25% on cleanup. No maintainability sacrifice.

**Tech:** Python 3.11+, numpy, scipy, pandas. No new dependencies.

---

## Architecture

```
base_refcode_doNotModify/   ← Ground truth (read-only)
base_refcode/               ← Optimized copy (same folder structure)
tests/engine/               ← Regression tests: run BOTH, compare results
```

Integration: only `LCOH_ENGINE_BASE_PATH` env var changes. `app/engine/stages/` imports are unchanged.

---

## Phase 1 — Bugs + Types + Structural Cleanup

### Bug fixes
- `echem.py` → `H2_recombination_func`: `initial_loading` referenced but never passed (NameError if catalyst=="Amplifier")
- `Plant_operation.py` → `hourly_operation_method`: inconsistent tuple indexing between `calculate_plant_power_method` and `hourly_operation_method`
- `Membrane.py` → `FRR_list` type mixing (ndarray ↔ list). Normalize to `np.ndarray` always.
- `plant_state_modeling.py` → dead statements on lines 54, 57 (expressions without assignment)

### NamedTuples for function returns
Replace hardcoded tuple indices in `echem.py`, `BOP_functions.py`, `Train_stacks.py`:

| Module | NamedTuple | Fields |
|--------|-----------|--------|
| `echem.py` | `CellVoltageResult` | cell_voltage, voltage_losses, ocv, hfr_free_voltage, anode_overpotential |
| `echem.py` | `CrossoverResult` | h2_flux, h2_crossover_current, h2_concentration_pct |
| `echem.py` | `RecombinationResult` | h2_outlet_concentration, grc_pct, recombination_catalyst_thickness |
| `BOP_functions.py` | `HeatResult` | heat_per_stack_kw, temperature_outlet_k |
| `BOP_functions.py` | `CompressionResult` | power_kw, outlet_pressure_bar, outlet_temperature_k, stages |
| `Train_stacks.py` | `StackOperationResult` | 14 fields (stacks_power_kw through hfr_free_voltage) |

### Type hints
- All function signatures: arguments + return types
- Domain classes: all attributes typed

### Cleanup
- `stage_4_capex.py`: move parameter overrides to function start (DRY)
- Complexity comments on every function (cyclomatic + algorithmic)

---

## Phase 2 — Vectorization

### yearly_operation.py (HIGH — 219K iterations → vectorized)

**Before:** Scalar loop over `electrolyzer_lifetime_hours + 2` (~219,000) iterations with conditionals and accumulation.

**After:**
```python
hours = np.arange(electrolyzer_lifetime_hours + 2)
cycle_time = hours % (stack_EOL_time + replacement_downtime)
is_operating = cycle_time < stack_EOL_time

hourly_electricity = np.where(is_operating, hourly_rate, 0.0)
hourly_h2 = np.where(is_operating, h2_per_hour, 0.0)

n_years = electrolyzer_lifetime_hours // 8760
yearly_electricity = hourly_electricity[:n_years * 8760].reshape(n_years, 8760).sum(axis=1)
yearly_h2 = hourly_h2[:n_years * 8760].reshape(n_years, 8760).sum(axis=1)
```

### stage_5_LCOH_scenario.py (HIGH — unbounded while loop)

**Before:** While loop calling `hourly_operation_method()` up to 10,000 times to find EOL.

**After:** Batch simulation — run N hours at once, check termination condition on array, early terminate when efficiency threshold crossed. If degradation is monotonic (it is — catalyst loss + membrane thinning are cumulative), use `np.searchsorted` on precomputed efficiency array to find EOL hour directly.

### stage_1_power_profile.py (MEDIUM — O(n²) DataFrame append)

**Before:** `.loc[len(df)]` in loop (O(n²) reallocation).

**After:** List accumulation → single `pd.DataFrame()` constructor. Month lookup via `np.searchsorted()` instead of linear scan.

### economics.py (MEDIUM — .loc in loop)

**Before:** `.loc[years, col]` in 25-iteration loop.

**After:**
```python
discount_factors = (1 + r) ** np.arange(n_years)
LCOH_df["Levelized electricity"] = LCOH_df["Electricity cost"] / discount_factors
```

---

## Layer-Specific Data Structures

| Layer | Structure | Rationale |
|-------|----------|-----------|
| echem/BOP returns (hot path) | `NamedTuple` | Zero overhead vs raw tuple, named access |
| Domain objects (Membrane, Catalyst, Cell, Plant) | `dataclass` or existing class | Already classes, add typing |
| Output interfaces (→ web app) | `TypedDict` or `dataclass(frozen=True)` | Direct JSONB serialization |

---

## Regression Tests

```
tests/engine/
├── conftest.py                  # Fixture: run BOTH engines with same inputs
├── test_regression_echem.py     # Pure functions: rtol=1e-9
├── test_regression_stage1.py    # Power profile: rtol=1e-9
├── test_regression_stage2.py    # Cell design: rtol=1e-9
├── test_regression_stage3.py    # Plant design: rtol=1e-6
├── test_regression_stage5.py    # LCOH + yearly: rtol=1e-6, atol_hours=1
├── test_regression_e2e.py       # Full pipeline: input → LCOH final
└── benchmark.py                 # Timer decorator + comparison table
```

### Tolerance table

| Result type | Tolerance | Justification |
|---|---|---|
| Voltages, currents, resistances | `rtol=1e-9` | Deterministic, only structural change |
| LCOH final (USD/kg) | `rtol=1e-6` | 25 years of float accumulation |
| H₂ production (kg/year) | `rtol=1e-6` | Sum of 8760 hourly values |
| EOL lifetime (hours) | `atol=1` hour | Discrete, ±1h is irrelevant |

### Benchmark comparison

`@timer` decorator on key functions in BOTH engines. E2E test prints comparison table:

```
┌──────────────────────┬────────────┬────────────┬──────────┐
│ Function             │ Original   │ Optimized  │ Speedup  │
├──────────────────────┼────────────┼────────────┼──────────┤
│ yearly_balances      │ ...        │ ...        │ ...×     │
│ stage_5_LCOH         │ ...        │ ...        │ ...×     │
│ economics            │ ...        │ ...        │ ...×     │
│ stage_1_power_prof   │ ...        │ ...        │ ...×     │
│ TOTAL pipeline       │ ...        │ ...        │ ...×     │
└──────────────────────┴────────────┴────────────┴──────────┘
```

---

## Integration with Web App

Single env var change:

```yaml
# docker-compose.dev.yml
LCOH_ENGINE_BASE_PATH=/app/base_refcode    # was: /app/base_refcode_doNotModify
```

`app/engine/stages/` do `from modules.X import Y` — identical folder structure means zero code changes in the web layer.

---

## Out of Scope

- Stage 6 (results_storage) — pure I/O, no computation to optimize
- Stage 0 (session_generation) — folder creation, O(1)
- Changing the scipy.brentq root finder in stage 1 — already optimal (O(log n))
- Adding new scientific features or changing equations
