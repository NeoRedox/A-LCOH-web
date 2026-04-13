"""Compare original doNotModify notebook pipeline vs web-platform pipeline.

Runs both with identical inputs (notebook defaults: Iridium, Gore 80, 80°C,
PV-025CF-3.5MW-3c.csv, 10 stacks × 80 cells × 1000 cm², 25 yr, 8% discount).

Saves side-by-side PNGs in comparison_output/{original,webapp}/.

Cyclomatic complexity: main = 3
Algorithmic complexity: O(N) where N is the number of engine data points
"""
from __future__ import annotations

import os
import sys
import shutil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DONOTMOD = BASE_DIR / "base_refcode_doNotModify"
CSV_PATH = DONOTMOD / "sessions" / "Designer" / "Santa_Barbara_PV_3500kW_June.csv"
OUT_DIR = BASE_DIR / "comparison_output"
ORIG_DIR = OUT_DIR / "original"
WEBAPP_DIR = OUT_DIR / "webapp"

# ---------------------------------------------------------------------------
# Shared inputs (notebook defaults from cells 4, 6, 12, 15)
# ---------------------------------------------------------------------------
INPUTS = {
    "stage_1": {
        "used_power_profile": "Customized",
    },
    "stage_2": {
        "operating_temperature_C": 80,
        "membrane_name": "Gore 80",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": 2,
        "cathode_pressure_bar": 30,
        "add_recombination_catalyst": "Yes",
    },
    "stage_3": {
        "electrode_area_cm2": 1000,
        "n_cells_per_stack": 80,
        "n_stacks_per_train": 10,
        "n_trains": 1,
        "plant_pressure_target_bar": 100,
    },
    "stage_5": {
        "electrolyzer_lifetime_years": 25,
        "stack_replacement_downtime_h": 48,
        "selling_price_hydrogen_USD_per_kg": 15,
        "discount_rate": 0.08,
        "efficiency_degradation_percentage_of_EOL": 0.1,
    },
}


# ===================================================================
# PART 1: Run original doNotModify pipeline & plot with notebook code
# ===================================================================
def run_original_pipeline() -> dict:
    """Run the original pipeline stages 1-5 and return raw results.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is engine data points
    """
    # Add doNotModify to path so its modules can be imported
    sys.path.insert(0, str(DONOTMOD))

    from modules.stage_1_power_profile import stage_1_power_profile
    from modules.stage_2_cell_design import stage_2_cell_design
    from modules.stage_3_plant_design import stage_3_plant_design
    from modules.stage_4_capex import stage_4_capex
    from modules.stage_5_LCOH_scenario import stage_5_LCOH_scenario

    print("[ORIGINAL] Stage 1: Power Profile...")
    s1_inputs = {
        "used_power_profile": "Customized",
        "power_profile_path": str(CSV_PATH),
    }
    s1 = stage_1_power_profile(s1_inputs)

    print("[ORIGINAL] Stage 2: Cell Design...")
    s2 = stage_2_cell_design(
        str(DONOTMOD),
        INPUTS["stage_2"]["operating_temperature_C"],
        INPUTS["stage_2"]["membrane_name"],
        INPUTS["stage_2"]["catalyst_name"],
        INPUTS["stage_2"]["initial_loading_mg_per_cm2"],
        INPUTS["stage_2"]["cathode_pressure_bar"],
        INPUTS["stage_2"]["add_recombination_catalyst"],
    )

    print("[ORIGINAL] Stage 3: Plant Design...")
    s3 = stage_3_plant_design(
        INPUTS["stage_3"],
        s1,
        s2["objects"]["electrolysis_cell_obj"],
    )

    print("[ORIGINAL] Stage 4: CAPEX...")
    s4 = stage_4_capex(
        str(DONOTMOD),
        s3["plant_operation_obj"],
        s1["max_power_kw"],
    )

    print("[ORIGINAL] Stage 5: LCOH Scenario...")
    s5 = stage_5_LCOH_scenario(
        s3["plant_operation_obj"],
        s3["BOL_yearly_hydrogen_production"],
        s4,
        s1["operation_data"],
        s1["representative_length_h"],
        INPUTS["stage_5"]["electrolyzer_lifetime_years"],
        INPUTS["stage_5"]["stack_replacement_downtime_h"],
        INPUTS["stage_5"]["selling_price_hydrogen_USD_per_kg"],
        INPUTS["stage_5"]["discount_rate"],
        INPUTS["stage_5"]["efficiency_degradation_percentage_of_EOL"],
    )

    return {"s1": s1, "s2": s2, "s3": s3, "s4": s4, "s5": s5}


