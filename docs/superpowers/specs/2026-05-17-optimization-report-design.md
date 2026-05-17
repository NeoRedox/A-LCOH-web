# Optimization Report — Design

**Date:** 2026-05-17
**Author:** Pablo Fuenzalida + Claude (Opus 4.7)
**Status:** Design approved, pending implementation plan

## Context and motivation

A_LCOH supports two optimization flows: standalone (`OptimizationRun`) and
session-level (`SessionOptimizationRun`). Both execute a mesh of stage-1-to-5
simulations across `membrane × cathode_pressure × geometry` and promote the
best case as a new `Scenario` with `parent_scenario_id` pointing to the seed.

Today, the promoted scenario is functionally indistinguishable from a hand-built
one — the user sees a winning configuration but **no evidence of what was
explored, no comparative, no sensitivity surface**. The reference code
(`docs/reference_code/A-LCOH-software-2`) produces a rich optimization output
(`scenarios_compilation.csv` with ~42 columns per mesh point, 3D voxel heatmap,
faceted bar plots per membrane). None of that surfaces in A_LCOH today.

Additionally, the current `finalize_optimization._promote_case_sync` **deletes
all `OptimizationCase` rows** after promotion, destroying the mesh data
entirely. This makes an optimization report impossible for any historical
scenario and would also block any future report unless changed.

This spec defines the optimization report as a section visible in three
surfaces: **wizard step 6** (with interactive Plotly 3D), **PDF** (with
matplotlib 3D voxel + 2D faceted heatmap, parity with reference), and **CSV ZIP
download** (with the raw mesh data and run summary).

## Scope

**In scope:**

- Persist `OptimizationCase` rows beyond finalize (remove the `delete()` call).
- Prune `result_summary` JSONB in place at finalize, keeping only scalar KPIs
  and the 4 LCOH contributions; drop time-series arrays.
- New service `optimization_report_service.py` exposing
  `build_report_context(scenario_id)` as the single source of truth for
  surface rendering.
- Three new matplotlib chart generators in `chart_service.py`: 3D voxel
  heatmap, 2D faceted heatmap, top-N stacked bar chart.
- One new Plotly JS module (`optimization_plotly.js`) for the interactive 3D
  rendering in the frontend, lazy-loaded only when applicable.
- Modification of `step6.html` to inject three collapsible cards (default
  expanded) when the scenario is optimized.
- Modification of `report.tex` (PDF) to inject a new `\section*{Optimization
  Report}` between LCOH Year Actualisation and Technical Appendix.
- Modification of the CSV ZIP endpoint (`download_csvs_zip`) to add an
  `optimization/` folder.
- New endpoint `/scenarios/{id}/optimization-charts/{name}.png` for serving
  on-the-fly PNGs with aggressive HTTP caching, no persisted artifacts.
- New endpoint `/scenarios/{id}/optimization-mesh.csv` for direct CSV
  download, gated by tier (free → premium upsell).
- Index `ix_opt_runs_promoted_completed` on `optimization_runs` for the
  reverse lookup query.
- Legacy fallback: scenarios with promoted run but zero surviving cases
  render a banner "data not available", no charts/CSV.

**Out of scope:**

- Session-level summary (multiple promoted runs compared against each other).
  Only the per-scenario report is built; if the promoting run belongs to a
  `SessionOptimizationRun`, only that single run's mesh is surfaced.
- One-shot script to backfill-prune existing legacy `result_summary` JSONs
  (~37 MB recoverable in devel). Tracked separately as housekeeping; the
  code is tolerant of both pruned and unpruned JSON shapes.
- System-wide collapsible-cards refactor — tracked as a separate sub-project.
  This spec uses Bootstrap collapse directly on the new three cards; they
  migrate to the unified pattern when that sub-project lands.

## Architecture

### Data persistence (decision: option C-pruned)

The chosen approach keeps `OptimizationCase` rows alive after finalize, but
prunes their `result_summary` JSON in place to remove time-series arrays that
are not used by the report.

**Before (today):** 308 cases × ~30 kB each = ~9.1 MB per run. Cases deleted
after finalize → data destroyed.

**After (this spec):** 308 cases × ~500 B each = ~150 kB per run. Cases
preserved → mesh data queryable.

Pruned JSON shape (all that survives):

```json
{
  "eol_hours": 22991,
  "eol_final_hfr": 0.065083,
  "contributions": {
    "electricity_LCOH_contribution": 1.91,
    "CAPEX_LCOH_contribution": 2.81,
    "stackreposition_LCOH_contribution": 1.97,
    "OandM_LCOH_contribution": 0.52
  }
}
```

