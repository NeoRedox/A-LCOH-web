"""Tests for PDF service structure."""
from __future__ import annotations

import inspect
from pathlib import Path


def test_generate_pdf_is_async() -> None:
    """Verify generate_pdf is an async function."""
    from app.services.pdf_service import generate_pdf

    assert inspect.iscoroutinefunction(generate_pdf)


def test_latex_template_exists() -> None:
    """Verify the LaTeX template file exists."""
    template_path = Path("app/templates/pdf/report.tex")
    assert template_path.exists()


def test_latex_escape_function() -> None:
    """Verify _latex_escape handles all LaTeX special characters."""
    from app.services.pdf_service import _latex_escape

    assert _latex_escape("hello & world") == r"hello \& world"
    assert _latex_escape("100%") == r"100\%"
    assert _latex_escape("$5") == r"\$5"
    assert _latex_escape("item #1") == r"item \#1"
    assert _latex_escape("under_score") == r"under\_score"
    assert _latex_escape("{braces}") == r"\{braces\}"
    assert _latex_escape("tilde~") == r"tilde\textasciitilde{}"
    assert _latex_escape("caret^") == r"caret\textasciicircum{}"


def test_render_template_returns_string_with_substituted_vars() -> None:
    """_render_template should substitute Jinja vars and return raw LaTeX string."""
    from app.services.pdf_service import _render_template

    template_vars = {
        "scenario_name": "Test Scenario",
        "session_name": "Test Session",
        "method_version": "1.0.0",
        "report_date": "2026-04-26",
        "final_lcoh": "5.00",
        "final_capex": "3,133,800",
        "final_h2_production": "156,016",
        "final_efficiency": "46.71",
        "charts": {},
        "humanize": lambda k: k.replace("_", " ").title(),
        "format_number": lambda v: str(v),
        "discount_rate": 0.08,
        "hydrogen_price_usd_per_kg": 15.0,
        "total_electrode_area_cm2": 1000.0,
        "step1_summary": None,
        "step2_summary": None,
        "step3_summary": None,
        "step4_summary": None,
        "step5_summary": None,
        "step6_summary": None,
    }

    rendered = _render_template(template_vars)

    assert isinstance(rendered, str)
    assert "Test Scenario" in rendered
    assert "2026-04-26" in rendered
    assert r"\documentclass" in rendered


import json
import uuid
from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_load_bop_streams_returns_dict_when_artifact_present() -> None:
    """_load_bop_streams parses bop_streams.json artifact bytes into a dict."""
    from app.services.pdf_service import _load_bop_streams

    fake_streams = {"0": [{"Stream": "S-101", "Flow": 0.0}]}
    fake_artifact = object()
    fake_bytes = json.dumps(fake_streams).encode("utf-8")

    with patch(
        "app.services.pdf_service.load_artifact_by_type",
        new=AsyncMock(return_value=(fake_artifact, fake_bytes)),
    ):
        result = await _load_bop_streams(db=AsyncMock(), scenario_id=uuid.uuid4())

    assert result == fake_streams


@pytest.mark.asyncio
async def test_load_bop_streams_returns_none_when_missing() -> None:
    """_load_bop_streams returns None when artifact is absent."""
    from app.services.pdf_service import _load_bop_streams

    with patch(
        "app.services.pdf_service.load_artifact_by_type",
        new=AsyncMock(return_value=None),
    ):
        result = await _load_bop_streams(db=AsyncMock(), scenario_id=uuid.uuid4())

    assert result is None


def test_yearly_water_ton_from_bop_streams_averages_s101() -> None:
    """Helper averages S-101 flow over the day and scales to yearly tons."""
    from app.services.pdf_service import _yearly_water_ton_from_bop_streams

    bop = {
        "0": [{"Stream": "S-101", "Flow (kg/h)": 1000.0}, {"Stream": "S-102", "Flow": 50.0}],
        "1": [{"Stream": "S-101", "Flow (kg/h)": 2000.0}],
        "2": [{"Stream": "S-101", "Flow (kg/h)": 0.0}],
    }
    # avg = 1000 kg/h; * 8760 h / 1000 kg/ton = 8760 ton/year
    assert _yearly_water_ton_from_bop_streams(bop) == 8760.0


def test_yearly_water_ton_returns_zero_when_streams_missing() -> None:
    """Returns 0.0 when bop_streams is None or has no S-101."""
    from app.services.pdf_service import _yearly_water_ton_from_bop_streams

    assert _yearly_water_ton_from_bop_streams(None) == 0.0
    assert _yearly_water_ton_from_bop_streams({}) == 0.0
    assert _yearly_water_ton_from_bop_streams(
        {"0": [{"Stream": "S-102", "Flow": 100.0}]}
    ) == 0.0


