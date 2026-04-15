# tests/test_estimate_ui_wiring.py
"""Verify the optimization estimate HTMX wiring exists in the modal template.

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations

from pathlib import Path


def test_modal_has_htmx_estimate_trigger():
    """optimization_config_modal.html contains hx-post for estimate endpoint.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    modal_path = Path("app/templates/components/optimization_config_modal.html")
    content = modal_path.read_text()
    assert "hx-post" in content
    assert "optimize/estimate" in content


def test_modal_has_submit_button_lockout_script():
    """optimization_config_modal.html contains JS to disable submit on over-cap.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    modal_path = Path("app/templates/components/optimization_config_modal.html")
    content = modal_path.read_text()
    assert "btn-start-optimization" in content
    assert "btn.disabled" in content


def test_modal_has_pressure_range_hidden_inputs():
    """Modal has hidden pressure_range_bar inputs for HTMX estimate.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    modal_path = Path("app/templates/components/optimization_config_modal.html")
    content = modal_path.read_text()
    # Should have at least 2 hidden inputs for pressure_range_bar
    import re
    hidden_inputs = re.findall(r'name="pressure_range_bar"', content)
    assert len(hidden_inputs) >= 2