These four contribution scalars are equivalent to columns 43-46 of the
reference's `scenarios_compilation.csv` template — the report can fully
replicate reference fidelity from this pruned shape.

**Implementation:** modify `finalize_optimization._promote_case_sync` (and
the session-level equivalent in `finalize_session_optimization_run`):

1. Remove the `db.execute(delete(OptimizationCase)...)` call.
2. Before commit, iterate over `cases` and overwrite `result_summary` with
   a slimmed dict via a new helper `_prune_case_result_summary(result_summary)
   -> dict`. The helper extracts the four fields above; missing keys default
   to `None` (defensive against engine output changes).

No schema migration. Columns already exist.

### Detection of "optimized scenario"

A scenario is optimized iff there exists exactly one `OptimizationRun` with
`promoted_scenario_id == scenario.id` AND `status == 'completed'`. New index
makes this lookup O(log N):

```sql
CREATE INDEX ix_opt_runs_promoted_completed
ON optimization_runs (promoted_scenario_id)
WHERE status = 'completed';
```

Migration: minimal Alembic revision.

A scenario is "legacy optimized" iff the promoting run exists but
`count(optimization_cases.run_id == run.id) == 0` — surviving cases were
deleted in pre-fix history. Detection happens at `build_report_context`
time; the surface renders a "data not available" banner.

If multiple runs match (anomaly), `LIMIT 1 ORDER BY completed_at DESC` is
used and a `logger.warning` is emitted.

### `optimization_report_service.py` (new)

Application-layer service. Pure of side effects beyond DB reads.

```python
@dataclass(frozen=True)
class OptimizationReportContext:
    run: OptimizationRun
    mesh_df: pd.DataFrame
    top_n: pd.DataFrame
    objective: str           # "min_lcoh" | "max_nav"
    objective_label: str     # "minimum LCOH" | "maximum NAV"
    best_case_id: uuid.UUID
    is_legacy: bool
    membrane_thickness_map: dict[str, float]


async def get_promoting_run(
    db: AsyncSession, scenario_id: uuid.UUID
) -> OptimizationRun | None: ...

async def load_mesh_dataframe(
    db: AsyncSession, run_id: uuid.UUID
) -> pd.DataFrame: ...

def select_top_n(
    mesh_df: pd.DataFrame, n: int, objective: str
) -> pd.DataFrame: ...

async def build_report_context(
    db: AsyncSession, scenario_id: uuid.UUID
) -> OptimizationReportContext | None: ...
```

`load_mesh_dataframe` flattens `optimization_cases` rows (where
`status='completed'`) into a DataFrame with columns documented in the
"CSV columns" subsection below. It tolerates both pruned and unpruned
`result_summary` shapes by intersection of expected keys.

`build_report_context` is the single entry point. Returns `None` for
non-optimized scenarios. Returns a context with `is_legacy=True` for
optimized-but-empty cases. Returns a full context otherwise. The three
surfaces (step 6 handler, PDF builder, CSV ZIP builder) call this and only
this.

### Chart generation (`chart_service.py` additions)

A new Calicat sequential colormap shared by all matplotlib output:

```python
_CALICAT_CMAP = LinearSegmentedColormap.from_list(
    "calicat_seq",
    ["#F5F5F5", _C2, _C1, _C3],
)
_CALICAT_CMAP_R = _CALICAT_CMAP.reversed()
```

For `min_lcoh` (lower = better), use `_CALICAT_CMAP_R` so winning cases are
deep orange. For `max_nav` (higher = better), use `_CALICAT_CMAP` so winning
cases are deep orange.

Three new functions, each pure (DataFrame in, Path out):

```python
def optimization_3d_voxel_plot(
    mesh_df: pd.DataFrame, output_dir: Path, objective: str
) -> Path
```
Port of `thick_3d_voxel_heatmap` from reference. Axes: `x=n_total_stacks`,
`y=cathode_pressure_bar`, `z=membrane_thickness_um`. Color: LCOH or NAV with
Calicat cmap. Percentile normalization 5/95 for contrast. Output:
`output_dir/optimization_3d.png`. Cyclomatic complexity 5, algorithmic O(N).

```python
def optimization_faceted_heatmap(
    mesh_df: pd.DataFrame, output_dir: Path, objective: str
) -> Path
```
Grid of 2D heatmaps — one subplot per membrane. Axes per subplot: x=stacks,
y=pressure, color=LCOH/NAV with numeric annotations. Layout responsive:
1×N for ≤2 membranes, 2×ceil(N/2) otherwise. Output:
`output_dir/optimization_faceted.png`. Cyclomatic complexity 4, algorithmic
O(M·P·S).

