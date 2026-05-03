"""Regression test for duplicate-name form collection bug (2026-04-28).

Step 1's wizard template has two inputs both named `electricity_price_usd_kwh`:
one inside the Generated section (visible when used_power_profile=Generated)
and one inside the Customized section (hidden when used_power_profile=Generated,
but still in the DOM and submitted as part of the form). The duplicate causes
Starlette's `form.items()` to return only the last entry per key, which for a
hidden Customized input is empty — so the user-filled Generated price was
silently dropped from the collected form data and the engine raised
`ValueError: Generated profile requires 'electricity_price_usd_kwh' in inputs`.

Fix: `_collect_form_data` uses `form.multi_items()` and keeps the first
non-empty value seen per key, surviving the duplicate-name pattern.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(F) where F is number of form fields
"""
from __future__ import annotations

from typing import Any

import pytest
from starlette.datastructures import FormData


def _collect_with_logic(form: FormData) -> dict[str, Any]:
    """Replicate the production _collect_form_data logic for unit testing.

    We test the standalone logic against FormData directly rather than building
    a full Request. The actual production function is identical aside from the
    `await request.form()` call.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(F)
    """
    data: dict[str, Any] = {}
    for key, value in form.multi_items():
        if key in ("scenario_id", "csv_file"):
            continue
        str_value = str(value).strip() if value else ""
        if str_value and key not in data:
            data[key] = str_value
    return data


def test_duplicate_name_filled_generated_then_empty_customized() -> None:
    """Form: Generated price filled, Customized hidden empty. Filled wins.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    form = FormData([
        ("used_power_profile", "Generated"),
        ("power_profile_type", "Constant"),
        ("plant_design_capacity_kw", "1000"),
        ("generated_capacity_factor", "0.5"),
        ("electricity_price_usd_kwh", "0.05"),  # Generated, filled
        ("electricity_price_usd_kwh", ""),       # Customized hidden, empty
    ])
    result = _collect_with_logic(form)
    assert result.get("electricity_price_usd_kwh") == "0.05", (
        f"Expected '0.05', got {result.get('electricity_price_usd_kwh')!r}"
    )


def test_duplicate_name_empty_first_then_filled_customized() -> None:
    """Reversed order — empty Generated input, filled Customized input.

    This is what the production HTML actually sends when user is on Customized:
    Generated section's price input is empty, Customized's is filled. With the
    buggy logic (form.items() taking only the last), this case worked. With
    the new logic, it must also work.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    form = FormData([
        ("used_power_profile", "Customized"),
        ("electricity_price_usd_kwh", ""),       # Generated hidden, empty
        ("electricity_price_usd_kwh", "0.07"),    # Customized, filled
    ])
    result = _collect_with_logic(form)
    assert result.get("electricity_price_usd_kwh") == "0.07"


def test_no_duplicate_works_normally() -> None:
    """Form with no duplicates — single price input.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    form = FormData([
        ("used_power_profile", "Generated"),
        ("electricity_price_usd_kwh", "0.05"),
    ])
    result = _collect_with_logic(form)
    assert result.get("electricity_price_usd_kwh") == "0.05"


def test_excluded_keys_skipped() -> None:
    """scenario_id and csv_file must not appear in the collected data.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    form = FormData([
        ("scenario_id", "abc"),
        ("csv_file", "filename.csv"),
        ("used_power_profile", "Generated"),
    ])
    result = _collect_with_logic(form)
    assert "scenario_id" not in result
    assert "csv_file" not in result
    assert result.get("used_power_profile") == "Generated"


def test_production_collect_uses_multi_items() -> None:
    """Structural: the production _collect_form_data must use multi_items()
    rather than items() to handle duplicate names. Guards against regression.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is source length
    """
    import inspect
    from app.routers.wizard import _collect_form_data

    source = inspect.getsource(_collect_form_data)
    assert "multi_items" in source, (
        "_collect_form_data must use form.multi_items() to handle duplicate-name "
        "form fields. Using form.items() drops all but the last value per key, "
        "which loses the filled value when a hidden duplicate is empty."
    )
