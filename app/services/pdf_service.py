"""PDF generation service.

Renders a LaTeX template with Jinja2, compiles with pdflatex,
and returns the PDF bytes. Generated on-demand, not stored.
"""
from __future__ import annotations

import logging
import subprocess
import tempfile
import uuid
from datetime import date
from pathlib import Path

import jinja2
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.scenario_service import get_scenario

logger = logging.getLogger(__name__)

# Custom Jinja2 environment for LaTeX (avoids conflicts with LaTeX braces)
_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates" / "pdf"

_latex_env = jinja2.Environment(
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


async def generate_pdf(
    db: AsyncSession,
    scenario_id: uuid.UUID,
) -> bytes:
    """Generate a PDF report for a scenario.

    1. Load scenario data from DB
    2. Render LaTeX template with Jinja2
    3. Compile with pdflatex
    4. Return PDF bytes

    Raises ValueError if scenario not found.
    Raises RuntimeError if pdflatex compilation fails.

    Cyclomatic complexity: 4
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

    template_vars: dict[str, object] = {
        "scenario_name": _latex_escape(scenario.name or "Untitled"),
        "session_name": session_name,
        "method_version": scenario.method_version,
        "report_date": date.today().isoformat(),
        "final_lcoh": str(scenario.final_lcoh_usd_per_kg or "N/A"),
        "final_capex": str(scenario.final_capex_usd or "N/A"),
        "final_h2_production": str(scenario.final_h2_kg_per_year or "N/A"),
        "final_efficiency": str(scenario.final_efficiency_kwh_per_kg or "N/A"),
    }

    for step_num in range(1, 7):
        step = steps_by_number.get(step_num)
        key = f"step{step_num}_summary"
        template_vars[key] = step.output_summary if step else None

    # Render LaTeX
    template = _latex_env.get_template("report.tex")
    rendered_tex = template.render(**template_vars)

    # Compile PDF in temp directory
    with tempfile.TemporaryDirectory() as tmpdir:
        tex_path = Path(tmpdir) / "report.tex"
        tex_path.write_text(rendered_tex, encoding="utf-8")

        # Run pdflatex twice (for cross-references)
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

        pdf_path = Path(tmpdir) / "report.pdf"
        if not pdf_path.exists():
            stderr_msg = result.stderr[:500] if result else "pdflatex did not run"
            logger.error("pdflatex failed: %s", stderr_msg)
            raise RuntimeError(f"PDF compilation failed: {stderr_msg}")

        return pdf_path.read_bytes()
