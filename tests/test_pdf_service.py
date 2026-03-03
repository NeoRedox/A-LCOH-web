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
