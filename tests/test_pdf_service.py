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
