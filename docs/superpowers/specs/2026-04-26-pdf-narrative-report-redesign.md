# PDF Narrative Report Redesign — Design Spec

**Date:** 2026-04-26
**Owner:** A-LCOH platform team
**Status:** Draft for review

---

## 1. Goal

Transform the current LaTeX scenario report (which dumps engine outputs as gray
codeblocks with no surrounding prose) into a narrative-driven white paper that
mirrors the structure and tone of the reference Word report compiled by Roberto
Diaz (Calicat physical chemistry lead) from his `LCOH-v1.5-40-local.ipynb`
notebook, while keeping our brand styling and adding a Plant Flow Diagram (PFD)
that the reference notebook also produces but that our system currently does
not generate.

The redesigned PDF must:

1. Embed Roberto's narrative paragraphs verbatim (with values dynamically
   substituted from scenario data).
2. Keep the gray "results box" (`codeblock`) treatment Roberto uses for KPI
   listings, but change the inner font from monospace to sans-serif for a more
   polished client-facing feel.
3. Produce a PFD raster image annotated with live scenario values, using PIL
   composition over a static base diagram (`PEMPFD1.png`).
4. Paginate cleanly: small tables must not split across pages; the 264-row BOP
   stream properties table must use `longtable` with repeating headers.
5. Place all engine-generated charts that Roberto did not include in his
   notebook in an "Additional Diagnostic Charts" appendix — these are accepted
   as "improvements made over time" (per user feedback).

---

## 2. Non-goals

- **No changes to the scientific engine** (`app/engine/**`).
- **No changes to `output_extractor.py`.** Any required value that is not
  currently in `output_summary` is either (a) computed inline in the template
  from values already present, or (b) marked with a `TODO` comment with date,
  expected inputs/outputs, and a `—` placeholder in the rendered PDF.
- **No changes to `chart_service.py`.** Existing chart functions stay as-is;
  the redesign only changes how charts are arranged inside the LaTeX document.
- **No new wizard steps.** The data is already produced by steps 1–5; this is
  a presentation-layer change.

---

## 3. Components affected

| Path | Change | Reason |
|---|---|---|
| `app/templates/pdf/report.tex` | Major rewrite of body content | Embed narrative + restructure |
| `app/services/pdf_service.py` | Add BOP streams artifact loading; add PFD generation hook | Surface artifact data; integrate new image |
| `app/services/plant_diagram_service.py` | **NEW FILE** | PIL-based PFD composition |
| `app/templates/pdf/PEMPFD1.png` | **NEW ASSET** | Base PFD diagram (copy from reference) |
| `app/templates/pdf/Calicat-PFD.png` | **NEW ASSET** | PFD logo overlay (copy from reference) |
| `requirements.txt` | Add `Pillow==11.*` | Direct dependency for PFD; transitively present via matplotlib but must be declared per CLAUDE.md |
| `tests/services/test_pdf_service.py` | Extend smoke test | Verify pdflatex compiles new template; verify PFD generated |

---

## 4. Final document structure

The redesigned report follows Roberto's order. `\newpage` is used **only** at
explicit section boundaries listed below; everything else flows naturally with
`\needspace{Xmm}` to keep small tables/figures with their headings.