```python
def optimization_top_n_chart(
    mesh_df: pd.DataFrame, output_dir: Path, n: int = 5
) -> Path
```
Horizontal stacked bar chart of top N cases by objective, bars segmented by
the four LCOH contributions (electricity, capex, replacement, O&M) using
Calicat palette stops. Winner highlighted with bold border. Output:
`output_dir/optimization_top_n.png`. Cyclomatic complexity 3, algorithmic
O(n).

All three honour the existing `chart_service.py` conventions: 600 DPI,
fontfamily Aptos with DejaVu fallback, `_save()` helper, Calicat colour
constants.

### Plotly 3D for frontend

New static file `app/static/vendor/plotly-gl3d-2.35.2.min.js` (~1 MB,
self-hosted to avoid CDN dependency). New JS module
`app/static/js/optimization_plotly.js`.

The step 6 template embeds the mesh data inline as a `<script
type="application/json">`, then defer-loads the Plotly bundle and the module.
The module:

1. Reads `<script id="optimization-mesh-data">` and parses JSON.
2. Builds three traces (mesh3d or scatter3d cubes — to be finalised at
   implementation time based on visual quality).
3. Calls `Plotly.newPlot('optimization-plotly-3d', traces, layout)` with the
   same Calicat color stops, percentile cuts, axis labels, and font family
   used by the matplotlib PNG.
4. Wraps construction in `try { ... } catch`. On failure, replaces the
   container with `<img src="/scenarios/{id}/optimization-charts/voxel_3d.png">`
   as graceful fallback. If the PNG endpoint also fails, shows a static
   alert pointing to the PDF.

Plotly is **only loaded when** `optimization_report.show && !is_legacy`.
Non-optimized scenarios pay zero cost.

### On-the-fly PNG endpoint

```python
@router.get("/scenarios/{scenario_id}/optimization-charts/{chart_name}.png")
async def get_optimization_chart(
    scenario_id: uuid.UUID, chart_name: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response
```

`chart_name ∈ {voxel_3d, faceted, top_n}`. Behaviour:

1. Validate scenario ownership; 404 on mismatch.
2. Build context; 404 if `None` or `is_legacy`.
3. Dispatch to the right chart function inside a `tempfile.TemporaryDirectory()`.
4. Return `Response(content=png_bytes, media_type="image/png", headers={
   "Cache-Control": "public, max-age=31536000, immutable",
   "ETag": f'"{run.id}-{chart_name}"' })`.

Browsers cache aggressively (cases are immutable post-finalize, so the chart
is too). Server restart invalidates in-memory state only; on next request
the temp dir + matplotlib regenerate (~1-2s per chart).

**No persisted artifacts.** Net incremental persistent disk per optimized
scenario: 0 bytes.

### Direct CSV endpoint

```python
@router.get("/scenarios/{scenario_id}/optimization-mesh.csv")
async def download_optimization_mesh_csv(...) -> Response
```

Premium-gated identically to the existing CSV ZIP endpoint
(`download_csvs_zip`). Free tier → 303 redirect with `?error=premium_required`.
Paid tier → 200 + `text/csv` body with `Content-Disposition: attachment`.

### CSV ZIP integration

`download_csvs_zip` (added in commit 6202bbd) is extended. After packing
`step_N/` artifacts, if `build_report_context(...)` returns a non-legacy
context:

```
optimization/
├── mesh_points.csv          (one row per case, ~308 rows)
├── run_summary.csv          (one row, run-level KPIs)
└── top_5_comparison.csv     (top 5 cases ranked by objective)
```

Legacy or non-optimized scenarios get no `optimization/` folder.

### PDF integration

`report.tex` gains a Jinja-LaTeX block between LCOH Year Actualisation
(line ~785) and Technical Appendix (line ~884):

```latex
\BLOCK{if optimization_report and not optimization_report.is_legacy}
\section*{Optimization Report}
... intro paragraph + 3 includegraphics + LaTeX table ...
\BLOCK{endif}
```

`pdf_service.py` (line ~246, inside the existing `tempfile.TemporaryDirectory()`
block) generates the three optimization PNGs and injects them into
`chart_paths` alongside the existing 14+ chart paths. `optimization_report`
is injected into the template context. If `None`, the block is skipped.

