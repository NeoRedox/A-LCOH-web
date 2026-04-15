# tests/test_estimate_service.py
import pytest
from app.services.estimate_service import (
    estimate_mesh_cases,
    estimate_duration_seconds,
    format_duration_human,
    classify_case_count,
)


def test_estimate_mesh_cases_multiplies_dimensions():
    """estimate_mesh_cases returns M * P * G.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    assert estimate_mesh_cases(membranes=4, pressures=7, mesh_points=11) == 308
    assert estimate_mesh_cases(membranes=1, pressures=1, mesh_points=5) == 5


def test_estimate_mesh_cases_rejects_non_positive():
    """estimate_mesh_cases raises ValueError for zero or negative dimensions.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    with pytest.raises(ValueError):
        estimate_mesh_cases(membranes=0, pressures=1, mesh_points=5)
    with pytest.raises(ValueError):
        estimate_mesh_cases(membranes=1, pressures=0, mesh_points=5)
    with pytest.raises(ValueError):
        estimate_mesh_cases(membranes=1, pressures=1, mesh_points=0)
    with pytest.raises(ValueError):
        estimate_mesh_cases(membranes=-1, pressures=1, mesh_points=5)


def test_estimate_duration_seconds():
    """estimate_duration_seconds returns ceil(cases * avg_s / workers).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    # 308 cases * 13s / 8 workers = 500.5s → ceil → 501
    assert estimate_duration_seconds(
        total_cases=308, avg_case_s=13.0, workers=8,
    ) == 501


def test_estimate_duration_seconds_rejects_zero_workers():
    """estimate_duration_seconds raises ValueError for workers <= 0.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    with pytest.raises(ValueError):
        estimate_duration_seconds(total_cases=100, avg_case_s=13.0, workers=0)
    with pytest.raises(ValueError):
        estimate_duration_seconds(total_cases=100, avg_case_s=13.0, workers=-1)


def test_format_duration_human_seconds():
    """format_duration_human returns '<1 min' for sub-minute durations.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    assert format_duration_human(45) == "<1 min"
    assert format_duration_human(0) == "<1 min"


def test_format_duration_human_minutes():
    """format_duration_human returns '~N min' for minute-scale durations.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    assert format_duration_human(60) == "~1 min"
    assert format_duration_human(500) == "~9 min"
    assert format_duration_human(3599) == "~60 min"


def test_format_duration_human_hours():
    """format_duration_human returns '~H h M min' for hour-scale durations.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    assert format_duration_human(3600) == "~1 h 0 min"
    assert format_duration_human(4920) == "~1 h 22 min"


def test_classify_case_count():
    """classify_case_count returns ok/warn/over_cap relative to thresholds.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    assert classify_case_count(100, warn=500, hard_cap=1000) == "ok"
    assert classify_case_count(499, warn=500, hard_cap=1000) == "ok"
    assert classify_case_count(500, warn=500, hard_cap=1000) == "warn"
    assert classify_case_count(1000, warn=500, hard_cap=1000) == "warn"
    assert classify_case_count(1001, warn=500, hard_cap=1000) == "over_cap"


def test_format_duration_human_rejects_negative():
    """format_duration_human raises ValueError for negative seconds.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    with pytest.raises(ValueError):
        format_duration_human(-1)