def plot_original_charts(results: dict, out_dir: Path) -> None:
    """Reproduce the notebook's exact matplotlib charts from raw results.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(N) where N is engine data points
    """
    s1, s2, s3, s4, s5 = (
        results["s1"], results["s2"], results["s3"], results["s4"], results["s5"],
    )

    # ---- Helper ----
    def format_num(x: float) -> str:
        """Format number for chart annotations.

        Cyclomatic complexity: 1
        Algorithmic complexity: O(1)
        """
        return f"{x:,.2f}"

    # ---- Chart 1: Polarization Curve (Cell 14) ----
    # Original returns dict-of-lists; keys match original DataFrame column names
    pol = s2["output"]["polarization_curve"]
    j_list = pol["Current density"]
    OCV_list = pol["Open circuit voltage (V)"]
    HFR_list = pol["HFR free Voltage (V)"]
    Cell_V_list = pol["Cell Voltage (V)"]

    fig = plt.figure(figsize=(3.5, 3), linewidth=2)
    plt.plot(j_list, OCV_list, "forestgreen", label="Open Circuit Voltage")
    plt.plot(j_list, HFR_list, "#be0119", label="Ohmic loss Voltage")
    plt.plot(j_list, Cell_V_list, "steelblue", label="Cell Voltage")
    plt.ylim(1, 2.5)
    plt.title("Polarization curve of Electrolyzer", fontsize=12, weight="bold", y=1.02)
    plt.ylabel("Voltage (V)", fontsize=11, weight="bold")
    plt.xlabel("Current Density (A/cm²)", fontsize=11, weight="bold")
    plt.legend(fontsize=8)
    plt.tight_layout()
    plt.savefig(out_dir / "01_polarization.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("  [ORIGINAL] Chart 1: Polarization saved")

    # ---- Chart 2: Hydrogen Crossover (Cell 15) ----
    # Original returns dict-of-lists with original column names
    cross = s2["output"]["crossover_curve"]
    cd_list = cross["Current density (A/cm2)"]
    flux_list = cross["H2 crossover flux (mmol/m2s)"]
    pct_list = cross["Percentage of H2 in O2 without GRC"]
    recomb_list = cross["Percentage of H2 in O2 with GRC"]

    fig, ax1 = plt.subplots(figsize=(3.7, 3), linewidth=2)
    ax2_c = ax1.twinx()
    ax2_c.plot(cd_list, flux_list, "#be0119", label="H₂ crossover Flux (mmol/m²/s)")
    ax1.plot(cd_list, pct_list, "steelblue", label="% H₂ in O₂ without recomb")
    ax1.plot(cd_list, recomb_list, "forestgreen", label="% H₂ in O₂ with recomb")
    ax2_c.set_ylabel("Flux (mmol/m²/s)", fontsize=11, weight="bold")
    ax1.set_ylabel("Percentage of H₂ in O₂ (%)", fontsize=11, weight="bold")
    ax1.set_xlabel("Current Density (A/cm²)", fontsize=11, weight="bold")
    plt.title("Hydrogen Crossover", fontsize=14, weight="bold", y=1.01)
    fig.legend(loc="center", bbox_to_anchor=(0.53, 0.77), fontsize=7)
    ax1.set_ylim(-0.5)
    plt.tight_layout()
    plt.savefig(out_dir / "02_crossover.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("  [ORIGINAL] Chart 2: Crossover saved")

    # ---- Chart 3: Power Profile Stacked (Cell 27) ----
    model3_data = s3.get("Model_data", [])
    if model3_data:
        Model3_df = pd.DataFrame(model3_data)
        fig, ax1 = plt.subplots(figsize=(5.25, 3.2))
        ax2_p = ax1.twinx()
        ax1.set_title("Electrolyzer power profile (kW)", fontsize=14, weight="bold", y=1.09)

        # Power profile line from CSV
        csv_df = pd.read_csv(CSV_PATH)
        ax1.plot(csv_df["hours"], csv_df["Power input (kW)"], label="Power Generation Curve", color="coral")

        if "Electrolyzer Plant Power (kW)" in Model3_df.columns:
            hours = Model3_df["Operation time (h)"] if "Operation time (h)" in Model3_df.columns else Model3_df.get("Time of the day (h)", range(len(Model3_df)))
            ax1.bar(hours, Model3_df["Electrolyzer Plant Power (kW)"], color="steelblue", label="Plant Power (kW)", edgecolor="darkslategray")

        if "Accumulated Hydrogen production (kg/day)" in Model3_df.columns:
            hours = Model3_df["Operation time (h)"] if "Operation time (h)" in Model3_df.columns else Model3_df.get("Time of the day (h)", range(len(Model3_df)))
            ax2_p.plot(hours, Model3_df["Accumulated Hydrogen production (kg/day)"], color="#be0119", label="Daily H₂ production (kg)")
            ax2_p.set_ylabel("Accumulated H₂ (kg/day)", fontsize=11, weight="bold")

        ax1.set_ylabel("Electrolyzer Power (kW)", fontsize=11, weight="bold")
        ax1.set_xlabel("Hour of the day (h)", fontsize=11, weight="bold")
        fig.legend(loc="upper right", fontsize=7)
        plt.tight_layout()
        plt.savefig(out_dir / "03_power_profile_stacked.png", dpi=150, bbox_inches="tight")
        plt.close()
        print("  [ORIGINAL] Chart 3: Power profile stacked saved")

    # ---- Charts 4-8 from Stage 5 ----
    # Stage 5 Model_data is a list of dicts from plant_state_modeling_func
    # Column names use lowercase: "Cell voltage (V)", "HFR free cell voltage (V)"
    s5_model = s5.get("Model_data", [])
    s5_lcoh = s5.get("LCOH_calculation", {})

    if s5_model:
        Model5_df = pd.DataFrame(s5_model)
        # Debug: dump available columns
        print(f"  [ORIGINAL] Model5_df columns: {list(Model5_df.columns)[:10]}...")

        # Filter rows where plant was operating (current density > 0)
        operating_mask = Model5_df["Current density (A/cm2)"] > 0
        Model_at_hour_df = Model5_df[operating_mask].copy()

        # ---- Chart 4: Voltage Over Time (Cell 55) ----
        t = Model_at_hour_df["Operation time (h)"].apply(lambda x: float(x) * 1e-3)
        # Original uses: "Cell voltage (V)" and "HFR free cell voltage (V)"
        y_V = Model_at_hour_df["Cell voltage (V)"]
        y_V_hfr_free = Model_at_hour_df["HFR free cell voltage (V)"]

        plt.figure(figsize=(2.8, 3.2))
        plt.plot(t, y_V, "steelblue", label="Cell Voltage")
        plt.plot(t, y_V_hfr_free, "#be0119", linestyle="dashed", label="HFR free Voltage")
        plt.title("Voltage and HFR free cell voltage over time.", weight="bold", fontsize=12, y=1.008)
        plt.ylabel("Voltage (V)", weight="bold", fontsize=12)
        plt.xlabel("Operating hours (kh)", weight="bold", fontsize=12)
        plt.legend()
        plt.ylim(1.2, 2.5)
        plt.tight_layout()
        plt.savefig(out_dir / "04_voltage_over_time.png", dpi=150, bbox_inches="tight")
        plt.close()
        print("  [ORIGINAL] Chart 4: Voltage over time saved")

        # ---- Chart 5: H₂ Production Rate (Cell 56) ----
        # Original column: "Net hydrogen production per train (kg)"
        # Notebook converts mols to kg: mols/h * 2 / 1000
        # But the record_dict stores kg directly — we convert to mol/h for comparison
        h2_kg_col = "Net hydrogen production per train (kg)"
        n_trains = INPUTS["stage_3"]["n_trains"]
        h2_molar_mass = 0.002016  # kg/mol
        y_h2_mol = Model_at_hour_df[h2_kg_col].apply(
            lambda x: float(x) * n_trains / h2_molar_mass
        )

        plt.figure(figsize=(2.8, 3.2))
        plt.plot(t, y_h2_mol, "steelblue", label="H₂ production rate")
        plt.title("Hydrogen production rate over time", weight="bold", fontsize=11, y=1.008)
        plt.ylabel("Production rate (mol/h)", weight="bold", fontsize=12)
        plt.xlabel("Operating hours (kh)", weight="bold", fontsize=12)
        plt.legend()
        plt.ylim(0)
        plt.tight_layout()
        plt.savefig(out_dir / "05_h2_production_rate.png", dpi=150, bbox_inches="tight")
        plt.close()
        print("  [ORIGINAL] Chart 5: H2 production rate saved")

        # ---- Chart 6: Current Density Drop (Cell 57) ----
        y_cd = Model_at_hour_df["Current density (A/cm2)"]

        plt.figure(figsize=(3, 3.5))
        plt.plot(t, y_cd, "steelblue", label="Current density drop")
        plt.title("Current density drop over time (A/cm²)", weight="bold", fontsize=12, y=1.008)
        plt.ylabel("Current density (A/cm²)", weight="bold", fontsize=11)
        plt.xlabel("Operating hours (kh)", weight="bold", fontsize=11)
        plt.legend()
        plt.tight_layout()
        plt.savefig(out_dir / "06_current_density_drop.png", dpi=150, bbox_inches="tight")
        plt.close()
        print("  [ORIGINAL] Chart 6: Current density drop saved")

        # ---- Chart 7: Membrane & Catalyst Degradation (Cell 58) ----
        t_all = Model5_df["Operation time (h)"].apply(lambda x: float(x) * 1e-3).values.tolist()
        y_L = Model5_df["Loading (mg/cm2)"].values.tolist()
        y_MT = Model5_df["Membrane Thickness (cm)"].apply(lambda x: float(x) * 1e4)

        fig, ax = plt.subplots(figsize=(3.2, 3.2))
        plt.title("Membrane and Catalyst degradation", weight="bold", fontsize=13, y=1.008)
        ax2_d = ax.twinx()
        lns1 = ax.plot(t_all, y_L, color="steelblue", label="Loading")
        lns2 = ax2_d.plot(t_all, y_MT, color="#be0119", label="Membrane Thickness")
        lns = lns1 + lns2
        labs = [l.get_label() for l in lns]
        ax.legend(lns, labs, loc=1)
        ax.set_xlabel("Operating hours (kh)", weight="bold", fontsize=12)
        ax.set_ylabel("Loading (mg/cm²)", weight="bold", fontsize=12)
        ax2_d.set_ylabel("Membrane thickness (µm)", weight="bold", fontsize=12)
        plt.tight_layout()
        plt.savefig(out_dir / "07_membrane_catalyst_deg.png", dpi=150, bbox_inches="tight")
        plt.close()
        print("  [ORIGINAL] Chart 7: Membrane/Catalyst degradation saved")

    # ---- Chart 9: LCOH Yearly Stacked (Cell 66) ----
    # LCOH_data is a DataFrame from economics.py, not a list
    LCOH_df = s5_lcoh.get("LCOH_data")
    if LCOH_df is not None and isinstance(LCOH_df, pd.DataFrame):
        # Exclude the "Total" row added by economics.py
        lcoh_years = LCOH_df[LCOH_df.index != "Total"].copy()

        # Compute per-kg ratios for yearly stacked chart
        h2_col = "Levelyzed amount of H2 produced (kg)"
        if h2_col in lcoh_years.columns:
            capex_data = (lcoh_years["Levelyzed Capital expenses ($USD)"] / lcoh_years[h2_col]).values
            repl_data = (lcoh_years["Levelyzed replacement cost ($USD)"] / lcoh_years[h2_col]).values
            elec_data = (lcoh_years["Levelyzed electricity cost ($USD)"] / lcoh_years[h2_col]).values

            barWidth = 0.25
            fig, _ = plt.subplots(figsize=(5.25, 3.2))
            br1 = np.arange(len(capex_data))
            br2 = br1 + barWidth
            br3 = br2 + barWidth

            plt.bar(br1, capex_data, color="#be0119", width=barWidth, edgecolor="black", linewidth=0.5, label="CAPEX ($USD/kg)")
            plt.bar(br2, repl_data, color="forestgreen", width=barWidth, edgecolor="black", linewidth=0.5, label="Stack replacement ($USD/kg)")
            plt.bar(br3, elec_data, color="steelblue", width=barWidth, edgecolor="black", linewidth=0.5, label="Electricity ($USD/kg)")

            lcoh_val = s5_lcoh.get("LCOH ($USD/kg)", "N/A")
            plt.xlabel("Project Year", fontsize=11, fontweight="bold")
            plt.ylabel("Costs ($USD/kg of H₂)", fontsize=11, fontweight="bold")
            plt.title(f"LCOH = {lcoh_val} ($USD/kg)", fontweight="bold", fontsize=13, y=1.008)
            plt.xticks(br1)
            plt.tight_layout()
            plt.legend(fontsize=8)
            plt.savefig(out_dir / "09_lcoh_yearly_stacked.png", dpi=150, bbox_inches="tight")
            plt.close()
            print("  [ORIGINAL] Chart 9: LCOH yearly stacked saved")

        # ---- Chart 11: Accumulated Net Cash Flow (Cell 70) ----
        margin_col = "Accumulated levelized margin (M$USD)"
        if margin_col in lcoh_years.columns:
            margin_list = lcoh_years[margin_col].values.tolist()
            br1 = np.arange(len(margin_list))

            plt.figure(figsize=(5.25, 3.2))
            plt.bar(br1, margin_list, color="steelblue", width=0.5, edgecolor="black", linewidth=0.5, label="Levelized Margin")
            plt.xlabel("Project Year", fontsize=11, fontweight="bold")
            plt.ylabel("Net Actual Value ($MUSD)", fontsize=11, fontweight="bold")
            plt.title("Accumulated Net Actual Value", fontweight="bold", fontsize=11, y=1.008)
            plt.grid(linewidth=0.1, axis="y")
            plt.legend()
            plt.tight_layout()
            plt.savefig(out_dir / "11_net_cash_flow.png", dpi=150, bbox_inches="tight")
            plt.close()
            print("  [ORIGINAL] Chart 11: Net cash flow saved")

    # ---- Chart 10: LCOH Contributions (Cell 68) ----
    contributions = s5_lcoh.get("contributions_dict", {})
    if contributions:
        # Map internal keys to readable labels
        label_map = {
            "electricity_LCOH_contribution": "Electricity",
            "CAPEX_LCOH_contribution": "CAPEX",
            "OandM_LCOH_contribution": "O&M",
            "stackreposition_LCOH_contribution": "Stack Replacement",
        }
        cats = [label_map.get(k, k) for k in contributions.keys()]
        vals = list(contributions.values())
        colors = ["steelblue", "#be0119", "#ff5b00", "forestgreen"]

        plt.figure(figsize=(4, 3.2))
        bars = plt.bar(cats, vals, width=0.55, edgecolor="black", linewidth=1)
        for i, b in enumerate(bars):
            b.set_color(colors[i % len(colors)])
        lcoh_val = s5_lcoh.get("LCOH ($USD/kg)", "N/A")
        plt.title(f"LCOH Contributions, {lcoh_val} ($/kg) total", fontsize=11.5, fontweight="bold", y=1.02)
        plt.ylabel("Cost contribution ($USD/kg H₂)", fontsize=10, fontweight="bold")
        plt.tight_layout()
        plt.savefig(out_dir / "10_lcoh_breakdown.png", dpi=150, bbox_inches="tight")
        plt.close()
        print("  [ORIGINAL] Chart 10: LCOH breakdown saved")


# ===================================================================
# PART 2: Run webapp pipeline & generate charts via chart_service
# ===================================================================
def run_webapp_pipeline() -> None:
    """Run the webapp engine + chart_service with identical inputs.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(N) where N is engine data points
    """
    # Ensure app modules are importable
    sys.path.insert(0, str(BASE_DIR))

    from app.engine.executor import StepExecutor
    from app.services.chart_service import (
        generate_capex_breakdown_chart,
        generate_crossover_chart,
        generate_current_density_chart,
        generate_h2_production_over_time_chart,
        generate_h2_production_yearly_chart,
        generate_lcoh_breakdown_chart,
        generate_lcoh_yearly_stacked_chart,
        generate_membrane_catalyst_chart,
        generate_membrane_crossover_chart,
        generate_net_cash_flow_chart,
        generate_polarization_chart,
        generate_power_profile_chart,
        generate_power_profile_stacked_chart,
        generate_voltage_over_time_chart,
    )

    csv_bytes = CSV_PATH.read_bytes()

    inputs_by_step = {
        1: {
            "used_power_profile": "Customized",
        },
        2: INPUTS["stage_2"].copy(),
        3: INPUTS["stage_3"].copy(),
        4: {},
        5: INPUTS["stage_5"].copy(),
    }

    executor = StepExecutor(engine_base_path=str(DONOTMOD))

    # Run each step and collect output_summaries
    summaries: dict[int, dict] = {}
    for step_n in range(1, 6):
        print(f"[WEBAPP] Running step {step_n}...")
        result = executor.run_step(
            step_n,
            {k: v for k, v in inputs_by_step.items() if k <= step_n},
            csv_bytes=csv_bytes,
        )
        summaries[step_n] = result.output_summary

    out = WEBAPP_DIR

    # ---- Generate each chart using chart_service ----
    chart_generators = [
        ("01_polarization.png", generate_polarization_chart, summaries.get(2, {})),
        ("02_crossover.png", generate_crossover_chart, summaries.get(2, {})),
        ("03_power_profile.png", generate_power_profile_chart, summaries.get(1, {})),
        ("03b_power_profile_stacked.png", generate_power_profile_stacked_chart, summaries.get(3, {})),
        ("04_voltage_over_time.png", generate_voltage_over_time_chart, summaries.get(5, {})),
        ("05_h2_production_rate.png", generate_h2_production_over_time_chart, summaries.get(5, {})),
        ("06_current_density_drop.png", generate_current_density_chart, summaries.get(5, {})),
        ("07_membrane_catalyst_deg.png", generate_membrane_catalyst_chart, summaries.get(5, {})),
        ("08_membrane_crossover.png", generate_membrane_crossover_chart, summaries.get(5, {})),
        ("09_lcoh_yearly_stacked.png", generate_lcoh_yearly_stacked_chart, summaries.get(5, {})),
        ("10_lcoh_breakdown.png", generate_lcoh_breakdown_chart, summaries.get(5, {})),
        ("11_net_cash_flow.png", generate_net_cash_flow_chart, summaries.get(5, {})),
        ("12_h2_production_yearly.png", generate_h2_production_yearly_chart, summaries.get(5, {})),
    ]

    # CAPEX breakdown needs step 4 summary
    chart_generators.append(
        ("capex_breakdown.png", generate_capex_breakdown_chart, summaries.get(4, {})),
    )

    for filename, gen_func, summary in chart_generators:
        try:
            p = gen_func(summary, out)
            # Rename to match our naming convention
            if p.name != filename:
                target = out / filename
                shutil.move(str(p), str(target))
            print(f"  [WEBAPP] {filename} saved")
        except Exception as exc:
            print(f"  [WEBAPP] {filename} FAILED: {exc}")


# ===================================================================
# MAIN
# ===================================================================
def main() -> None:
    """Entry point: run both pipelines and generate comparison charts.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is engine data points
    """
    # Clean output dirs
    for d in [ORIG_DIR, WEBAPP_DIR]:
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    print("=" * 60)
    print("RUNNING ORIGINAL doNotModify PIPELINE")
    print("=" * 60)
    results = run_original_pipeline()
    plot_original_charts(results, ORIG_DIR)

    print()
    print("=" * 60)
    print("RUNNING WEBAPP PIPELINE")
    print("=" * 60)
    run_webapp_pipeline()

    # Print summary
    print()
    print("=" * 60)
    print("COMPARISON COMPLETE")
    print(f"  Original charts: {ORIG_DIR}")
    print(f"  Webapp charts:   {WEBAPP_DIR}")
    print("=" * 60)

    # List outputs
    for label, d in [("ORIGINAL", ORIG_DIR), ("WEBAPP", WEBAPP_DIR)]:
        pngs = sorted(d.glob("*.png"))
        print(f"\n{label} ({len(pngs)} charts):")
        for p in pngs:
            print(f"  {p.name}")


if __name__ == "__main__":
    main()