def test_render_template_yearly_water_row_uses_live_value() -> None:
    """The Plant power-profile table renders yearly_water_ton per train + plant.

    Regression for the placeholder ---/--- previously hardcoded at
    report.tex:564-568 with TODO 2026-04-26.
    """
    from app.services.pdf_service import _render_template, _format_number

    template_vars = {
        "scenario_name": "Test", "session_name": "Sess",
        "method_version": "1.0.0", "report_date": "2026-05-18",
        "final_lcoh": "N/A", "final_capex": "N/A",
        "final_h2_production": "N/A", "final_efficiency": "N/A",
        "charts": {}, "humanize": lambda k: k, "format_number": _format_number,
        "discount_rate": None, "hydrogen_price_usd_per_kg": None,
        "total_electrode_area_cm2": None, "bop_streams": None,
        "optimization_report": None,
        "step1_summary": {"max_power_kw": 100.0, "avg_power_kw": 80.0},
        "step2_summary": None,
        "step3_summary": {
            "chart_pp_n_trains": 4,
            "chart_pp_pump_power": [],
            "daily_h2_production_kg": 100.0,
            "daily_energy_consumption_kwh": 5000.0,
            "daily_electricity_cost_usd": 250.0,
            "avg_energy_per_kg_h2_kwh": 50.0,
        },
        "step4_summary": None,
        "step5_summary": None,
        "step6_summary": None,
        "yearly_water_ton": 8760.0,   # 8760 plant / 4 trains = 2190 per train
    }

    rendered = _render_template(template_vars)
    assert "8,760.0" in rendered, "plant yearly water not rendered"
    assert "2,190.0" in rendered, "per-train yearly water not rendered"
    # Old placeholder row should be gone
    assert "Yearly water consumption (no degradation)\n    & ---" not in rendered


def test_render_template_lcoh_contributions_table_uses_engine_keys() -> None:
    """LCOH contributions table must read the keys the engine emits.

    Regression test for the bug where the template used 'Capex',
    'Operation_and_maintenance', 'Electricity', 'Stack_replacement', while
    the engine emits 'CAPEX_LCOH_contribution', 'OandM_LCOH_contribution',
    'electricity_LCOH_contribution', 'stackreposition_LCOH_contribution'
    (see app/engine/output_extractor.py::_extract_step5 -> contributions_dict
    pass-through, and base_refcode economics.py:97-101).

    Each contribution value is unique and easily recognisable so we can
    grep the rendered LaTeX and prove the values reached the page.
    """
    from app.services.pdf_service import _render_template, _format_number

    template_vars = {
        "scenario_name": "Test",
        "session_name": "Sess",
        "method_version": "1.0.0",
        "report_date": "2026-05-18",
        "final_lcoh": "N/A",
        "final_capex": "N/A",
        "final_h2_production": "N/A",
        "final_efficiency": "N/A",
        "charts": {},
        "humanize": lambda k: k,
        "format_number": _format_number,
        "discount_rate": None,
        "hydrogen_price_usd_per_kg": None,
        "total_electrode_area_cm2": None,
        "bop_streams": None,
        "optimization_report": None,
        "step1_summary": None,
        "step2_summary": None,
        "step3_summary": None,
        "step4_summary": None,
        "step5_summary": {
            "contributions": {
                "CAPEX_LCOH_contribution": 2.811,
                "OandM_LCOH_contribution": 0.523,
                "electricity_LCOH_contribution": 1.917,
                "stackreposition_LCOH_contribution": 1.973,
            },
        },
        "step6_summary": None,
    }

    rendered = _render_template(template_vars)

    assert "2.811" in rendered, "CAPEX contribution not rendered"
    assert "0.523" in rendered, "O&M contribution not rendered"
    assert "1.917" in rendered, "Electricity contribution not rendered"
    assert "1.973" in rendered, "Stack replacement contribution not rendered"


def test_compute_pfd_inputs_derives_capacity_factor_and_yearly_h2() -> None:
    """_compute_pfd_inputs derives capacity factor, water and H2 per year."""
    from app.services.pdf_service import _compute_pfd_inputs

    step1_summary = {
        "max_power_kw": 3482.0,
        "avg_power_kw": 940.0,
    }
    step3_summary = {
        "daily_h2_production_kg": 427.44,
    }
    step3_input = {
        "n_cells_per_stack": 80,
        "n_stacks_per_train": 10,
    }
    # Hour 11 is peak power in the reference scenario; flow on S-101 = 5372.86 kg/h
    bop_streams = {
        str(h): [
            {"Stream": "S-101", "Flow (kg/h)": 5000.0 if h >= 8 and h <= 17 else 0.0},
        ]
        for h in range(24)
    }

    out = _compute_pfd_inputs(
        step1_summary, step3_summary, step3_input, bop_streams
    )

    # Capacity factor = avg / max
    assert out["capacity_factor"] == pytest.approx(940.0 / 3482.0, rel=1e-3)
    # Yearly H2 = daily_kg * 365 / 1000 (ton)
    assert out["yearly_h2_ton"] == pytest.approx(427.44 * 365 / 1000, rel=1e-3)
    # n_stacks, n_cells passed through
    assert out["n_stacks"] == 10
    assert out["n_cells_per_stack"] == 80
    # Max power passed through
    assert out["max_power_kw"] == 3482.0
    # Water consumption: average S-101 flow * 8760 / 1000 (ton/year)
    avg_flow = sum(
        s["Flow (kg/h)"] for hour_streams in bop_streams.values()
        for s in hour_streams if s["Stream"] == "S-101"
    ) / 24
    expected_water_ton = avg_flow * 8760 / 1000
    assert out["yearly_water_ton"] == pytest.approx(expected_water_ton, rel=1e-3)
    # streams_at_peak is from peak hour (any hour with max flow)
    assert isinstance(out["streams_at_peak"], list)
    assert len(out["streams_at_peak"]) > 0
