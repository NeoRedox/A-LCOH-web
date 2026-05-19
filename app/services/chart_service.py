"""Chart generation service — matplotlib charts for PDF reports.

Every chart replicates the original Calicat LCOH-v1.5-40.ipynb notebook.
Styles are loaded from ``app/calicat.mplstyle``; chart functions only set
data-dependent properties (colours, labels, limits, twin-axis accents).

Cyclomatic complexity: each generate_* = 2 (data guard + render)
Algorithmic complexity: O(N) per chart (O(N×S) for the stacking chart)
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                     # noqa: E402
import matplotlib.ticker as mticker                 # noqa: E402
import numpy as np                                  # noqa: E402
import pandas as pd                                 # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

# ── Load centralized style ──────────────────────────────────────────────────
_STYLE_PATH = Path(__file__).resolve().parent.parent / "calicat.mplstyle"
if _STYLE_PATH.exists():
    plt.style.use(str(_STYLE_PATH))

# ── Calicat colour palette ──────────────────────────────────────────────────
_C1 = "#FD6231"   # primary orange
_C2 = "#FEA183"   # secondary light orange
_C3 = "#3D3D3D"   # dark gray (twin-axis accent, reference lines)
_C4 = "#B6B6B6"   # light gray

# ── Calicat sequential colormap for optimization heatmaps ───────────────────
# Same color stops are exported as JSON for the Plotly frontend so the
# interactive 3D and the static PNG share an identical color scale.
_CALICAT_CMAP_STOPS = ["#F5F5F5", _C2, _C1, _C3]
_CALICAT_CMAP = LinearSegmentedColormap.from_list(
    "calicat_seq", _CALICAT_CMAP_STOPS
)
_CALICAT_CMAP_R = _CALICAT_CMAP.reversed()


def calicat_cmap_for_objective(objective: str) -> LinearSegmentedColormap:
    """Return the Calicat colormap matching the objective semantics.

    For min_lcoh (lower=better) we use the reversed cmap so that winning
    cases land on deep orange; for max_nav (higher=better) the direct cmap.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    return _CALICAT_CMAP if objective == "max_nav" else _CALICAT_CMAP_R


# ── Shared helpers ──────────────────────────────────────────────────────────

def _year_xtick_stride(n: int) -> int:
    """Pick a stride so at most ~12 year labels are drawn on the x-axis.

    1..12 years → 1 (every year), 13..24 → 2 (every other), 25..36 → 3, etc.
    Avoids label overlap on yearly bar charts without dropping the bars
    themselves — only the tick text is decimated.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return max(1, (n + 11) // 12)


def _apply_year_xticks(
    ax: plt.Axes, positions, years: list[int]
) -> None:
    """Draw labels only every ``_year_xtick_stride(N)`` years but keep a
    visible tick mark under every bar.

    The shared calicat.mplstyle hides ticks (``xtick.major.size: 0``); this
    helper re-enables short major ticks at labeled positions and shorter
    minor ticks at the unlabeled positions, so the x-axis spine reads as
    complete even when only a subset of years carries text.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(Y) where Y is len(years)
    """
    stride = _year_xtick_stride(len(years))
    ax.set_xticks(list(positions), minor=True)
    ax.set_xticks(list(positions)[::stride])
    ax.set_xticklabels([str(years[i]) for i in range(0, len(years), stride)])
    ax.tick_params(axis="x", which="major", length=6, width=1.0, color="#333333")
    ax.tick_params(axis="x", which="minor", length=3, width=0.8, color="#666666")


def _save(fig: plt.Figure, path: Path) -> Path:
    """Save figure and close. Uses savefig.bbox from mplstyle.

    Skips tight_layout() when the figure already has a layout engine set
    (e.g. constrained_layout=True) because matplotlib refuses to switch
    engines once a colorbar is attached.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if fig.get_layout_engine() is None:
        fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def _no_data(output_dir: Path, filename: str) -> Path:
    """Placeholder figure when no data is available.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    fig, ax = plt.subplots(figsize=(6, 4.5))
    ax.text(0.5, 0.5, "No data", ha="center", va="center", fontsize=14)
    ax.axis("off")
    return _save(fig, output_dir / filename)


def _twin_accent(ax2: plt.Axes) -> None:
    """Re-enable and style the secondary y-axis for twin-axis charts.

    mplstyle hides right spine globally; this restores it with dark-gray accent.
    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    ax2.spines["right"].set_visible(True)
    ax2.spines["right"].set_color(_C3)
    ax2.spines["right"].set_linewidth(1.5)
    ax2.tick_params(color=_C3, labelcolor=_C3)
    ax2.yaxis.label.set_color(_C3)


def _legend_below(
    ax: plt.Axes,
    *,
    handles: list | None = None,
    labels: list | None = None,
    ncol: int | None = None,
) -> None:
    """Place the legend below the axes with a thin bordered frame.

    Mirrors the Hydrogen Crossover layout so labels never overlap the plot
    area. Adds extra bottom anchor so the x-axis title stays visually
    separated from the legend block, and draws a subtle border around it.

    When ``ncol`` is omitted it is chosen automatically from the number of
    entries (1 for ≤3, 2 for ≤6, 3 otherwise) to keep the legend compact.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(L) where L is the number of legend entries
    """
    if handles is None or labels is None:
        handles, labels = ax.get_legend_handles_labels()
    if ncol is None:
        n = len(labels)
        ncol = 1 if n <= 3 else (2 if n <= 6 else 3)
    leg = ax.legend(
        handles, labels,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.45),
        ncol=ncol,
        frameon=True,
        fontsize="small",
        borderpad=0.5,
        handlelength=2.0,
    )
    frame = leg.get_frame()
    frame.set_edgecolor("#bcbcbc")
    frame.set_linewidth(0.6)
    frame.set_facecolor("white")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 1 — Polarization Curve  (step 2)