```
1. Cover (existing — unchanged)
2. Intro paragraph + Disclosure
3. Electrolysis Cell Specifications                                  [\newpage]
     ├─ Narrative: "The modeled scenario has a cell technology composed
     │    of {catalyst_name} as oxygen evolution reaction catalyst, with
     │    an initial loading of {loading_mg_per_cm2} (mg/cm²). The selected
     │    membrane is {membrane_name}, with an operation temperature of
     │    {temp_C} (°C)..."
     ├─ Table: catalyst properties (existing layout, stays as-is)
     ├─ Narrative: "The model addresses the voltage contribution of
     │    thermodynamics, kinetics and ohmic losses within the cell..."
     ├─ Figure: Polarization curve  [chart: polarization]
     ├─ Narrative: "The {membrane_name} has an initial thickness of
     │    {thickness_cm} (cm), that leads to a resistance contribution of
     │    {membrane_R} (ohm·cm²) from the membrane. Improved energy
     │    efficiency due to the use of a thinner membrane is counter-
     │    balanced by increasing the crossover flux of H₂..."
     └─ Figure: Hydrogen crossover  [chart: crossover]
4. Plant Power Profile                                                [\newpage]
     ├─ Narrative: "This model assumes that all cells behave the same
     │    within the described operation profile independently of the
     │    number of cells per stack. The electrolyzer incoming power is
     │    distributed equally in {n_stacks} stacks with {n_cells} cells
     │    per stack, and an electro-active area of {area_cm2} (cm²)..."
     ├─ Codeblock (3 lines): area / cells / stacks
     ├─ Figure: Power Consumption Across Stacks  [chart: power_profile_stacked]
     ├─ Narrative: "The electrolyzer operating profile is fitted based on
     │    the input data of number of stacks and total electrode active
     │    area within the plant. The overall energy consumption,
     │    electricity cost, and electrolyzer initial efficiency can be
     │    compared in the following modeling output..."
     ├─ Codeblock: cell-level KPIs
     │     - The average power density of the cell is: {avg_pd} (kW/cm²)  ← derivable
     │     - The average energy consumption per kg of H₂ of the stack is: {avg_e} (kWh/kg)
     │     - The max power capacity of the plant is: {max_p} (kW)
     │     - The average plant power is: {avg_p} (kW)
     ├─ Codeblock: daily KPIs (BOL)
     │     - The daily Hydrogen production without degradation is: {daily_h2}
     │     - The daily electrolyzer energy consumption: {daily_e}
     │     - The daily electricity costs: {daily_c}
     ├─ Codeblock: yearly KPIs (BOL)
     │     - The yearly Hydrogen production without degradation: {y_h2}    ← derivable (daily × 365)
     │     - The yearly electrolyzer energy consumption: {y_e}             ← derivable
     │     - The yearly electricity costs: {y_c}                           ← derivable
     │     - The yearly water consumption: {y_water}                       ← derivable from BOP streams (§6)
     └─ Figure: PFD (Plant Flow Diagram)  [chart: plant_diagram]
5. Balance of Plant Modeling                                          [\newpage]
     ├─ Brief intro paragraph
     ├─ Table 1: BOP power consumption (24 rows × 6 cols, tabular)
     │     Columns: Time of day | Pump | Main cooler | Compression
     │              | Compression cooling | BOP power consumption
     │     Source: step3 chart_all_pp_* arrays (indices 0..23)
     └─ Table 2: BOP stream properties (264 rows × 10 cols, longtable)
           Columns: Time of day | Stream | Components | Phase | Flow
                    | Pressure | Temperature | Density | Heat capacity
                    | Enthalpy
           Source: bop_streams.json artifact (loaded by pdf_service.py)
6. Capital Expenses                                                   [\newpage]
     ├─ Narrative: "The determined stack replacement cost is
     │    {stack_repl} ($USD/stack). When the {n_stacks} stacks are
     │    replaced, the total stack replacement cost rises to
     │    {total_repl} ($USD)..."
     ├─ Table 1: Costs per plant capacity ($USD/kW + total $USD)
     │     Rows: Electrolyzer cost / Project level
     ├─ Table 2: MEA materials breakdown (per cm² / per kW / per stack / plant)
     │     Cols: Up front MEA / Stack replacement / Anode catalyst (g)
     └─ Codeblock: capex KPIs (10 lines from Roberto's "## Print" cell)
7. Stack Modeling Results                                             [\newpage]
     ├─ Narrative: "The model has two mechanisms of end of lifetime
     │    (EOL): a) efficiency degradation, when the current density has
     │    a drop of {drop_pct}%; and b) unsafe operation, where the
     │    membrane thinning has reached {thinning_pct}%. Based on your
     │    input data the EOL is due to {eol_cause}, with a stack lifetime
     │    estimated in {eol_h} hours or {eol_y} years..."
     ├─ Codeblock: 5 EOL KPIs
     │     - Number of shutdowns: {n_shutdowns}            ← TODO (see §6)
     │     - The capacity factor of the plant is: {cap_f}  ← derivable (avg/max power)
     │     - The remaining membrane thickness: {memb_um} (μm)
     │     - The remaining loading: {loading} (mg/cm²)
     │     - The final HFR of the cell: {hfr} (ohm·cm²)
     └─ Figure: Degradation over stack lifetime  [chart: membrane_catalyst_deg]
8. LCOH Year Actualization                                            [\newpage]
     ├─ Narrative: "The chosen discount rate for the project evaluation
     │    was {dr}%, evaluated through a project lifetime of 25 years.
     │    The levelized cost of hydrogen for this project was estimated
     │    in {lcoh} ($USD/kg)."
     ├─ Inline KPIs (in prose, not codeblock):
     │     "This is the first year Hydrogen production: {y1_h2} (kg/year).
     │      The production drop due to degradation on the first year:
     │      {drop_h2} (kg/year)."
     ├─ Figure: Costs over production  [chart: lcoh_yearly_stacked]
     ├─ Narrative: "On the following plot the different contributions
     │    towards LCOH is displayed in ($USD/kg). The contribution of
     │    electricity is {c_elec} ($USD/kg), the total Capex of the
     │    project correspond to {c_capex} ($USD/kg), the operation and
     │    maintenance contribution without including stack replacement
     │    has a contribution of {c_om} ($USD/kg). Finally, the stack
     │    replacement contribution in the overall LCOH is {c_repl}
     │    ($USD/kg)."
     ├─ Figure: Contributions to LCOH  [chart: lcoh_breakdown]
     ├─ Narrative: "With a hydrogen selling price of {h2_price} ($USD/kg),
     │    the Net Actual Value was estimated in {nav} ($MUSD), taking
     │    into consideration technology costs without taxes."
     ├─ Figure: Net Actual Value  [chart: net_cash_flow]
     └─ Figure: Hydrogen Production Variation  [chart: h2_production_yearly]
9. Appendix: Additional Diagnostic Charts                             [\newpage]
     ├─ Heading note: "The following charts complement the Calicat
     │    standard report with additional diagnostic views generated by
     │    the A-LCOH platform engine."
     ├─ Figure: Voltage and HFR-free voltage over time  [voltage_over_time]
     ├─ Figure: H₂ production rate over time            [h2_production_time]
     ├─ Figure: Current density drop over time          [current_density_drop]
     ├─ Figure: Membrane degradation & H₂ crossover     [membrane_crossover]
     └─ Figure: CAPEX cost breakdown                    [capex_breakdown]
10. Footer legal note (existing — unchanged)
```

