# app/services/estimate_service.py
"""Pure estimation functions for optimization submit flow.

No I/O, no side effects — trivially unit-testable.
"""
from __future__ import annotations

from math import ceil
from typing import Literal

CaseClass = Literal["ok", "warn", "over_cap"]


def estimate_mesh_cases(
    *, membranes: int, pressures: int, mesh_points: int,
) -> int:
    """Total cases = M * P * G (Cartesian mesh).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if membranes <= 0 or pressures <= 0 or mesh_points <= 0:
        raise ValueError(
            f"All dimensions must be positive; got "
            f"membranes={membranes}, pressures={pressures}, "
            f"mesh_points={mesh_points}"
        )
    return membranes * pressures * mesh_points


def estimate_duration_seconds(
    *, total_cases: int, avg_case_s: float, workers: int,
) -> int:
    """ceil(total_cases * avg_case_s / workers).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    if workers <= 0:
        raise ValueError(f"workers must be > 0; got {workers}")
    return ceil(total_cases * avg_case_s / workers)


def format_duration_human(seconds: int) -> str:
    """Produce '<1 min' / '~N min' / '~H h M min' for UI display.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(1)
    """
    if seconds < 0:
        raise ValueError(f"seconds must be >= 0; got {seconds}")
    if seconds < 60:
        return "<1 min"
    if seconds < 3600:
        minutes = ceil(seconds / 60)
        return f"~{minutes} min"
    hours = seconds // 3600
    minutes = ceil((seconds % 3600) / 60)
    return f"~{hours} h {minutes} min"


def classify_case_count(
    total: int, *, warn: int, hard_cap: int,
) -> CaseClass:
    """Classify case count relative to thresholds.

    warn threshold is inclusive (>= warn → 'warn').
    hard_cap threshold is exclusive (> hard_cap → 'over_cap').

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    if total > hard_cap:
        return "over_cap"
    if total >= warn:
        return "warn"
    return "ok"
