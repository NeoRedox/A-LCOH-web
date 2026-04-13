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

# ── Load centralized style ──────────────────────────────────────────────────
_STYLE_PATH = Path(__file__).resolve().parent.parent / "calicat.mplstyle"
if _STYLE_PATH.exists():
    plt.style.use(str(_STYLE_PATH))

# ── Notebook colour palette ─────────────────────────────────────────────────
_C_BLUE = "steelblue"
_C_RED = "#be0119"
_C_GREEN = "forestgreen"
_C_CORAL = "coral"
_C_GRAY = "darkgray"
_C_EDGE = "darkslategray"
_C_ORANGE = "#ff5b00"
_C_SILVER = "silver"


# ── Shared helpers ──────────────────────────────────────────────────────────

def _save(fig: plt.Figure, path: Path) -> Path:
    """Save figure and close. Uses savefig.bbox from mplstyle.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def _no_data(output_dir: Path, filename: str) -> Path:
    """Placeholder figure when no data is available.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    fig, ax = plt.subplots(figsize=(6, 3))
    ax.text(0.5, 0.5, "No data", ha="center", va="center", fontsize=14)
    ax.axis("off")
    return _save(fig, output_dir / filename)


def _twin_red(ax2: plt.Axes) -> None:
    """Apply the notebook's red accent styling to a twin y-axis.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    ax2.spines["right"].set_color(_C_RED)
    ax2.spines["right"].set_linewidth(1.5)
    ax2.tick_params(
        direction="in", which="both", top=False,
        color=_C_RED, width=1,
    )
    ax2.minorticks_on()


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

    fig = plt.figure(figsize=(3.5, 3), linewidth=2)
    plt.plot(cd, ocv, _C_GREEN, label="Open Circuit Voltage")
    # HFR-free voltage ≈ OCV + anode overpotential (replaces HFR_addedV)
    plt.plot(cd, hfr_free, _C_RED, label="HFR free Voltage")
    plt.plot(cd, cell_v, _C_BLUE, label="Cell Voltage")

    plt.ylim(1, 2.5)
    plt.title(
        "Polarization curve of Electrolyzer and contributions.",
        fontsize=12, weight="bold", y=1.02,
    )
    plt.ylabel("Voltage (V)")
    plt.xlabel("Current Density (A/cm\u00B2)")
    plt.legend(fontsize=8)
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

    fig, ax1 = plt.subplots(figsize=(3.7, 3), linewidth=2)
    ax2 = ax1.twinx()

    ax2.plot(cd, flux, _C_RED,
             label="Hydrogen crossover Flux (mmol/m\u00B2/s)")
    ax1.plot(cd, h2_pct, _C_BLUE,
             label="H\u2082 in O\u2082 without recombination (%)")
    ax1.plot(cd, h2_grc, _C_GREEN,
             label="H\u2082 in O\u2082 with recombination (%)")

    ax2.set_ylabel("Flux (mmol/m\u00B2/s)")
    ax1.set_ylabel("Percentage of H\u2082 in O\u2082 (%)")
    ax1.set_xlabel("Current Density (A/cm\u00B2)")
    plt.title("Hydrogen Crossover", fontsize=14, weight="bold", y=1.01)
    fig.legend(loc="center", bbox_to_anchor=(0.53, 0.77), fontsize=7)
    ax1.set_ylim(-0.5)
    _twin_red(ax2)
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

    fig, ax = plt.subplots()
    if is_yearly:
        days = [h / 24 for h in hours]
        ax.fill_between(days, power, color=_C_BLUE, alpha=0.6)
        ax.plot(days, power, color=_C_BLUE, linewidth=0.5)
        ax.axhline(y=avg_kw, color=_C_RED, linestyle="--", linewidth=1.5,
                    label=f"Avg: {avg_kw:.0f} kW")
        ax.set_xlabel("Operating time (days)")
    else:
        ax.bar(hours, power, color=_C_BLUE, edgecolor=_C_EDGE, width=0.8)
        ax.plot(hours, power, color=_C_CORAL, linewidth=1.5,
                label="Power Generation Curve")
        ax.set_xlabel("Hour of the day (h)")

    ax.set_ylabel("Electrolyzer Power (kW)")
    ax.set_title("Electrolyzer Power Profile (kW)")
    ax.legend(loc="upper right", fontsize=8)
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
    Red line = accumulated H₂ on right axis.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N × S) where N=hours, S=n_stacks
    """
    hours = s.get("chart_pp_hours", [])
    if not hours:
        return _no_data(output_dir, "power_profile_stacked.png")

    stack_e = np.array(s.get("chart_pp_stack_energy", []), dtype=float)
    h2_cum = s.get("chart_pp_h2_cumulative", [])
    plant_energy = np.array(s.get("chart_pp_plant_energy", []), dtype=float)
    power_input = s.get("chart_pp_power_input", [])
    n_stacks: int = int(s.get("chart_pp_n_stacks", 1))
    n_trains: int = int(s.get("chart_pp_n_trains", 1))
    daily_energy = s.get("daily_energy_consumption_kwh", 0)
    daily_cost = s.get("daily_electricity_cost_usd", 0)

    # Single-stack power (per-train data / n_stacks)
    single_stack = stack_e / max(n_stacks, 1)

    x = hours
    fig, ax1 = plt.subplots(figsize=(5.25, 3.2))
    ax2 = ax1.twinx()

    ax1.set_title(
        "Electrolyzer power profile (kW)",
        loc="center", fontsize=14, weight="bold", y=1.09,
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

    # Coral line: power generation / input curve
    if power_input and len(power_input) == len(hours):
        ax1.plot(x, power_input, label="Power Generation Curve",
                 color=_C_CORAL)

    # Gray bar: total plant power (BOP/PSU overhead)
    plant_total = (
        plant_energy * n_trains
        if len(plant_energy) == len(hours)
        else stack_e * n_trains
    )
    ax1.bar(x, plant_total, color=_C_GRAY, label="BOP Power",
            edgecolor=_C_EDGE)

    # Overlapping blue bars: from n_stacks down to 1
    for i in range(n_stacks, 0, -1):
        stacking_power = single_stack * i * n_trains
        ax1.bar(x, stacking_power, color=_C_BLUE,
                label=f"Stack {i} Power (kW)", edgecolor=_C_EDGE)

    ax1.set_ylabel("Electrolyzer Power (kW)")

    # Red line: accumulated H₂ (right axis)
    ax2.plot(x, h2_cum, color=_C_RED,
             label="Daily hydrogen production (kg)")
    ax2.set_ylabel("Accumulated hydrogen production (kg of H\u2082/day)")
    _twin_red(ax2)

    # X-axis: hours 0..24 with ticks every 2
    max_h = max(hours) if hours else 0
    if max_h > 48:
        ax1.set_xlabel("Operating time (days)")
    else:
        ax1.set_xlabel("Hour of the day (h)")
        xticks = np.arange(0, max_h + 2, 2)
        ax1.set_xticks(xticks)
        ax1.set_xticks(np.arange(1, max_h + 1, 2), minor=True)

    if n_stacks < 10:
        fig.legend(
            loc="upper left", fontsize=6,
            bbox_to_anchor=(0.13, 0.88), frameon=True,
        )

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
    hours = s.get("chart_deg_hours", [])
    if not hours:
        return _no_data(output_dir, "voltage_over_time.png")

    t = [h / 1000 for h in hours]
    cell_v = s.get("chart_deg_cell_voltage", [])
    hfr_free = s.get("chart_deg_hfr_free_voltage", [])

    fig = plt.figure(figsize=(2.8, 3.2))
    plt.plot(t, cell_v, _C_BLUE, label="Cell Voltage")
    plt.plot(t, hfr_free, _C_RED, linestyle="dashed", label="HFR free Voltage")
    plt.title(
        "Voltage and HFR free cell voltage over time.",
        weight="bold", fontsize=12, y=1.008,
    )
    plt.ylabel("Voltage (V)", fontsize=12)
    plt.xlabel("Operating hours (kh)", fontsize=12)
    plt.legend()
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
    hours = s.get("chart_deg_hours", [])
    if not hours:
        return _no_data(output_dir, "h2_production_time.png")

    t = [h / 1000 for h in hours]
    # Notebook converts mol → kg: mol * 2 / 1000.  Our data is already in mol.
    h2_mol = s.get("chart_deg_h2_production_mol", [])
    if h2_mol:
        h2_kg_h = [m * 2 / 1000 for m in h2_mol]
    else:
        h2_kg_h = s.get("chart_deg_h2_production", [])

    fig = plt.figure(figsize=(2.8, 3.2))
    plt.plot(t, h2_kg_h, _C_BLUE, label="H\u2082 production drop")
    plt.title(
        "Hydrogen production rate over time",
        weight="bold", fontsize=11, y=1.008,
    )
    plt.ylabel("Production rate (kg/h)", fontsize=12)
    plt.xlabel("Operating hours (kh)", fontsize=12)
    plt.legend()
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
    hours = s.get("chart_deg_hours", [])
    if not hours:
        return _no_data(output_dir, "current_density_drop.png")

    t = [h / 1000 for h in hours]
    cd = s.get("chart_deg_current_density", [])

    fig = plt.figure(figsize=(3, 3.5))
    plt.plot(t, cd, _C_BLUE, label="Current density drop")
    plt.title(
        "Current density drop over time (A/cm\u00B2)",
        weight="bold", fontsize=12, y=1.008,
    )
    plt.ylabel("Current density (A/cm\u00B2)")
    plt.xlabel("Operating hours (kh)")
    plt.legend()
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

    fig, ax = plt.subplots(figsize=(3.2, 3.2))
    plt.title("Membrane and Catalyst degradation",
              weight="bold", fontsize=13, y=1.008)
    ax2 = ax.twinx()

    lns1 = ax.plot(t, loading, color=_C_BLUE, label="Loading")
    lns2 = ax2.plot(t, mem_thick, color=_C_RED, label="Membrane Thickness")

    lns = lns1 + lns2
    labs = [ln.get_label() for ln in lns]
    ax.legend(lns, labs, loc=1)

    ax.set_xlabel("Operating hours (kh)", fontsize=12)
    ax.set_ylabel("Loading (mg/cm\u00B2)", fontsize=12)
    ax2.set_ylabel("Membrane thickness (\u03BCm)", fontsize=12)
    ax2.set_ylim([0, 300])
    _twin_red(ax2)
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

    fig, ax = plt.subplots(figsize=(3.2, 3.2))
    plt.title("Membrane degradation and H\u2082 crossover",
              weight="bold", fontsize=12, y=1.01)
    ax2 = ax.twinx()

    lns1 = ax.plot(t, h2_cross, color=_C_BLUE,
                   label="Crossover flux mmol/m\u00B2s")
    lns2 = ax2.plot(t, mem_thick, color=_C_RED,
                    label="Membrane Thickness")

    lns = lns1 + lns2
    labs = [ln.get_label() for ln in lns]
    ax.legend(lns, labs, loc="upper left", fontsize=8)

    ax.set_xlabel("Operating hours (kh)")
    ax.set_ylabel("H\u2082 crossover flux (mmol/m\u00B2/s)")
    ax2.set_ylabel("Membrane thickness (\u03BCm)")
    ax2.set_ylim([0, 200])
    _twin_red(ax2)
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

    fig = plt.subplots(figsize=(5.25, 3.2))
    plt.bar(br1, capex, color=_C_RED, width=bar_w,
            edgecolor="black", linewidth=0.5,
            label="CAPEX/H\u2082 production ($/kg)")
    plt.bar(br2, repl, color=_C_GREEN, width=bar_w,
            edgecolor="black", linewidth=0.5,
            label="Stack replacement cost/H\u2082 ($/kg)")
    plt.bar(br3, elec, color=_C_BLUE, width=bar_w,
            edgecolor="black", linewidth=0.5,
            label="Electricity cost/H\u2082 ($/kg)")

    plt.xlabel("Project Year")
    plt.ylabel("Costs ratios over production ($/kg of H\u2082)")
    plt.xticks(br1 + bar_w, [str(y) for y in years])
    plt.legend(fontsize=9)
    plt.title(
        f"Costs of the electrolyzer plant, LCOH of {lcoh_val:.2f} ($/kg)",
        fontweight="bold", fontsize=13, y=1.008,
    )
    fig_obj = plt.gcf()
    return _save(fig_obj, output_dir / "lcoh_yearly_stacked.png")


# ═════════════════════════════════════════════════════════════════════════════
# Chart 13 — LCOH contributions bar  (step 5)
# ═════════════════════════════════════════════════════════════════════════════

_LCOH_COLORS: dict[str, str] = {
    "electricity_LCOH_contribution": _C_BLUE,
    "CAPEX_LCOH_contribution": _C_RED,
    "OandM_LCOH_contribution": _C_ORANGE,
    "stackreposition_LCOH_contribution": _C_GREEN,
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
    colors = [_LCOH_COLORS.get(k, _C_BLUE) for k in contributions]

    plt.figure(figsize=(4, 3.2))
    bars = plt.bar(labels, values, width=0.55, edgecolor="black", linewidth=1)
    for bar_obj, clr in zip(bars, colors):
        bar_obj.set_color(clr)

    plt.title(
        f"LCOH Specific contributions, {lcoh_val:.2f} ($/kg) total",
        fontsize=11.5, fontweight="bold", y=1.02,
    )
    plt.xlabel("Expenses")
    plt.ylabel("Cost contribution per kg of H\u2082 ($/kg)")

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

    fig = plt.subplots(figsize=(5.25, 3.2))
    plt.bar(br1, margin, color=_C_BLUE, width=bar_w,
            edgecolor="black", linewidth=0.5,
            label="Levelized Margin ($USD)")

    plt.xlabel("Project Year")
    plt.ylabel("Net Actual Value (M$USD)")
    plt.xticks(br1, [str(y) for y in years])
    plt.grid(linewidth=0.1, axis="y")
    plt.legend()
    plt.title(
        f"Accumulated Net Actual Value of the project: {nav:.2f} (M$USD)",
        fontweight="bold", fontsize=11, y=1.008,
    )
    fig_obj = plt.gcf()
    return _save(fig_obj, output_dir / "net_cash_flow.png")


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

    fig, ax1 = plt.subplots(figsize=(5.7, 4))
    ax2 = ax1.twinx()

    ax1.stackplot(
        br1, h2_ton,
        colors=[_C_SILVER], edgecolor="#363737", linewidth=0.5,
        labels=["Hydrogen production rate (Ton/year)"],
    )
    ax2.bar(
        br1, opex_per_kg, width=0.7,
        color=_C_ORANGE, edgecolor="#363737", linewidth=0.5,
        label="Opex costs per kg of hydrogen ($/kg)",
    )

    ax1.set_xlabel(
        f"Project Year, Produced hydrogen over lifetime: {total_ton:.0f} (Ton)",
    )
    ax1.set_ylabel("Hydrogen production rate (Ton/year)")
    ax2.set_ylabel("Opex Costs per kg of hydrogen ($/kg)")
    plt.xticks(br1, [str(y) for y in years])
    plt.title("Hydrogen Production Variation",
              fontweight="bold", fontsize=14, y=1.008)

    h1, l1 = ax1.get_legend_handles_labels()
    h2_, l2 = ax2.get_legend_handles_labels()
    ax2.legend(h1 + h2_, l1 + l2, loc="upper left", fontsize=8)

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

    colors = [_C_BLUE, _C_ORANGE, _C_GREEN, _C_RED]

    fig, ax = plt.subplots(figsize=(6, 3))
    bars = ax.barh(categories, values, color=colors, height=0.5,
                   edgecolor="black", linewidth=0.5)
    ax.set_xlabel("Cost (USD)")
    ax.set_title("CAPEX Breakdown")
    ax.xaxis.set_major_formatter(
        mticker.FuncFormatter(lambda x, _: f"${x:,.0f}")
    )
    for bar_obj, val in zip(bars, values):
        ax.text(
            bar_obj.get_width() + max(values) * 0.01,
            bar_obj.get_y() + bar_obj.get_height() / 2,
            f"${val:,.0f}", va="center", fontsize=8,
        )
    return _save(fig, output_dir / "capex_breakdown.png")
