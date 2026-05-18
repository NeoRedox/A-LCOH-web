"""PDF generation service.

Renders a LaTeX template with Jinja2, generates matplotlib charts,
compiles with pdflatex, and returns the PDF bytes.

Cyclomatic complexity: generate_pdf = 5
Algorithmic complexity: O(L) where L is the length of the generated LaTeX content
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import jinja2
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.chart_service import (
    generate_capex_breakdown_chart,
    generate_crossover_chart,
    generate_current_density_chart,
    generate_h2_production_over_time_chart,
    generate_h2_production_yearly_chart,
    generate_lcoh_breakdown_chart,
    generate_lcoh_yearly_stacked_chart,
    generate_membrane_catalyst_chart,
    generate_net_cash_flow_chart,
    generate_polarization_chart,
    generate_power_profile_chart,
    generate_power_profile_stacked_chart,
    generate_voltage_drift_chart,
    generate_voltage_over_time_chart,
    optimization_3d_voxel_plot,
    optimization_faceted_heatmap,
    optimization_top_n_chart,
)
from app.services.artifact_service import load_artifact_by_type
from app.services.plant_diagram_service import generate_plant_diagram
from app.services.scenario_service import get_scenario

logger = logging.getLogger(__name__)

# Custom Jinja2 environment for LaTeX (avoids conflicts with LaTeX braces)
_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates" / "pdf"

_latex_env = jinja2.Environment(  # nosec B701
    # autoescape=False is CORRECT here: this Environment renders LaTeX (not HTML).
    # El escape de HTML (<, >, &) no aplica; LaTeX tiene caracteres especiales
    # distintos (& % $ # _ { } \ ^ ~) que se manejan en _latex_escape() abajo.
    # Test: tests/test_pdf_service.py::test_latex_escape_function valida el escape.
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
    loader=jinja2.FileSystemLoader(str(_TEMPLATE_DIR)),
)


def _latex_escape(text: str) -> str:
    """Escape special LaTeX characters.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(L) where L is the length of the input text
    """
    special_chars = {
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    for char, replacement in special_chars.items():
        text = text.replace(char, replacement)
    return text


def _humanize_key(key: str) -> str:
    """Convert snake_case keys to readable labels for LaTeX tables.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(L) where L is the length of the key
    """
    return key.replace("_", " ").replace("  ", " ").title()


def _format_number(value: Any) -> str:
    """Format a value for display in LaTeX, escaping special characters.

    Decimal rule (magnitude-based, applies to floats):
      |x| <  10  -> 3 decimals
      |x| < 100  -> 2 decimals
      |x| >= 100 -> 1 decimal (with thousands separator)
    Very small non-zero values (|x| < 1e-4) keep scientific notation.

    Cyclomatic complexity: 6
    Algorithmic complexity: O(L) where L is the length of the string representation
    """
    if isinstance(value, float):
        a = abs(value)
        if 0 < a < 0.0001:
            return f"{value:.6e}"
        if a < 10:
            return f"{value:.3f}"
        if a < 100:
            return f"{value:.2f}"
        return f"{value:,.1f}"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, (dict, list)):
        return "---"
    return _latex_escape(str(value))


def _render_template(template_vars: dict[str, Any]) -> str:
    """Render the report.tex Jinja2 template with the given variables.

    Pure function: no I/O, no side effects. Used by generate_pdf and by tests.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(L) where L is the length of the rendered output
    """
    template = _latex_env.get_template("report.tex")
    return template.render(**template_vars)


def _yearly_water_ton_from_bop_streams(
    bop_streams: dict[str, list[dict]] | None,
) -> float:
    """Average S-101 (DI water inlet) flow over the day * 8760 / 1000.

    Returns 0.0 when bop_streams is missing or the S-101 stream is absent.
    Cyclomatic complexity: 4
    Algorithmic complexity: O(H*S) where H is hours and S is streams per hour
    """
    if not bop_streams:
        return 0.0
    s101_flows: list[float] = []
    for streams in bop_streams.values():
        for s in streams:
            if s.get("Stream") == "S-101":
                s101_flows.append(float(s.get("Flow (kg/h)", s.get("Flow", 0.0))))
    if not s101_flows:
        return 0.0
    return (sum(s101_flows) / len(s101_flows)) * 8760.0 / 1000.0


async def _load_bop_streams(
    db: AsyncSession,
    scenario_id: uuid.UUID,
) -> dict[str, list[dict]] | None:
    """Load and parse bop_streams.json from the step 3 artifact.

    Returns None when the artifact is missing (older scenarios) so the
    caller can render a graceful "not available" notice instead.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(B) where B is the byte length of the artifact
    """
    result = await load_artifact_by_type(db, scenario_id, 3, "json")
    if result is None:
        return None
    _artifact, data = result
    return json.loads(data.decode("utf-8"))


def _compute_pfd_inputs(
    step1_summary: dict[str, Any],
    step3_summary: dict[str, Any],
    step3_input: dict[str, Any],
    bop_streams: dict[str, list[dict]] | None,
) -> dict[str, Any]:
    """Derive Plant Flow Diagram inputs from step summaries and BOP streams.

    Returns the keyword args expected by generate_plant_diagram.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(H*S) where H is hours and S is streams per hour
    """
    max_power_kw = float(step1_summary.get("max_power_kw", 0.0))
    avg_power_kw = float(step1_summary.get("avg_power_kw", 0.0))
    capacity_factor = round(avg_power_kw / max_power_kw, 3) if max_power_kw else 0.0

    daily_h2_kg = float(step3_summary.get("daily_h2_production_kg", 0.0))
    yearly_h2_ton = daily_h2_kg * 365.0 / 1000.0

    n_stacks = int(step3_input.get("n_stacks_per_train", 1))
    n_cells = int(step3_input.get("n_cells_per_stack", 1))
    n_trains = max(1, int(step3_input.get("n_trains", 1) or 1))

    # Water consumption: shared with the executive table at the top of the report.
    yearly_water_ton = _yearly_water_ton_from_bop_streams(bop_streams)

    # Locate the peak-flow hour for the streams_at_peak overlay on the PFD.
    streams_at_peak: list[dict] = []
    if bop_streams:
        peak_hour: str | None = None
        peak_flow = -1.0
        for hour, streams in bop_streams.items():
            for s in streams:
                if s.get("Stream") == "S-101":
                    flow = float(s.get("Flow (kg/h)", s.get("Flow", 0.0)))
                    if flow > peak_flow:
                        peak_flow = flow
                        peak_hour = hour
        if peak_hour is not None:
            streams_at_peak = bop_streams[peak_hour]

    return {
        "n_stacks": n_stacks,
        "n_cells_per_stack": n_cells,
        "n_trains": n_trains,
        "max_power_kw": max_power_kw,
        "capacity_factor": capacity_factor,
        "yearly_h2_ton": yearly_h2_ton,
        "yearly_water_ton": yearly_water_ton,
        "streams_at_peak": streams_at_peak,
    }


async def generate_pdf(
    db: AsyncSession,
    scenario_id: uuid.UUID,
) -> bytes:
    """Generate a PDF report for a scenario.

    1. Load scenario data from DB
    2. Generate matplotlib charts to temp dir
    3. Render LaTeX template with Jinja2
    4. Compile with pdflatex
    5. Return PDF bytes

    Raises ValueError if scenario not found.
    Raises RuntimeError if pdflatex compilation fails.

    Cyclomatic complexity: 9 (added optimization report branch: 4 new conditionals)
    Algorithmic complexity: O(L) where L is the length of the generated LaTeX content
    """
    scenario = await get_scenario(db, scenario_id)
    if scenario is None:
        raise ValueError(f"Scenario {scenario_id} not found")

    # Collect step summaries
    steps_by_number = {s.step_number: s for s in scenario.steps}

    # Resolve session name via relationship
    session_name = ""
    if scenario.session is not None:
        session_name = _latex_escape(scenario.session.name or "")

    # Compile PDF in temp directory (charts + LaTeX)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)

        # Copy logo to temp directory so pdflatex can find it
        logo_src = _TEMPLATE_DIR / "calicat_logo.png"
        if logo_src.exists():
            shutil.copy2(logo_src, tmppath / "calicat_logo.png")

        for asset_name in ("PEMPFD1.png", "Calicat-PFD.png"):
            asset_src = _TEMPLATE_DIR / asset_name
            if asset_src.exists():
                shutil.copy2(asset_src, tmppath / asset_name)

        # --- Generate charts ---
        chart_paths: dict[str, str] = {}

        step1_summary = steps_by_number.get(1)
        if step1_summary and step1_summary.output_summary:
            try:
                p = generate_power_profile_chart(step1_summary.output_summary, tmppath)
                chart_paths["power_profile"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate power profile chart: %s", exc)

        step2_summary = steps_by_number.get(2)
        if step2_summary and step2_summary.output_summary:
            try:
                p = generate_polarization_chart(step2_summary.output_summary, tmppath)
                chart_paths["polarization"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate polarization chart: %s", exc)
            try:
                p = generate_crossover_chart(step2_summary.output_summary, tmppath)
                chart_paths["crossover"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate crossover chart: %s", exc)

        step3_summary = steps_by_number.get(3)
        if step3_summary and step3_summary.output_summary:
            try:
                p = generate_power_profile_stacked_chart(
                    step3_summary.output_summary, tmppath
                )
                chart_paths["power_profile_stacked"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate stacked power profile: %s", exc)

        step4_summary = steps_by_number.get(4)
        if step4_summary and step4_summary.output_summary:
            try:
                p = generate_capex_breakdown_chart(step4_summary.output_summary, tmppath)
                chart_paths["capex_breakdown"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate CAPEX chart: %s", exc)

        step5_summary = steps_by_number.get(5)
        if step5_summary and step5_summary.output_summary:
            s5 = step5_summary.output_summary
            # Chart 10: LCOH contributions (bar)
            try:
                p = generate_lcoh_breakdown_chart(s5, tmppath)
                chart_paths["lcoh_breakdown"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate LCOH breakdown chart: %s", exc)
            # Chart 4: Voltage over time
            try:
                p = generate_voltage_over_time_chart(s5, tmppath)
                chart_paths["voltage_over_time"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate voltage over time chart: %s", exc)
            # Chart 5: H2 production over time
            try:
                p = generate_h2_production_over_time_chart(s5, tmppath)
                chart_paths["h2_production_time"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate H2 production time chart: %s", exc)
            # Chart 6: Current density drop
            try:
                p = generate_current_density_chart(s5, tmppath)
                chart_paths["current_density_drop"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate current density chart: %s", exc)
            # Chart 9: Voltage drift over time
            try:
                p = generate_voltage_drift_chart(s5, tmppath)
                chart_paths["voltage_drift"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate voltage drift chart: %s", exc)
            # Chart 7: Membrane & catalyst degradation
            try:
                p = generate_membrane_catalyst_chart(s5, tmppath)
                chart_paths["membrane_catalyst_deg"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate membrane/catalyst chart: %s", exc)
            # Chart 9: LCOH yearly stacked
            try:
                p = generate_lcoh_yearly_stacked_chart(s5, tmppath)
                chart_paths["lcoh_yearly_stacked"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate LCOH yearly chart: %s", exc)
            # Chart 11: Net cash flow
            try:
                p = generate_net_cash_flow_chart(s5, tmppath)
                chart_paths["net_cash_flow"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate net cash flow chart: %s", exc)
            # Chart 12: H2 production yearly
            try:
                p = generate_h2_production_yearly_chart(s5, tmppath)
                chart_paths["h2_production_yearly"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate H2 yearly chart: %s", exc)

        # Plant Flow Diagram (PFD)
        step3_step_obj = steps_by_number.get(3)
        if (step1_summary and step1_summary.output_summary
                and step3_summary and step3_summary.output_summary
                and step3_step_obj and step3_step_obj.input_draft):
            try:
                bop_streams = await _load_bop_streams(db, scenario_id)
                pfd_inputs = _compute_pfd_inputs(
                    step1_summary.output_summary,
                    step3_summary.output_summary,
                    step3_step_obj.input_draft,
                    bop_streams,
                )
                pfd_path = generate_plant_diagram(
                    base_image_path=tmppath / "PEMPFD1.png",
                    overlay_image_path=tmppath / "Calicat-PFD.png",
                    output_dir=tmppath,
                    **pfd_inputs,
                )
                chart_paths["plant_diagram"] = str(pfd_path)
            except Exception as exc:
                logger.warning("Failed to generate PFD: %s", exc)

        # --- Optimization Report charts (only if promoted from an optimization run) ---
        from app.services.optimization_report_service import build_report_context
        opt_context = await build_report_context(db, scenario_id)
        if opt_context is not None and not opt_context.is_legacy and not opt_context.mesh_df.empty:
            try:
                p = optimization_3d_voxel_plot(
                    opt_context.mesh_df, tmppath, opt_context.objective
                )
                chart_paths["optimization_3d"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate optimization 3D chart: %s", exc)
            try:
                p = optimization_faceted_heatmap(
                    opt_context.mesh_df, tmppath, opt_context.objective
                )
                chart_paths["optimization_faceted"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate optimization faceted heatmap: %s", exc)
            try:
                p = optimization_top_n_chart(
                    opt_context.top_n, tmppath, n=5
                )
                chart_paths["optimization_top_n"] = str(p)
            except Exception as exc:
                logger.warning("Failed to generate optimization top-N chart: %s", exc)

        # --- Build template vars ---
        lcoh_val = "N/A"
        if step5_summary and step5_summary.output_summary:
            lcoh_raw = step5_summary.output_summary.get("lcoh_usd_per_kg")
            if lcoh_raw is not None:
                lcoh_val = f"{float(lcoh_raw):.2f}"

        capex_val = "N/A"
        if step4_summary and step4_summary.output_summary:
            installed = step4_summary.output_summary.get("Plant_installed_cost", {})
            capex_raw = installed.get("Electrolyzer_total_capex")
            if capex_raw is not None:
                capex_val = f"{float(capex_raw):,.0f}"

        h2_val = "N/A"
        efficiency_val = "N/A"
        step3_summary = steps_by_number.get(3)
        if step3_summary and step3_summary.output_summary:
            h2_raw = step3_summary.output_summary.get("BOL_yearly_hydrogen_production")
            if h2_raw is not None:
                h2_val = f"{float(h2_raw):,.0f}"
            # BOL plant efficiency (kWh per kg H2). Falls back to the denormalized
            # scenario column for legacy data; engine output is authoritative.
            eff_raw = step3_summary.output_summary.get("avg_energy_per_kg_h2_kwh")
            if eff_raw is None:
                eff_raw = scenario.final_efficiency_kwh_per_kg
            if eff_raw is not None:
                efficiency_val = f"{float(eff_raw):.2f}"

        # Extract input parameters for text blocks.
        # input_draft values may be stored as strings; coerce to float safely.
        discount_rate: float | None = None
        hydrogen_price: float | None = None
        step5_step = steps_by_number.get(5)
        if step5_step and step5_step.input_draft:
            raw_dr = step5_step.input_draft.get("discount_rate")
            if raw_dr is not None:
                try:
                    discount_rate = float(raw_dr)
                except (TypeError, ValueError):
                    discount_rate = None
            # The key used in the form is selling_price_hydrogen_USD_per_kg
            raw_hp = step5_step.input_draft.get(
                "hydrogen_price_usd_per_kg"
            ) or step5_step.input_draft.get("selling_price_hydrogen_USD_per_kg")
            if raw_hp is not None:
                try:
                    hydrogen_price = float(raw_hp)
                except (TypeError, ValueError):
                    hydrogen_price = None

        # Total electrode area from step3 inputs (plant design has cell dims)
        total_electrode_area_cm2: float | None = None
        step3_step_obj = steps_by_number.get(3)
        if step3_step_obj and step3_step_obj.input_draft:
            s3_in = step3_step_obj.input_draft
            area = float(s3_in.get("electrode_area_cm2", 0))
            cells = int(s3_in.get("n_cells_per_stack", 0))
            stacks = int(s3_in.get("n_stacks_per_train", 0))
            if area and cells and stacks:
                total_electrode_area_cm2 = area * cells * stacks

        template_vars: dict[str, object] = {
            "scenario_name": _latex_escape(scenario.name or "Untitled"),
            "session_name": session_name,
            "method_version": scenario.method_version,
            "report_date": date.today().isoformat(),
            "final_lcoh": lcoh_val,
            "final_capex": capex_val,
            "final_h2_production": h2_val,
            "final_efficiency": efficiency_val,
            "charts": chart_paths,
            "humanize": _humanize_key,
            "format_number": _format_number,
            # Input parameters for text blocks
            "discount_rate": discount_rate,
            "hydrogen_price_usd_per_kg": hydrogen_price,
            "total_electrode_area_cm2": total_electrode_area_cm2,
            "bop_streams": None,  # placeholder; filled below
        }

        for step_num in range(1, 7):
            step = steps_by_number.get(step_num)
            key = f"step{step_num}_summary"
            template_vars[key] = step.output_summary if step else None

        # Load BOP streams for the template (separate call from PFD wiring above)
        bop_streams_for_template = await _load_bop_streams(db, scenario_id)
        template_vars["bop_streams"] = bop_streams_for_template
        template_vars["yearly_water_ton"] = _yearly_water_ton_from_bop_streams(
            bop_streams_for_template
        )

        # Optimization report context (None for non-optimized scenarios)
        template_vars["optimization_report"] = opt_context

        # --- Render LaTeX ---
        rendered_tex = _render_template(template_vars)

        tex_path = tmppath / "report.tex"
        tex_path.write_text(rendered_tex, encoding="utf-8")

        # --- Compile PDF (run pdflatex twice for cross-references) ---
        result: subprocess.CompletedProcess[str] | None = None
        for _ in range(2):
            result = subprocess.run(
                [
                    "pdflatex",
                    "-interaction=nonstopmode",
                    "-output-directory",
                    tmpdir,
                    str(tex_path),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )

        pdf_path = tmppath / "report.pdf"
        if not pdf_path.exists():
            stderr_msg = result.stderr[:500] if result else "pdflatex did not run"
            # pdflatex writes errors to stdout, not stderr
            stdout_tail = result.stdout[-2000:] if result else ""
            error_lines = [
                line for line in (result.stdout or "").split("\n")
                if line.startswith("!") or "Error" in line
            ] if result else []
            error_summary = "; ".join(error_lines[:5]) or stderr_msg or "Unknown LaTeX error"
            logger.error(
                "pdflatex failed. errors: %s\nstdout tail: %s",
                error_summary, stdout_tail,
            )
            raise RuntimeError(f"PDF compilation failed: {error_summary[:300]}")

        return pdf_path.read_bytes()