---

## 5. Style decisions (ratified during brainstorming)

- **Narrative paragraphs:** sans-serif body, 11pt, normal `parskip`. No
  monospace.
- **KPI listings:** keep `codeblock` (gray box) treatment; change inner font
  from `\ttfamily` to `\sffamily` (sans-serif). Keep the Tangelo left border.
- **Inline values within prose:** integrated into the sentence, optionally in
  `\textbf{}` for emphasis. Used when ≤2 values in a single thought
  (e.g. LCOH + discount rate, NAV + selling price).
- **Bulleted KPI lists ≥3 items:** stay inside `codeblock` (matches Roberto's
  notebook output style — these are visually framed as "results").
- **Tables:** `tabular` for ≤30 rows (with `\needspace{40mm}` to prevent
  splitting); `longtable` for the 264-row BOP streams table (with repeating
  header row).

---

## 6. Data sources — derivable vs TODO

### Derivable in template (no engine changes)

| Field | Formula | Inputs |
|---|---|---|
| `avg_power_density_kw_cm2` | `max_power_kw / total_electrode_area_cm2` | step1, step3 |
| `yearly_h2_kg` | `daily_h2_production_kg * 365` | step3 |
| `yearly_energy_kwh` | `daily_energy_consumption_kwh * 365` | step3 |
| `yearly_electricity_cost_usd` | `daily_electricity_cost_usd * 365` | step3 |
| `capacity_factor` | `avg_power_kw / max_power_kw` | step1 |
| `total_stack_replacement_cost` | `MEA_replacement_per_stack * n_stacks` | step4, step3 input |
| `n_stacks_replaced_per_round` | `n_stacks` (catalyst replaced 1× per stack at EOL) | step3 input |
| `membrane_resistance_ohm_cm2` | `thickness_cm / conductivity` | step2.membrane |
| `total_anode_catalyst_g` | from step4 `catalyst_breakdown.catalyst_total_g` | step4 |
| `catalyst_per_replacement_round_g` | TBD: Roberto's example (1600 → 240) is 15%, not 100% — likely accounts for recycled catalyst rate. **Implementation must inspect the notebook formula in `LCOH-v1.5-40-local.ipynb` cell ~4400 to verify exact derivation before coding** | step4 |

### Computed from BOP streams artifact (loaded by pdf_service.py)

| Field | Formula | Inputs |
|---|---|---|
| `Average_ton_water_consumed_per_year` | `mean(stream S-101 flow over hours) * 8760 / 1000` | bop_streams_dict |
| `pfd_streams_table_at_peak` | `bop_streams_dict[hour_of_max_power_input]` filtered to streams S-101..S-111 | bop_streams_dict + step1 |

### TODO (commented placeholder, renders as `—`)