**Premium gating:** the PDF section is included for free tier. Rationale:
the PDF is the "report deliverable" of the scenario and must be
self-contained. A free user seeing the section on screen but not in their
PDF would be incoherent.

### CSV columns (`mesh_points.csv`)

| Column | Source | Type |
|---|---|---|
| `case_id` | `optimization_cases.id` | uuid |
| `status` | `optimization_cases.status` | text |
| `membrane_name` | `optimization_cases.membrane_name` | text |
| `membrane_thickness_um` | membrane catalog lookup | float |
| `cathode_pressure_bar` | `optimization_cases.cathode_pressure_bar` | numeric |
| `n_stacks_per_train` | `optimization_cases.n_stacks_per_train` | int |
| `n_trains` | `optimization_cases.n_trains` | int |
| `n_total_stacks` | derived (`per_train * n_trains`) | int |
| `lcoh_usd_per_kg` | `optimization_cases.lcoh_usd_per_kg` | numeric |
| `nav_musd` | `optimization_cases.nav_musd` | numeric |
| `electricity_LCOH_contribution` | `result_summary.contributions.electricity_LCOH_contribution` | numeric |
| `capex_LCOH_contribution` | `result_summary.contributions.CAPEX_LCOH_contribution` | numeric |
| `replacement_LCOH_contribution` | `result_summary.contributions.stackreposition_LCOH_contribution` | numeric |
| `om_LCOH_contribution` | `result_summary.contributions.OandM_LCOH_contribution` | numeric |
| `eol_hours` | `result_summary.eol_hours` | int |
| `eol_final_hfr` | `result_summary.eol_final_hfr` | numeric |

All headers are in English (per project convention: UI copy in English only).

## Data flow

```
                ┌─────────────────────────────────────────┐
                │  build_report_context(scenario_id)      │
                │   ├─ get_promoting_run                   │
                │   ├─ load_mesh_dataframe (SQL)           │
                │   ├─ select_top_n                        │
                │   └─ OptimizationReportContext | None    │
                └────────┬──────────┬──────────────┬───────┘
                         │          │              │
              ┌──────────▼─┐  ┌─────▼────┐  ┌──────▼───────┐
              │ Step 6 view│  │PDF gen   │  │CSV ZIP gen   │
              │  handler   │  │ service  │  │  endpoint    │
              └──────┬─────┘  └────┬─────┘  └──────┬───────┘
                     │             │               │
                     │ PNGs on-    │ PNGs into     │ CSVs built
                     │ demand via  │ temp dir,     │ from mesh_df,
                     │ separate    │ injected      │ added to
                     │ endpoint    │ into LaTeX    │ zipfile
                     │ + Plotly JS │               │
                     ▼             ▼               ▼
              step6.html        report.tex     optimization/*.csv
              + Plotly JS       + 3 PNGs       (alongside step_N/)
```

## Visual surfaces summary

| Surface | 3D heatmap | 2D faceted | Top-N table/chart | Raw data |
|---|---|---|---|---|
| **Step 6 (frontend)** | Plotly 3D interactive | matplotlib PNG (same as PDF) | HTML table (collapsible card) | Download button (premium) |
| **PDF** | matplotlib 3D voxel PNG | matplotlib PNG (same as frontend) | LaTeX table + matplotlib stacked bar PNG | — |
| **CSV ZIP** | — | — | `top_5_comparison.csv` | `mesh_points.csv` + `run_summary.csv` |

Visual coherence: the 2D faceted PNG is **identical bytes** between frontend
and PDF. The 3D view differs in medium (interactive Plotly vs static
matplotlib) but uses the same Calicat colormap, percentile cuts, axis
labels, and font family — the user rotates in browser, downloads the PDF,
and recognises the same cluster of cubes from a different angle.

## Error handling and edge cases

| Scenario state | Behaviour |
|---|---|
| No parent, no promoting run | `build_report_context → None`; surfaces show nothing extra |
| Promoting run with `status != 'completed'` | `None`; idem |
| Run completed, N cases alive | Full context, all surfaces render |
| Run completed, 0 cases (legacy) | `is_legacy=True`; banner "data not available", no charts/CSV |
| Run completed, cases exist but all `status='failed'` | Empty mesh_df; alert "All cases failed; no comparison" |
| `result_summary` not yet pruned (legacy alive cases) | Tolerated; `load_mesh_dataframe` extracts intersection of keys |
| Multiple runs matching | `LIMIT 1 ORDER BY completed_at DESC` + `logger.warning` |
| Scenario `status='deleted'` | Endpoint returns 404 before reaching `build_report_context` |
| Plotly bundle fails to load | Try/catch in JS replaces with PNG `<img>`; if PNG also fails, alert pointing to PDF |
| PDF generation crashes on optimization chart | Caught upstream by existing PDF error handling; PDF still produced without the section (chart_paths key missing → LaTeX `\BLOCK{if}` evaluates false) |

