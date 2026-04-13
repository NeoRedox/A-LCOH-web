"""Generate full PDF from real pipeline data + charts.

Runs the 5-step engine with proper inputs_by_step structure,
extracts summaries, renders the LaTeX template with real charts,
and compiles to PDF.

Cyclomatic complexity: script = 3
Algorithmic complexity: O(N) where N is engine computation size
"""
import sys
import tempfile
import shutil
import subprocess
from pathlib import Path

sys.path.insert(0, "/app")
sys.path.insert(0, "/app/base_refcode_doNotModify")

import jinja2
from app.services.pdf_service import _humanize_key, _format_number
from app.engine.executor import StepExecutor

TEMPLATE_DIR = Path("/app/app/templates/pdf")
CHART_DIR = Path("/app/comparison_output/webapp")
CSV_PATH = Path("/app/base_refcode_doNotModify/sessions/Designer/Santa_Barbara_PV_3500kW_June.csv")

# --- Inputs structured per step (as executor expects) ---
inputs_by_step: dict[int, dict] = {
    1: {
        "used_power_profile": "Customized",
        "electricity_price_usd_kwh": 0.0,
        "plant_design_capacity_kw": 3500,
    },
    2: {
        "operating_temperature_C": 80,
        "membrane_name": "Gore 80",
        "catalyst_name": "Iridium",
        "initial_loading_mg_per_cm2": 2.0,
        "cathode_pressure_bar": 30,
        "add_recombination_catalyst": True,
    },
    3: {
        "electrode_area_cm2": 1000,
        "n_cells_per_stack": 80,
        "n_stacks_per_train": 10,
        "n_trains": 1,
        "plant_pressure_target_bar": 100,
    },
    5: {
        "electrolyzer_lifetime_years": 25,
        "selling_price_hydrogen_USD_per_kg": 15,
        "discount_rate": 0.08,
        "efficiency_degradation_percentage_of_EOL": 10,
        "stack_replacement_downtime_h": 48,
    },
}

# Load CSV for Customized profile
csv_bytes = CSV_PATH.read_bytes()

executor = StepExecutor("/app/base_refcode_doNotModify")
summaries: dict[int, dict] = {}

for step_num in range(1, 6):
    # Build cumulative inputs dict (all steps up to current)
    step_inputs = {s: v for s, v in inputs_by_step.items() if s <= step_num}
    result = executor.run_step(
        step_num,
        step_inputs,
        csv_bytes=csv_bytes,
    )
    summaries[step_num] = result.output_summary
    print(f"Step {step_num}: OK ({len(result.output_summary)} keys)")

# Show extracted KPIs
s1 = summaries[1]
print(f"\ntable_operation_data rows: {len(s1.get('table_operation_data', []))}")
s3 = summaries[3]
print(f"daily_h2_production_kg: {s3.get('daily_h2_production_kg')}")
print(f"avg_energy_per_kg_h2_kwh: {s3.get('avg_energy_per_kg_h2_kwh')}")
s5 = summaries[5]
print(f"eol_lifetime_years: {s5.get('eol_lifetime_years')}")
print(f"first_year_h2_production_kg: {s5.get('first_year_h2_production_kg')}")
print(f"net_actual_value_musd: {s5.get('net_actual_value_musd')}")

# Render PDF
env = jinja2.Environment(
    block_start_string=r"\BLOCK{",
    block_end_string="}",
    variable_start_string=r"\VAR{",
    variable_end_string="}",
    comment_start_string=r"\#{",
    comment_end_string="}",
    line_statement_prefix="%%",
    line_comment_prefix="%#",
    trim_blocks=True,
    autoescape=False,
    loader=jinja2.FileSystemLoader(str(TEMPLATE_DIR)),
)

chart_map = {
    "polarization": "01_polarization.png",
    "crossover": "02_crossover.png",
    "power_profile": "03_power_profile.png",
    "power_profile_stacked": "03b_power_profile_stacked.png",
    "voltage_over_time": "04_voltage_over_time.png",
    "h2_production_time": "05_h2_production_rate.png",
    "current_density_drop": "06_current_density_drop.png",
    "membrane_catalyst_deg": "07_membrane_catalyst_deg.png",
    "membrane_crossover": "08_membrane_crossover.png",
    "lcoh_yearly_stacked": "09_lcoh_yearly_stacked.png",
    "lcoh_breakdown": "10_lcoh_breakdown.png",
    "net_cash_flow": "11_net_cash_flow.png",
    "h2_production_yearly": "12_h2_production_yearly.png",
    "capex_breakdown": "capex_breakdown.png",
}

total_area = float(
    inputs_by_step[3]["electrode_area_cm2"]
    * inputs_by_step[3]["n_cells_per_stack"]
    * inputs_by_step[3]["n_stacks_per_train"]
)

template_vars = {
    "scenario_name": "Santa Barbara PV 3500kW",
    "session_name": "Comparison",
    "method_version": "1.0.0",
    "report_date": "2026-03-16",
    "final_lcoh": str(round(summaries[5].get("lcoh_usd_per_kg", 0), 2)),
    "final_capex": "N/A",
    "final_h2_production": "N/A",
    "final_efficiency": "N/A",
    "charts": {},
    "humanize": _humanize_key,
    "format_number": _format_number,
    "discount_rate": inputs_by_step[5]["discount_rate"],
    "hydrogen_price_usd_per_kg": inputs_by_step[5]["selling_price_hydrogen_USD_per_kg"],
    "total_electrode_area_cm2": total_area,
    "step1_summary": summaries.get(1),
    "step2_summary": summaries.get(2),
    "step3_summary": summaries.get(3),
    "step4_summary": summaries.get(4),
    "step5_summary": summaries.get(5),
    "step6_summary": None,
}

template = env.get_template("report.tex")

with tempfile.TemporaryDirectory() as tmpdir:
    tmppath = Path(tmpdir)
    logo = TEMPLATE_DIR / "calicat_logo.png"
    if logo.exists():
        shutil.copy2(logo, tmppath / "calicat_logo.png")

    chart_paths = {}
    for key, fname in chart_map.items():
        src = CHART_DIR / fname
        if src.exists():
            shutil.copy2(src, tmppath / fname)
            chart_paths[key] = fname

    template_vars["charts"] = chart_paths
    rendered = template.render(**template_vars)

    tex_path = tmppath / "report.tex"
    tex_path.write_text(rendered, encoding="utf-8")

    for _ in range(2):
        proc = subprocess.run(
            [
                "pdflatex", "-interaction=nonstopmode",
                "-output-directory", tmpdir, str(tex_path),
            ],
            capture_output=True, text=True, timeout=120,
        )

    pdf_path = tmppath / "report.pdf"
    if pdf_path.exists():
        out = Path("/app/comparison_output/webapp_full_report.pdf")
        shutil.copy2(pdf_path, out)
        print(f"\nSUCCESS: {out} ({pdf_path.stat().st_size} bytes)")
    else:
        print("\nFAILED: PDF not generated")
        for line in proc.stdout.split("\n"):
            if line.startswith("!") or "Error" in line:
                print(f"  {line}")