```latex
%# TODO 2026-04-26 — Number of shutdowns
%#   Inputs: step5 operation_log.parquet, count of transitions
%#           where Current density (A/cm2) goes from >0 to ≤0
%#   Output: integer count for "Number of shutdowns" KPI
%#   Rendered as: "—" until engine surfaces this.
%#   Suggested implementation: add `n_shutdowns: int` to
%#   step5 output_summary in _extract_step5().
```

(Note: water consumption was originally TODO but is **derivable** from BOP
streams once `bop_streams.json` is loaded. So only `n_shutdowns` remains as
true TODO.)

---

## 7. Plant Flow Diagram (PFD) implementation

### File: `app/services/plant_diagram_service.py`

```
def generate_plant_diagram(
    base_image_path: Path,        # PEMPFD1.png
    overlay_image_path: Path,     # Calicat-PFD.png
    n_stacks: int,
    n_cells_per_stack: int,
    max_power_kw: float,
    capacity_factor: float,
    yearly_h2_ton: float,
    yearly_water_ton: float,
    streams_at_peak: list[dict],  # PFD_printed_df rows
    output_dir: Path,
) -> Path:
    """Compose annotated PFD using Pillow."""
```

**Implementation mirrors notebook cells around line 4554–4700:**

1. Open base PNG with `PIL.Image.open(base_image_path)`.
2. Use `ImageDraw.Draw(img)` for text/rect operations.
3. Resolve font: try `DejaVuSans.ttf` (matplotlib-bundled); fallback to
   `ImageFont.load_default()`. **Never hardcode arial.ttf** (Windows-only).
4. Draw text overlays at the same pixel coordinates as the notebook:
   - (73, 565)  → water consumption label
   - (73, 955)  → peak power + capacity factor
   - (1404, 410) → yearly H₂ generation
   - (75, 70)   → "Train 1- PFD: Hydrogen Plant" title
   - (835, 900) → "..." (ellipsis between stack icons)
   - (505, 1115) → copyright line
   - (809, 1007) → "{n_stacks} stacks" with white bg rect
   - (975, 905)  → "{n_cells} cells" with white bg rect
5. Draw the streams table at top-left (1155, 625) using a small helper
   `_draw_table(draw, top_left, table_data, col_widths, row_height)`
   ported from the notebook's `draw_table` function.
6. Paste `Calicat-PFD.png` overlay at (1420, 60).
7. Draw 2-pixel black border at margin=18.
8. Save as PNG to `output_dir / "plant_diagram.png"` and return Path.

### Hook in `pdf_service.py`

After the existing chart-generation block, add:

```
# Plant diagram (PFD)
if step1_summary and step3_summary and step3_step_obj:
    try:
        bop_streams = _load_bop_streams_artifact(scenario_id, db)  # see §8
        diagram_inputs = _compute_pfd_inputs(
            step1_summary, step3_summary, step3_step_obj, bop_streams
        )
        diagram_path = generate_plant_diagram(
            base_image_path=_TEMPLATE_DIR / "PEMPFD1.png",
            overlay_image_path=_TEMPLATE_DIR / "Calicat-PFD.png",
            output_dir=tmppath,
            **diagram_inputs,
        )
        chart_paths["plant_diagram"] = str(diagram_path)
    except Exception as exc:
        logger.warning("Failed to generate PFD: %s", exc)
```

If generation fails (missing assets, corrupt artifact, font issues), the
template uses `\BLOCK{if charts.get('plant_diagram')}` to gracefully skip,
matching the existing pattern for all other charts.

---

## 8. BOP streams artifact loading

The `bop_streams.json` artifact is produced by step 3's extractor and stored
in the artifact volume. It is keyed by hour index (`"0"` through `"N-1"`),
each value being a list of stream dicts.

### New helper in `pdf_service.py`

```
async def _load_bop_streams(
    db: AsyncSession, scenario_id: uuid.UUID
) -> dict[str, list[dict]] | None:
    """Load and parse bop_streams.json from the step 3 artifact.

    Returns None if the artifact is missing (older scenarios) so the template
    can gracefully omit the streams table.
    """
```

Implementation reuses `artifact_service.get_artifact_bytes(scenario_id, 3,
"bop_streams.json")` (or equivalent — check the existing API surface in
`artifact_service.py` during implementation).

### Template handling

- If `bop_streams` is None: render the BOP streams table block as a
  `\textit{textgrey}` notice: *"BOP stream properties not available for this
  scenario."*
- If present: iterate via `\BLOCK{for hour, streams in bop_streams.items()}`
  inside a `longtable` with:
  - First row of each hour group: `\rowcolor{tangelo100}` for visual grouping
  - Header row repeats on every page via `\endhead`

