"""EFTDD contract coverage for `output_extractor`.

Pins:
 - Each `_extract_stepN` returns a `(dict, dict[str, bytes])` tuple.
 - The summary dict contains the chart/KPI keys the frontend templates
   and PDF service read from `output_summary` in DB JSONB. Adding/
   removing keys here forces the test to be updated, which forces a
   conscious decision rather than a silent drift.
 - All summary values are JSON-safe (no inf/nan/numpy scalars).

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(N) where N is the number of summary keys
"""
from __future__ import annotations

import json
import math
from typing import Any

import pytest

from app.engine.output_extractor import extract_step_output
from app.engine.stages.stage1_power_profile import run as stage1_run


_STEP1_REQUIRED_KEYS: frozenset[str] = frozenset({
    "representative_length_h",
    "profile_time_interval_h",
    "max_power_kw",
    "avg_power_kw",
    "n_rows",
    "table_operation_data",
    "chart_hours",
    "chart_power_kw",
    "chart_price_usd_kwh",
})


def _run_stage1_pv() -> dict[str, Any]:
    """Fresh stage-1 PV result for contract tests.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return stage1_run({
        "used_power_profile": "Generated",
        "power_profile_type": "PV",
        "plant_design_capacity_kw": 5_000.0,
        "generated_capacity_factor": 0.30,
        "electricity_price_usd_kwh": 0.05,
    })


def test_extract_step_output_returns_two_dicts() -> None:
    """Contract: every step extractor returns `(summary, artifacts)`
    where both are plain dicts. Many downstream callers unpack via tuple
    destructuring and would break if shape drifts.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    summary, artifacts = extract_step_output(1, _run_stage1_pv())
    assert isinstance(summary, dict)
    assert isinstance(artifacts, dict)
    for name, payload in artifacts.items():
        assert isinstance(name, str)
        assert isinstance(payload, bytes)


def test_extract_step_output_unknown_step_raises_valueerror() -> None:
    """Calling with a step number outside 1..6 raises `ValueError`. The
    executor relies on this surfacing fast rather than silently no-op.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    with pytest.raises(ValueError):
        extract_step_output(99, {})


def test_extract_step1_summary_has_required_keys() -> None:
    """The step-1 summary surfaces a fixed set of chart/KPI fields that
    `templates/wizard/step1.html` and the PDF report consume. Any
    rename/removal must be intentional.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    summary, _ = extract_step_output(1, _run_stage1_pv())
    missing = _STEP1_REQUIRED_KEYS - set(summary.keys())
    assert not missing, f"Missing step-1 summary keys: {missing}"


def test_extract_step1_summary_is_json_serializable() -> None:
    """Output summary is stored as PostgreSQL JSONB. inf/-inf/nan are
    sanitized to None upstream — verify the round-trip succeeds.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is the size of the summary tree
    """
    summary, _ = extract_step_output(1, _run_stage1_pv())
    serialized = json.dumps(summary)
    re_parsed = json.loads(serialized)
    assert re_parsed["n_rows"] == 24


def test_extract_step1_sanitizer_replaces_non_finite_floats() -> None:
    """The `_sanitize_floats` helper converts inf/-inf/nan to None so
    JSONB doesn't reject them. Locks the behaviour with a synthetic raw
    that contains a pathological value.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N)
    """
    raw = _run_stage1_pv()
    raw["operation_data"] = [
        (0.0, 0.0, -1.0, math.inf, 0.05),
    ] + raw["operation_data"][1:]
    summary, _ = extract_step_output(1, raw)
    # avg_power_kw can become inf or NaN with the pathological input;
    # _sanitize_floats must replace it with None.
    avg = summary["avg_power_kw"]
    assert avg is None or math.isfinite(avg), (
        f"Non-finite float leaked into summary: {avg!r}"
    )


def test_extract_step1_artifact_filename_uses_parquet_extension() -> None:
    """The ZIP-builder splits filenames by extension to decide between
    parquet→CSV conversion and pass-through. Locks the filename.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _, artifacts = extract_step_output(1, _run_stage1_pv())
    assert "operation_data.parquet" in artifacts