## Premium gating

| Capability | Free | Paid |
|---|---|---|
| View optimization section on screen | ✓ | ✓ |
| 3D Plotly interactive | ✓ | ✓ |
| Download PDF with section | ✓ | ✓ |
| Download `optimization-mesh.csv` directly | ✗ (redirect upsell) | ✓ |
| Download CSV ZIP with `optimization/` folder | ✗ (redirect upsell) | ✓ |

Rationale: on-screen and PDF are part of the scenario deliverable. Raw data
downloads are premium-only, mirroring the existing CSV ZIP gate.

## Testing strategy

Per CLAUDE.md TDD multi-level convention.

### Unit tests (`tests/`)

- `test_optimization_report_service_promoting_run` — detection logic across
  scenario states.
- `test_optimization_report_service_load_mesh` — JSON parsing tolerates both
  pruned and unpruned shapes.
- `test_optimization_report_service_select_top_n` — ranking by `min_lcoh` and
  `max_nav`, NaN handling, ties.
- `test_finalize_optimization_prune_result_summary` — post-finalize JSON has
  only expected keys; arrays absent.
- `test_chart_service_optimization_3d_voxel` — smoke: file exists, PIL opens,
  Calicat palette present.
- `test_chart_service_optimization_faceted_heatmap` — smoke + subplot count
  equals membrane count.
- `test_chart_service_optimization_top_n_chart` — smoke + 4 stacked
  contributions present.

### Integration tests (`tests/integration/`)

- `test_optimization_e2e_keeps_cases` — run mini-optimization → finalize →
  verify rows survive, JSON is pruned.
- `test_step6_view_optimized_scenario` — GET returns HTML containing the 3
  optimization cards.
- `test_step6_view_normal_scenario` — GET returns HTML without optimization
  cards.
- `test_optimization_chart_png_endpoint` — 200, correct media type, cache
  headers.
- `test_optimization_mesh_csv_endpoint_free_tier` — 303 redirect with
  `error=premium_required`.
- `test_optimization_mesh_csv_endpoint_paid_tier` — 200, CSV with expected
  columns and row count.
- `test_csv_zip_includes_optimization_folder` — paid + optimized → ZIP
  contains `optimization/mesh_points.csv`.
- `test_pdf_includes_optimization_section` — rendered PDF contains text
  "Optimization Report".
- `test_legacy_optimized_scenario` — promoted but 0 cases → banner present;
  PDF section absent.

### E2E browser tests (`tests/e2e/`)

- `test_step6_3d_plotly_renders` — open step 6, wait for plotly div populated,
  screenshot.
- `test_step6_top_n_table_collapsible` — click header → card collapses →
  click again → expands.
- `test_step6_download_mesh_csv_paid` — click "Download mesh data" → CSV
  downloads with expected filename.

### Architecture test extension

`tests/test_no_orphan_pages.py` (added 2026-05-12): extend the detector or
allowlist for non-HTML endpoints. Both
`/scenarios/{id}/optimization-charts/{name}.png` and
`/scenarios/{id}/optimization-mesh.csv` return binary or CSV — they are not
"pages" and should be excluded from orphan detection by type, not by
hardcoded allowlist entries.

## Migrations

One Alembic revision:

1. Create partial index `ix_opt_runs_promoted_completed` on
   `optimization_runs(promoted_scenario_id) WHERE status='completed'`.

No table changes. No column additions.

## Open questions deferred to implementation

- Exact `mesh3d` vs `scatter3d` Plotly trace type — to be decided at
  implementation based on which renders the discrete grid most cleanly.
- Whether the LaTeX top-N table uses `tabularx` or `booktabs` syntax — match
  whichever pattern already dominates in `report.tex`.
- File name and location of the Plotly self-hosted bundle — confirm
  `static/vendor/` is already in use for other vendored assets.

## Non-goals (explicit)

- No new database tables.
- No system-wide collapsible cards refactor — separate sub-project.
- No backfill of legacy `result_summary` JSON pruning — separate housekeeping
  script.
- No session-level cross-run comparison view.
- No interactive 2D heatmap in the frontend (the 2D faceted is the same
  static PNG as the PDF for visual coherence).