# Notebook: j_list vs OCV, HFR_addedV, Cell_V
# ═════════════════════════════════════════════════════════════════════════════

def generate_polarization_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Polarization curve of Electrolyzer and contributions.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N)
    """
    cd = s.get("chart_pol_current_density", [])
    if not cd:
        return _no_data(output_dir, "polarization_curve.png")

    ocv = s.get("chart_pol_ocv", [])
    cell_v = s.get("chart_pol_cell_voltage", [])
    hfr_free = s.get("chart_pol_hfr_free", [])

    fig = plt.figure(figsize=(5.5, 4.5), linewidth=2)
    plt.plot(cd, ocv, _C4, label="Open Circuit Voltage")
    # HFR-free voltage ≈ OCV + anode overpotential (replaces HFR_addedV)
    plt.plot(cd, hfr_free, _C3, label="HFR free Voltage")
    plt.plot(cd, cell_v, _C1, label="Cell Voltage")

    # Matches the frontend Chart.js config (charts.html: y.min=1, y.max=2.5).
    # Cell voltage is bounded below by OCV ≈ 1.23 V; clipping at 1 V keeps
    # the curve readable without showing meaningless space near zero.
    plt.ylim(1, 2.5)
    plt.title(
        "Polarization curve of Electrolyzer and contributions.",
        y=1.02,
    )
    plt.ylabel("Voltage (V)")
    plt.xlabel("Current Density (A/cm\u00B2)")
    _legend_below(plt.gca())
    return _save(fig, output_dir / "polarization_curve.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 2 — Hydrogen Crossover  (step 2)
# ═════════════════════════════════════════════════════════════════════════════

def generate_crossover_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Hydrogen crossover dual-axis chart.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N)
    """
    cd = s.get("chart_cross_current_density", [])
    if not cd:
        return _no_data(output_dir, "crossover.png")

    flux = s.get("chart_cross_h2_flux", [])
    h2_pct = s.get("chart_cross_h2_pct", [])
    h2_grc = s.get("chart_cross_h2_grc", [])

    fig, ax1 = plt.subplots(figsize=(5.5, 4.5), linewidth=2)
    ax2 = ax1.twinx()

    ax2.plot(cd, flux, _C3,
             label="Hydrogen crossover Flux (mmol/m\u00B2/s)")
    ax1.plot(cd, h2_pct, _C1,
             label="H\u2082 in O\u2082 without recombination (%)")
    ax1.plot(cd, h2_grc, _C2,
             label="H\u2082 in O\u2082 with recombination (%)")

    ax2.set_ylabel("Flux (mmol/m\u00B2/s)")
    ax1.set_ylabel("Percentage of H\u2082 in O\u2082 (%)")
    ax1.set_xlabel("Current Density (A/cm\u00B2)")
    plt.title("Hydrogen Crossover", y=1.01)
    # Both quantities are physically non-negative: a percentage in O2 and a
    # mass flux. Anchor both y-axes at 0 to avoid showing meaningless
    # negative space below the data.
    ax1.set_ylim(bottom=0)
    ax2.set_ylim(bottom=0)
    _twin_accent(ax2)
    h1, l1 = ax1.get_legend_handles_labels()
    h2_, l2 = ax2.get_legend_handles_labels()
    _legend_below(ax1, handles=h1 + h2_, labels=l1 + l2)
    return _save(fig, output_dir / "crossover.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 3 — Power Profile simple  (step 1)
# No direct notebook equivalent; uses notebook colours.
# ═════════════════════════════════════════════════════════════════════════════

def generate_power_profile_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Power profile — daily bar or annual area.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N)
    """
    hours = s.get("chart_hours", [])
    power = s.get("chart_power_kw", [])
    avg_kw = s.get("avg_power_kw", 0)
    if not hours or not power:
        return _no_data(output_dir, "power_profile.png")

    max_h = max(hours)
    is_yearly = max_h > 48

    fig, ax = plt.subplots(figsize=(6.0, 4.8))
    if is_yearly:
        days = [h / 24 for h in hours]
        ax.fill_between(days, power, color=_C1, alpha=0.6)
        ax.plot(days, power, color=_C1, linewidth=0.5)
        ax.axhline(y=avg_kw, color=_C3, linestyle="--", linewidth=1.5,
                    label=f"Avg: {avg_kw:.0f} kW")
        ax.set_xlabel("Operating time (days)")
    else:
        ax.bar(hours, power, color=_C1, width=0.8)
        ax.plot(hours, power, color=_C2, linewidth=1.5,
                label="Power Generation Curve")
        ax.set_xlabel("Hour of the day (h)")

    ax.set_ylabel("Electrolyzer Power (kW)")
    ax.set_title("Electrolyzer Power Profile (kW)")
    _legend_below(ax)
    return _save(fig, output_dir / "power_profile.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 4 — Electrolyzer Power Profile stacking  (step 3)
# EXACT replica of notebook lines 3817-3876
# ═════════════════════════════════════════════════════════════════════════════

def generate_power_profile_stacked_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Electrolyzer power profile with stacking bars.

    Each visible "cell" = one stack's power contribution.
    Gray bar at top = BOP/PSU overhead.  Coral line = input power.
    Dark-gray line = accumulated H₂ on right axis.

    Cyclomatic complexity: 8
    Algorithmic complexity: O(N × S) where N=hours, S=n_stacks
    """
    hours = s.get("chart_pp_hours", [])
    if not hours:
        return _no_data(output_dir, "power_profile_stacked.png")

    if _STYLE_PATH.exists():
        plt.style.use(str(_STYLE_PATH))

    stack_e = np.array(s.get("chart_pp_stack_energy", []), dtype=float)
    h2_cum = s.get("chart_pp_h2_cumulative", [])
    plant_energy = np.array(s.get("chart_pp_plant_energy", []), dtype=float)
    power_input = s.get("chart_pp_power_input", [])
    n_stacks: int = int(s.get("chart_pp_n_stacks", 1))
    n_trains: int = int(s.get("chart_pp_n_trains", 1))
    daily_energy = s.get("daily_energy_consumption_kwh", 0)
    daily_cost = s.get("daily_electricity_cost_usd", 0)

    # Per-train rendering. Engine semantics:
    #   stack_e       — energy across all stacks of ONE train (per-train)
    #   plant_energy  — whole-plant energy (sum across trains)
    #   power_input   — whole-plant input curve
    # Mirror app/templates/components/charts.html `_buildDatasets`:
    # divide whole-plant quantities by n_trains to land on a per-train scale.
    n_trains_safe = max(n_trains, 1)
    single_stack = stack_e / max(n_stacks, 1)                # per single stack
    plant_per_train = (
        plant_energy / n_trains_safe
        if len(plant_energy) == len(hours)
        else stack_e                                          # already per-train
    )
    power_input_per_train = (
        [v / n_trains_safe for v in power_input]
        if power_input and len(power_input) == len(hours)
        else power_input
    )

    x = hours
    fig, ax1 = plt.subplots(figsize=(6.5, 5.25))
    ax2 = ax1.twinx()

    ax1.set_title(
        "Electrolyzer power profile per Train (kW)",
        loc="center", y=1.09,
    )
    ax1.text(
        0.2, 1.035,
        f"Daily energy consumption: {daily_energy:,.0f} (kWh/day)",
        ha="center", va="bottom", transform=ax1.transAxes, size=8.5,
    )
    ax1.text(
        0.8, 1.035,
        f"Daily electricity cost: ${daily_cost:,.2f} (USD/day)",
        ha="center", va="bottom", transform=ax1.transAxes, size=8.5,
    )

    # Coral line: power generation / input curve (per train)
    if power_input_per_train and len(power_input_per_train) == len(hours):
        ax1.plot(x, power_input_per_train, label="Power Generation Curve",
                 color=_C2)

    # Stacked bars: each segment = one stack's contribution within one train.
    bottom = np.zeros(len(x))
    for i in range(1, n_stacks + 1):
        ax1.bar(x, single_stack, bottom=bottom, color=_C1,
                label=f"Stack {i}" if n_stacks < 10 else None)
        bottom += single_stack
    # Top gray bar: BoP / PSU overhead per train.
    bop = np.maximum(0, plant_per_train - bottom)
    ax1.bar(x, bop, bottom=bottom, color=_C4, label="BOP Power")

    ax1.set_ylabel("Electrolyzer Power (kW)")

    # Dark-gray line: accumulated H₂ (right axis)
    h2_cum_per_train = (
        [v / n_trains_safe for v in h2_cum] if h2_cum else h2_cum
    )
    ax2.plot(x, h2_cum_per_train, color=_C3,
             label="Daily hydrogen production (kg)")
    ax2.set_ylabel("Accumulated hydrogen production (kg of H\u2082/day)")
    _twin_accent(ax2)

    # X-axis: hours 0..24 with ticks every 2
    max_h = max(hours) if hours else 0
    if max_h > 48:
        ax1.set_xlabel("Operating time (days)")
    else:
        ax1.set_xlabel("Hour of the day (h)")
        xticks = np.arange(0, max_h + 2, 2)
        ax1.set_xticks(xticks)
        ax1.set_xticks(np.arange(1, max_h + 1, 2), minor=True)

    h1, l1 = ax1.get_legend_handles_labels()
    h2_, l2 = ax2.get_legend_handles_labels()
    if n_stacks >= 10:
        # Collapse repeated "Stack i" entries into one bulk entry.
        stack_handles = [h for h, lab in zip(h1, l1) if lab.startswith("Stack ")]
        other = [(h, lab) for h, lab in zip(h1, l1) if not lab.startswith("Stack ")]
        h1 = [stack_handles[0]] + [h for h, _ in other] if stack_handles else [h for h, _ in other]
        l1 = ([f"Stacks (×{n_stacks})"] if stack_handles else []) + [lab for _, lab in other]
    _legend_below(ax1, handles=h1 + h2_, labels=l1 + l2)

    return _save(fig, output_dir / "power_profile_stacked.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 5 — Voltage and HFR free cell voltage over time  (step 5)
# Notebook: Model_at_hour_df
# ═════════════════════════════════════════════════════════════════════════════

def generate_voltage_over_time_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Voltage and HFR-free cell voltage over time.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N)
    """
    # Prefer chart_lt_* (1 sample/day at peak hour) so degradation is visible
    # without diurnal saw-tooth; fall back to chart_deg_* (hourly) for older
    # scenarios extracted before chart_lt_* was added.
    hours = s.get("chart_lt_hours") or s.get("chart_deg_hours", [])
    if not hours:
        return _no_data(output_dir, "voltage_over_time.png")

    t = [h / 1000 for h in hours]
    cell_v = s.get("chart_lt_cell_voltage") or s.get("chart_deg_cell_voltage", [])
    hfr_free = s.get("chart_lt_hfr_free_voltage") or s.get("chart_deg_hfr_free_voltage", [])

    fig = plt.figure(figsize=(5.5, 4.8))
    plt.plot(t, cell_v, _C1, label="Cell Voltage")
    plt.plot(t, hfr_free, _C3, linestyle="dashed", label="HFR free Voltage")
    plt.title(
        "Voltage and HFR free cell voltage over time.",
        y=1.008,
    )
    plt.ylabel("Voltage (V)")
    plt.xlabel("Operating hours (kh)")
    _legend_below(plt.gca())
    plt.ylim(1.2, 2.5)
    return _save(fig, output_dir / "voltage_over_time.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 6 — Hydrogen production rate over time  (step 5)
# ═════════════════════════════════════════════════════════════════════════════

def generate_h2_production_over_time_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Hydrogen production rate over time (kg/h).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N)
    """
    # Prefer chart_lt_* (1 sample/day at peak hour) — see voltage chart above.
    hours = s.get("chart_lt_hours") or s.get("chart_deg_hours", [])
    if not hours:
        return _no_data(output_dir, "h2_production_time.png")

    t = [h / 1000 for h in hours]
    # Notebook converts mol → kg: mol * 2 / 1000.  Our data is already in mol.
    h2_mol = s.get("chart_lt_h2_production_mol") or s.get("chart_deg_h2_production_mol", [])
    if h2_mol:
        h2_kg_h = [m * 2 / 1000 for m in h2_mol]
    else:
        h2_kg_h = s.get("chart_lt_h2_production") or s.get("chart_deg_h2_production", [])

    fig = plt.figure(figsize=(5.5, 4.8))
    plt.plot(t, h2_kg_h, _C1, label="H\u2082 production drop")
    plt.title(
        "Hydrogen production rate over time",
        y=1.008,
    )
    plt.ylabel("Production rate (kg/h)")
    plt.xlabel("Operating hours (kh)")
    _legend_below(plt.gca())
    plt.ylim(0)
    return _save(fig, output_dir / "h2_production_time.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 7 — Current density drop over time  (step 5)
# ═════════════════════════════════════════════════════════════════════════════

def generate_current_density_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Current density drop over time.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N)
    """
    # Prefer chart_lt_* (1 sample/day at peak hour) — see voltage chart above.
    hours = s.get("chart_lt_hours") or s.get("chart_deg_hours", [])
    if not hours:
        return _no_data(output_dir, "current_density_drop.png")

    t = [h / 1000 for h in hours]
    cd = s.get("chart_lt_current_density") or s.get("chart_deg_current_density", [])

    fig = plt.figure(figsize=(5.5, 4.8))
    plt.plot(t, cd, _C1, label="Current density drop")
    plt.title(
        "Current density drop over time (A/cm\u00B2)",
        y=1.008,
    )
    plt.ylabel("Current density (A/cm\u00B2)")
    plt.xlabel("Operating hours (kh)")
    _legend_below(plt.gca())
    return _save(fig, output_dir / "current_density_drop.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 8 — Membrane and Catalyst degradation  (step 5)
# ═════════════════════════════════════════════════════════════════════════════

def generate_membrane_catalyst_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Membrane and catalyst degradation dual-axis.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N)
    """
    hours = s.get("chart_deg_hours", [])
    if not hours:
        return _no_data(output_dir, "membrane_catalyst_deg.png")

    t = [h / 1000 for h in hours]
    loading = s.get("chart_deg_loading", [])
    mem_thick = s.get("chart_deg_membrane_thickness_um", [])

    fig, ax = plt.subplots(figsize=(5.5, 4.8))
    plt.title("Membrane and Catalyst degradation",
              y=1.008)
    ax2 = ax.twinx()

    lns1 = ax.plot(t, loading, color=_C1, label="Loading")
    lns2 = ax2.plot(t, mem_thick, color=_C3, label="Membrane Thickness")

    lns = lns1 + lns2
    labs = [ln.get_label() for ln in lns]

    ax.set_xlabel("Operating hours (kh)")
    ax.set_ylabel("Loading (mg/cm\u00B2)")
    ax2.set_ylabel("Membrane thickness (\u03BCm)")
    ax2.set_ylim([0, 300])
    _twin_accent(ax2)
    _legend_below(ax, handles=lns, labels=labs)
    return _save(fig, output_dir / "membrane_catalyst_deg.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 10 — Membrane degradation and H₂ crossover  (step 5)
# ═════════════════════════════════════════════════════════════════════════════

def generate_membrane_crossover_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Membrane degradation and H₂ crossover dual-axis.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N)
    """
    hours = s.get("chart_deg_hours", [])
    if not hours:
        return _no_data(output_dir, "membrane_crossover.png")

    t = [h / 1000 for h in hours]
    h2_cross = s.get("chart_deg_h2_crossover_pct", [])
    mem_thick = s.get("chart_deg_membrane_thickness_um", [])

    fig, ax = plt.subplots(figsize=(5.5, 4.8))
    plt.title("Membrane degradation and H\u2082 crossover",
              y=1.01)
    ax2 = ax.twinx()

    lns1 = ax.plot(t, h2_cross, color=_C1,
                   label="Crossover flux mmol/m\u00B2s")
    lns2 = ax2.plot(t, mem_thick, color=_C3,
                    label="Membrane Thickness")

    lns = lns1 + lns2
    labs = [ln.get_label() for ln in lns]

    ax.set_xlabel("Operating hours (kh)")
    ax.set_ylabel("H\u2082 crossover flux (mmol/m\u00B2/s)")
    ax2.set_ylabel("Membrane thickness (\u03BCm)")
    ax2.set_ylim([0, 200])
    _twin_accent(ax2)
    _legend_below(ax, handles=lns, labels=labs)
    return _save(fig, output_dir / "membrane_crossover.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 12 — Yearly costs per kg  (step 5)
# Notebook: grouped bars (CAPEX, Reposition, Electricity) per year
# ═════════════════════════════════════════════════════════════════════════════

def generate_lcoh_yearly_stacked_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Costs of the electrolyzer plant — LCOH grouped bar per year.

    Divides each year's costs by that year's H₂ production to get $/kg.
    Notebook uses grouped (not stacked) bars.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(Y)
    """
    years = s.get("chart_lcoh_years", [])
    if not years:
        return _no_data(output_dir, "lcoh_yearly_stacked.png")

    lcoh_val = s.get("lcoh_usd_per_kg", 0)
    h2_prod = np.array(s.get("chart_lcoh_h2_produced", []), dtype=float)
    h2_safe = np.where(h2_prod > 0, h2_prod, 1.0)

    capex = np.array(s.get("chart_lcoh_lev_capex", []), dtype=float) / h2_safe
    repl = np.array(s.get("chart_lcoh_lev_replacement", []), dtype=float) / h2_safe
    elec = np.array(s.get("chart_lcoh_lev_electricity", []), dtype=float) / h2_safe

    bar_w = 0.25
    br1 = np.arange(len(years))
    br2 = br1 + bar_w
    br3 = br2 + bar_w

    fig, _ax = plt.subplots(figsize=(6.5, 5.25))
    plt.bar(br1, capex, color=_C3, width=bar_w,
            label="CAPEX/H\u2082 production ($USD/kg)")
    plt.bar(br2, repl, color=_C2, width=bar_w,
            label="Stack replacement cost/H\u2082 ($USD/kg)")
    plt.bar(br3, elec, color=_C1, width=bar_w,
            label="Electricity cost/H\u2082 ($USD/kg)")

    plt.xlabel("Project Year")
    plt.ylabel("Costs ratios over production ($USD/kg of H\u2082)")
    _apply_year_xticks(plt.gca(), br1 + bar_w, years)
    plt.title(
        f"Costs of the electrolyzer plant, LCOH of {lcoh_val:.2f} ($USD/kg)",
        y=1.008,
    )
    _legend_below(plt.gca())

    return _save(fig, output_dir / "lcoh_yearly_stacked.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 13 — LCOH contributions bar  (step 5)
# ═════════════════════════════════════════════════════════════════════════════

_LCOH_COLORS: dict[str, str] = {
    "electricity_LCOH_contribution": _C1,
    "CAPEX_LCOH_contribution": _C3,
    "OandM_LCOH_contribution": _C2,
    "stackreposition_LCOH_contribution": _C4,
}
_LCOH_LABELS: dict[str, str] = {
    "electricity_LCOH_contribution": "Electricity",
    "CAPEX_LCOH_contribution": "Capex",
    "OandM_LCOH_contribution": "O&M",
    "stackreposition_LCOH_contribution": "Stack replacement",
}


def generate_lcoh_breakdown_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """LCOH specific contributions bar chart.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(C)
    """
    contributions = s.get("contributions", {})
    if not contributions:
        return _no_data(output_dir, "lcoh_breakdown.png")

    lcoh_val = s.get("lcoh_usd_per_kg", 0)
    labels = [_LCOH_LABELS.get(k, k) for k in contributions]
    values = list(contributions.values())
    colors = [_LCOH_COLORS.get(k, _C1) for k in contributions]

    plt.figure(figsize=(5.0, 3.3))
    bars = plt.bar(labels, values, width=0.55)
    for bar_obj, clr in zip(bars, colors):
        bar_obj.set_color(clr)

    plt.title(
        f"LCOH Specific contributions, {lcoh_val:.2f} ($USD/kg) total",
        y=1.02,
    )
    plt.xlabel("Expenses")
    plt.ylabel("Cost contribution per kg of H\u2082 ($USD/kg)")

    fig = plt.gcf()
    return _save(fig, output_dir / "lcoh_breakdown.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 14 — Accumulated Net Actual Value  (step 5)
# ═════════════════════════════════════════════════════════════════════════════

def generate_net_cash_flow_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Accumulated net actual value (levelized margin).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(Y)
    """
    years = s.get("chart_lcoh_years", [])
    margin = s.get("chart_lcoh_accum_margin", [])
    if not years:
        return _no_data(output_dir, "net_cash_flow.png")

    nav = margin[-1] if margin else 0

    br1 = np.arange(len(years))
    bar_w = 0.5

    fig, _ax = plt.subplots(figsize=(6.5, 5.25))
    plt.bar(br1, margin, color=_C1, width=bar_w,
            label="Levelized Margin ($USD)")

    plt.xlabel("Project Year")
    plt.ylabel("Net Actual Value (M$USD)")
    _apply_year_xticks(plt.gca(), br1, years)
    plt.grid(linewidth=0.1, axis="y")
    plt.title(
        f"Accumulated Net Actual Value of the project: {nav:.2f} (M$USD)",
        y=1.008,
    )
    _legend_below(plt.gca())

    return _save(fig, output_dir / "net_cash_flow.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 15 — Hydrogen Production Variation  (step 5)
# Notebook: stackplot H2 + bar Opex/kg
# ═════════════════════════════════════════════════════════════════════════════

def generate_h2_production_yearly_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Hydrogen production variation (yearly stack + opex overlay).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(Y)
    """
    years = s.get("chart_lcoh_years", [])
    h2_prod_kg = s.get("chart_lcoh_h2_produced", [])
    if not years:
        return _no_data(output_dir, "h2_production_yearly.png")

    h2_ton = [v / 1000 for v in h2_prod_kg]
    total_ton = round(sum(h2_ton), 1)

    # Opex per kg = (electricity + om + replacement) / h2_produced
    elec = s.get("chart_lcoh_lev_electricity", [])
    om = s.get("chart_lcoh_lev_om", [])
    repl = s.get("chart_lcoh_lev_replacement", [])
    opex_per_kg: list[float] = []
    for i, h2 in enumerate(h2_prod_kg):
        if h2 > 0 and i < len(elec):
            e = elec[i] if i < len(elec) else 0
            o = om[i] if i < len(om) else 0
            r = repl[i] if i < len(repl) else 0
            opex_per_kg.append((e + o + r) / h2)
        else:
            opex_per_kg.append(0)

    br1 = np.arange(len(years))

    fig, ax1 = plt.subplots(figsize=(6.5, 6.0))
    ax2 = ax1.twinx()

    ax1.stackplot(
        br1, h2_ton,
        colors=[_C4],
        labels=["Hydrogen production rate (Ton/year)"],
    )
    ax2.bar(
        br1, opex_per_kg, width=0.7,
        color=_C1,
        label="Opex costs per kg of hydrogen ($USD/kg)",
    )

    ax1.set_xlabel(
        f"Project Year, Produced hydrogen over lifetime: {total_ton:.0f} (Ton)",
    )
    ax1.set_ylabel("Hydrogen production rate (Ton/year)")
    ax2.set_ylabel("Opex Costs per kg of hydrogen ($USD/kg)")
    _apply_year_xticks(ax1, br1, years)
    plt.title("Hydrogen Production Variation",
              y=1.008)

    h1, l1 = ax1.get_legend_handles_labels()
    h2_, l2 = ax2.get_legend_handles_labels()
    _legend_below(ax2, handles=h1 + h2_, labels=l1 + l2)

    return _save(fig, output_dir / "h2_production_yearly.png")


# ═════════════════════════════════════════════════════════════════════════════
# CAPEX Breakdown (horizontal bar)  (step 4)
# No notebook equivalent — uses notebook colour palette.
# ═════════════════════════════════════════════════════════════════════════════

def generate_capex_breakdown_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """CAPEX cost breakdown horizontal bar chart.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(C)
    """
    label_map: dict[str, tuple[str, str]] = {
        "MEA_upfront_costs": ("MEA Upfront", "MEA_upfront_cost_in_plant"),
        "MEA_replacement_costs": ("MEA Replacement", "MEA_replacement_cost"),
        "BOP_cost_reference": ("BOP", "Plant_system_cost"),
        "Plant_installed_cost": ("Total Installed", "Electrolyzer_total_capex"),
    }
    categories: list[str] = []
    values: list[float] = []
    for key, (label, value_key) in label_map.items():
        section = s.get(key, {})
        categories.append(label)
        values.append(float(section.get(value_key, 0)))

    colors = [_C1, _C2, _C3, _C4]

    fig, ax = plt.subplots(figsize=(6, 3.0))
    bars = ax.barh(categories, values, color=colors, height=0.5)
    ax.set_xlabel("Cost ($USD)")
    ax.set_title("CAPEX Breakdown")

    def _fmt_compact(x: float, _: int) -> str:
        ax_ = abs(x)
        if ax_ >= 1e9:
            return f"{x/1e9:.1f}B $USD"
        if ax_ >= 1e6:
            return f"{x/1e6:.1f}M $USD"
        if ax_ >= 1e3:
            return f"{x/1e3:.0f}K $USD"
        return f"{x:.0f} $USD"

    ax.xaxis.set_major_locator(mticker.MaxNLocator(nbins=5))
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(_fmt_compact))
    ax.margins(x=0.18)
    for bar_obj, val in zip(bars, values):
        ax.text(
            bar_obj.get_width() + max(values) * 0.01,
            bar_obj.get_y() + bar_obj.get_height() / 2,
            f"{val:,.0f} $USD", va="center", fontsize=8,
        )
    return _save(fig, output_dir / "capex_breakdown.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 9 — Voltage drift over time  (step 5)
# Notebook: All_plots.py:448 voltage_drift_plot — single-axis, steelblue
# Adapted to Calicat palette (_C1 orange) for consistency with the rest of the PDF.
# ═════════════════════════════════════════════════════════════════════════════

def generate_voltage_drift_chart(
    s: dict[str, Any], output_dir: Path,
) -> Path:
    """Voltage drift over operating time (µV/h).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N)
    """
    hours_kh = s.get("chart_drift_hours_kh", [])
    if not hours_kh:
        return _no_data(output_dir, "voltage_drift.png")

    drift = s.get("chart_drift_uvh", [])

    fig, ax = plt.subplots(figsize=(5.5, 4.8))
    ax.plot(hours_kh, drift, color=_C1, label="Voltage drift (µV/h)")
    ax.set_title("Voltage drift and Energy consumption", y=1.01)
    ax.set_xlabel("Operating hours (kh)")
    ax.set_ylabel("Voltage drift (µV/h)")
    ax.set_ylim(bottom=0)
    _legend_below(ax)
    return _save(fig, output_dir / "voltage_drift.png")


# ═════════════════════════════════════════════════════════════════════════════
# Optimization Chart 1 — 3D Voxel Heatmap
# Ported from reference v2's thick_3d_voxel_heatmap, restyled with
# the Calicat palette. cmap="turbo" replaced by _CALICAT_CMAP.
# ═════════════════════════════════════════════════════════════════════════════

def optimization_3d_voxel_plot(
    mesh_df: pd.DataFrame, output_dir: Path, objective: str
) -> Path:
    """3D voxel heatmap: x=stacks, y=pressure, z=membrane_thickness_um, color=KPI.

    Ported from reference v2's thick_3d_voxel_heatmap, restyled with the
    Calicat palette. Percentile normalization (5/95) ensures contrast even
    with outliers.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(N) where N = cases
    """
    import matplotlib.colors as mcolors
    import matplotlib.cm as mcm
    from mpl_toolkits.mplot3d import Axes3D  # noqa: F401

    if mesh_df.empty:
        return _no_data(output_dir, "optimization_3d.png")

    kpi_col = "nav_musd" if objective == "max_nav" else "lcoh_usd_per_kg"
    df = mesh_df.dropna(subset=[kpi_col, "membrane_thickness_um"])
    if df.empty:
        return _no_data(output_dir, "optimization_3d.png")

    x_unique = np.sort(df["n_total_stacks"].unique())
    y_unique = np.sort(df["cathode_pressure_bar"].unique())
    z_unique = np.sort(df["membrane_thickness_um"].unique())
    nx, ny, nz = len(x_unique), len(y_unique), len(z_unique)

    values = df[kpi_col].values
    vmin, vmax = np.percentile(values, 5), np.percentile(values, 95)
    cmap = calicat_cmap_for_objective(objective)
    norm = mcolors.Normalize(vmin=vmin, vmax=vmax)

    voxels = np.zeros((nx, ny, nz), dtype=bool)
    colors = np.zeros((nx, ny, nz, 4))
    for ix, xv in enumerate(x_unique):
        for iy, yv in enumerate(y_unique):
            for iz, zv in enumerate(z_unique):
                point = df[
                    (df["n_total_stacks"] == xv)
                    & (df["cathode_pressure_bar"] == yv)
                    & (df["membrane_thickness_um"] == zv)
                ]
                if point.empty:
                    continue
                val = float(np.clip(point[kpi_col].mean(), vmin, vmax))
                voxels[ix, iy, iz] = True
                rgba = cmap(norm(val))
                colors[ix, iy, iz] = [rgba[0], rgba[1], rgba[2], 0.7]

    fig = plt.figure(figsize=(8, 6))
    ax = fig.add_subplot(111, projection="3d")
    ax.voxels(voxels, facecolors=colors, edgecolor="#888", linewidth=0.1)
    ax.grid(False)
    ax.set_xticks(np.arange(nx))
    ax.set_xticklabels(x_unique)
    ax.set_yticks(np.arange(ny))
    ax.set_yticklabels(y_unique)
    ax.set_zticks(np.arange(nz))
    ax.set_zticklabels(z_unique)
    ax.set_xlabel("Number of total stacks", fontweight="bold", labelpad=8)
    ax.set_ylabel("Cathode pressure (bar)", fontweight="bold", labelpad=8)
    ax.set_zlabel("Membrane thickness (μm)", fontweight="bold", labelpad=8)

    sm = mcm.ScalarMappable(cmap=cmap, norm=norm)
    sm.set_array([])
    cbar = fig.colorbar(sm, ax=ax, shrink=0.6, aspect=20, pad=0.1)
    cbar.set_label(
        "LCOH ($USD/kg)" if objective != "max_nav" else "NAV ($MUSD)",
        fontweight="bold",
    )
    fig.suptitle("Optimization sensitivity (3D)", fontweight="bold", y=0.94)
    return _save(fig, output_dir / "optimization_3d.png")


# ═════════════════════════════════════════════════════════════════════════════
# Optimization Chart 2 — 2D Faceted Heatmap (one subplot per membrane)
# More legible than the 3D voxel for printed output.
# ═════════════════════════════════════════════════════════════════════════════

def optimization_faceted_heatmap(
    mesh_df: pd.DataFrame, output_dir: Path, objective: str
) -> Path:
    """2D heatmap grid faceted by membrane. Each subplot: x=stacks, y=pressure, color=KPI.

    More legible than the 3D voxel for printed output. Numeric annotations
    on each cell. Layout: 1×N for ≤2 membranes, 2×ceil(N/2) otherwise.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(M·P·S)
    """
    if mesh_df.empty:
        return _no_data(output_dir, "optimization_faceted.png")

    kpi_col = "nav_musd" if objective == "max_nav" else "lcoh_usd_per_kg"
    df = mesh_df.dropna(subset=[kpi_col])
    membranes = sorted(df["membrane_name"].unique().tolist())
    if not membranes:
        return _no_data(output_dir, "optimization_faceted.png")

    import matplotlib.patheffects as path_effects

    n_cols = 1 if len(membranes) <= 2 else 2
    n_rows = int(np.ceil(len(membranes) / n_cols))
    fig, axes = plt.subplots(
        n_rows, n_cols, figsize=(5.5 * n_cols, 4.0 * n_rows), squeeze=False,
        constrained_layout=True,
    )
    cmap = calicat_cmap_for_objective(objective)
    vmin, vmax = np.percentile(df[kpi_col], 5), np.percentile(df[kpi_col], 95)

    for idx, membrane in enumerate(membranes):
        ax = axes[idx // n_cols][idx % n_cols]
        sub = df[df["membrane_name"] == membrane]
        pivot = sub.pivot_table(
            index="cathode_pressure_bar",
            columns="n_total_stacks",
            values=kpi_col,
            aggfunc="mean",
        ).sort_index().sort_index(axis=1)
        # interpolation='nearest' prevents matplotlib from anti-aliasing
        # cell edges when the image is rasterised at non-integer DPI ratios.
        im = ax.imshow(
            pivot.values, cmap=cmap, vmin=vmin, vmax=vmax,
            aspect="auto", origin="lower", interpolation="nearest",
        )
        # calicat.mplstyle enables axes.grid on the x-axis globally; for a
        # heatmap those vertical grid lines render *on top* of the cells and
        # look like ugly white separators. Disable per-axes.
        ax.grid(False)
        ax.set_xticks(range(len(pivot.columns)))
        ax.set_xticklabels(pivot.columns)
        ax.set_yticks(range(len(pivot.index)))
        ax.set_yticklabels(pivot.index)
        # White text with dark outline reads on ANY cmap value — robust to
        # whether the cell is light cream or deep orange/gray.
        for i in range(pivot.shape[0]):
            for j in range(pivot.shape[1]):
                v = pivot.values[i, j]
                if not np.isnan(v):
                    txt = ax.text(j, i, f"{v:.2f}", ha="center", va="center",
                                  color="white", fontsize=8, fontweight="bold")
                    txt.set_path_effects([
                        path_effects.Stroke(linewidth=1.8, foreground=_C3),
                        path_effects.Normal(),
                    ])
        ax.set_title(membrane, fontweight="bold")
        ax.set_xlabel("Total stacks")
        ax.set_ylabel("Pressure (bar)")

    # Hide unused subplots
    for idx in range(len(membranes), n_rows * n_cols):
        axes[idx // n_cols][idx % n_cols].axis("off")

    cbar = fig.colorbar(im, ax=axes.ravel().tolist(), shrink=0.85, pad=0.02)
    cbar.set_label(
        "LCOH ($USD/kg)" if objective != "max_nav" else "NAV ($MUSD)",
        fontweight="bold",
    )
    fig.suptitle("Optimization heatmap by membrane", fontweight="bold")
    return _save(fig, output_dir / "optimization_faceted.png")


# ═════════════════════════════════════════════════════════════════════════════
# Optimization Chart 3 — Top-N horizontal stacked bar
# Shows the best N cases ranked by LCOH with per-contribution segments.
# ═════════════════════════════════════════════════════════════════════════════

def optimization_top_n_chart(
    mesh_df: pd.DataFrame, output_dir: Path, n: int = 5
) -> Path:
    """Horizontal stacked bar chart of top-N cases by LCOH contributions.

    Each bar = one case; segments = four LCOH cost contributions (electricity,
    capex, replacement, O&M). Winner (first row) highlighted with bold edge.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(n)
    """
    if mesh_df.empty:
        return _no_data(output_dir, "optimization_top_n.png")

    top = mesh_df.head(n)
    labels = [
        f"{r['membrane_name']}, {r['cathode_pressure_bar']:.0f} bar, "
        f"{r['n_total_stacks']:.0f} stacks"
        for _, r in top.iterrows()
    ]
    contributions: dict[str, tuple[np.ndarray, str]] = {
        "Electricity": (top["electricity_LCOH_contribution"].fillna(0.0).values, _C1),
        "CAPEX": (top["capex_LCOH_contribution"].fillna(0.0).values, _C2),
        "Replacement": (top["replacement_LCOH_contribution"].fillna(0.0).values, _C3),
        "O&M": (top["om_LCOH_contribution"].fillna(0.0).values, _C4),
    }

    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    y = np.arange(len(labels))
    left = np.zeros(len(labels))
    for name, (values, color) in contributions.items():
        # edgecolor='none' avoids faint white-line artefacts between segments
        # at typical PDF DPIs. Visual separation comes from contrasting fills.
        ax.barh(y, values, left=left, color=color, edgecolor="none",
                label=name)
        left = left + values

    # Mark the winner via a star prefix on the y-label rather than an edge
    # overlay (overlays interact with the segment fills in unpredictable ways
    # at different DPIs and looked wrong on the first row).
    display_labels = list(labels)
    if display_labels:
        display_labels[0] = "★  " + display_labels[0]

    ax.set_yticks(y)
    ax.set_yticklabels(display_labels, fontsize=9)
    ax.invert_yaxis()
    ax.set_xlabel("LCOH ($USD/kg)", fontweight="bold")
    ax.set_title(f"Top {len(labels)} cases — LCOH contributions", fontweight="bold")
    _legend_below(ax)
    plt.tight_layout()
    return _save(fig, output_dir / "optimization_top_n.png")
