# Report Charts Alignment — Design

**Goal:** Align the web and PDF report to match the 9-page Calicat reference format (docs/formato/123.png, 456.png, 789.png).

**Reference images:** 12 charts across 9 pages. Current state: 4 charts (2 correct, 2 wrong type).

## Changes

1. **output_extractor.py** — Extract degradation time series + LCOH yearly data + EOL KPIs from step 5
2. **charts.html** — 8 new Chart.js macros + fix power profile (line→bar) + fix LCOH (doughnut→bar)
3. **chart_service.py** — 8 new matplotlib functions + fix 2 existing
4. **step_results_full.html** — Wire new charts to step 5
5. **pdf_service.py** — Generate and pass all new charts
6. **report.tex** — Full restructure: Calicat branding, disclaimer, all 12 charts, matching text

## Chart Inventory

| # | Name | Type | Data Source |
|---|---|---|---|
| 1 | Polarization curve | line | Step 2 chart_pol_* |
| 2 | H2 Crossover | line | Step 2 chart_cross_* |
| 3 | Power profile | **bar** (was line) | Step 1 chart_hours/power |
| 4 | Voltage & HFR over time | line | Step 5 chart_deg_* |
| 5 | H2 production over time | line | Step 5 chart_deg_* |
| 6 | Current density drop | line | Step 5 chart_deg_* |
| 7 | Loading & membrane degradation | dual-axis | Step 5 chart_deg_* |
| 8 | Membrane & H2 crossover | dual-axis | Step 5 chart_deg_* |
| 9 | Discounted LCOH by year | stacked bar | Step 5 chart_lcoh_* |
| 10 | LCOH contributions | **bar** (was doughnut) | Step 5 contributions |
| 11 | Net cash flow | line/area | Step 5 chart_lcoh_* |
| 12 | H2 production by year | bar | Step 5 chart_lcoh_* |
