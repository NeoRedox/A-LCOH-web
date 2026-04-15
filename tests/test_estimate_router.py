# tests/test_estimate_router.py
"""Structural and unit tests for the estimate router.

Follows the established codebase pattern of structural route checks
plus unit tests for pure helpers (no real HTTP client or DB needed).

Cyclomatic complexity: 1 per test
Algorithmic complexity: O(1)
"""
from __future__ import annotations


def test_estimate_router_has_scenario_estimate_route():
    """POST /scenarios/{scenario_id}/optimize/estimate exists in estimate router.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.routers.estimate import router

    routes = {
        (r.path, method)
        for r in router.routes
        for method in getattr(r, "methods", [])
    }
    assert ("/scenarios/{scenario_id}/optimize/estimate", "POST") in routes


def test_estimate_router_has_session_estimate_route():
    """POST /sessions/{session_id}/optimize/estimate exists in estimate router.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.routers.estimate import router

    routes = {
        (r.path, method)
        for r in router.routes
        for method in getattr(r, "methods", [])
    }
    assert ("/sessions/{session_id}/optimize/estimate", "POST") in routes


def test_parse_form_lists_multiplies_dimensions():
    """_parse_form_lists returns (len(membranes), len(pressures), int(mesh_points)).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.routers.estimate import _parse_form_lists

    m, p, g = _parse_form_lists(
        membrane_candidates=["A", "B"],
        pressure_range_bar=["1", "30", "60"],
        mesh_points="5",
    )
    assert m == 2
    assert p == 3
    assert g == 5


def test_parse_form_lists_handles_invalid_mesh_points():
    """_parse_form_lists returns 0 for non-integer mesh_points.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.routers.estimate import _parse_form_lists

    m, p, g = _parse_form_lists(
        membrane_candidates=["A"],
        pressure_range_bar=["1"],
        mesh_points="not-a-number",
    )
    assert g == 0


def test_estimate_router_is_included_in_app():
    """estimate router is registered in the FastAPI app.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.main import app

    included_paths = set()
    for route in app.routes:
        included_paths.add(getattr(route, "path", ""))
    assert any("/optimize/estimate" in p for p in included_paths)