---

## 9. Pagination strategy

| Element | Mechanism | Reason |
|---|---|---|
| Section boundaries (3, 4, 5, 6, 7, 8, 9) | Explicit `\newpage` | Each section is a distinct narrative unit |
| Within-section figure + caption | `\begin{figure}[H]` (existing) | Float-locked, no jumping |
| Small tables (≤24 rows) | `tabular` with `\needspace{50mm}` before | Prevents header/last-row split |
| 264-row BOP streams table | `longtable` with `\endhead` | Multi-page with repeating header |
| Codeblocks | Existing `breakable=true` (already set) | Allows splitting if huge |

**Removed from current template:** the 9 hard `\newpage` directives that
arbitrarily break the document into "PAGE 1", "PAGE 2", etc. Only the 7
section-boundary `\newpage`s remain.

---

## 10. Error handling

| Scenario | Behavior |
|---|---|
| `bop_streams.json` artifact missing | Template renders italic notice; rest of report unaffected |
| `PEMPFD1.png` or `Calicat-PFD.png` asset missing | PFD chart skipped via `if charts.get('plant_diagram')` guard; warning logged |
| Pillow font resolution fails | PFD function falls back to `ImageFont.load_default()`; warning logged |
| Any single chart fails | Existing pattern: `try/except` wraps each chart; absent charts gracefully omitted |
| pdflatex compilation fails | Existing pattern: raises `RuntimeError` with first 5 LaTeX errors |
| Step summary missing | Existing `\BLOCK{if stepN_summary}` guards continue to work |

---

## 11. Testing approach

### Smoke tests (extend `tests/services/test_pdf_service.py`)

1. **End-to-end render** — Use existing fixture scenario (with all 5 steps
   complete) and assert `generate_pdf` returns non-empty bytes starting with
   `%PDF`. Verifies pdflatex compiles the new template.
2. **PFD generation** — Direct test of `generate_plant_diagram` with mock
   inputs; assert returned PNG is non-empty and dimensions match base image
   (1700×1170 ± overlay).
3. **BOP streams missing** — Render with a scenario where step 3 artifact
   has been deleted; assert pdf still compiles, contains the "not available"
   notice. Implementation will expose `_render_template_only()` as a
   testable helper that returns the rendered .tex string before pdflatex
   is invoked, so the test can assert on substrings.
4. **TODO renders as em-dash** — Assert "Number of shutdowns" line appears
   with `—` value, not `None` or `N/A`.

### Manual verification (post-implementation, before merge)

1. Generate PDF for an existing fixture scenario, eyeball:
   - No orphan tables (last row alone on next page)
   - No orphan figure captions
   - longtable header repeats correctly across pages
   - PFD text overlays land in the correct visual positions on the diagram
   - Codeblocks render in sans-serif (not monospace)
   - Section headings (`\section*`) are not orphaned at page bottom

---

## 12. Acceptance criteria

- [ ] All Roberto narrative passages from the reference Word are present in the
      rendered PDF, with values dynamically substituted.
- [ ] All gray "results boxes" (codeblocks) render in sans-serif.
- [ ] PFD appears at the end of "Plant Power Profile" section with
      live-annotated values (n_stacks, n_cells, peak power, capacity factor,
      H₂/year, water/year, streams table at peak hour).
- [ ] BOP power consumption table (24 rows) does not split mid-table.
- [ ] BOP stream properties table (264 rows) uses longtable with header
      repeating on every page.
- [ ] Appendix contains all 5 "improvement" charts not in Roberto's report.
- [ ] All 14 charts the engine generates are embedded somewhere in the PDF
      (8 in narrative sections + 5 in appendix + 1 PFD = 14 total).
- [ ] `Number of shutdowns` line displays `—` with TODO comment in source.
- [ ] No regression: existing scenarios without all steps complete still
      render gracefully (omit missing sections without errors).
- [ ] pdflatex compiles cleanly (no `!` errors in stdout).
- [ ] Smoke tests in `test_pdf_service.py` pass.

---

## 13. Out of scope (deferred)

- Engine changes to surface `n_shutdowns` natively in step 5 output.
- True PDF accessibility (tagged PDF / alt text on images).
- Multi-language support — narrative is English only.
- Watermarking with Stripe subscription tier (separate workstream).
- Per-tier feature gating of report sections.

These are explicitly NOT addressed by this spec and require their own
brainstorming + spec cycle when prioritized.
