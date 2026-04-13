"""Tests for CSV validator.

Cyclomatic complexity: all test functions = 1
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import pytest

from app.services.csv_validator import CSVValidationError, validate_power_profile_csv


def test_valid_csv() -> None:
    """Verify that a well-formed CSV passes validation and returns correct stats.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    csv_data: bytes = b"hours,Power input (kW),Price of electricity ($USD/kWh)\n0,100,0.03\n1,200,0.03\n"
    result: dict = validate_power_profile_csv(csv_data)  # type: ignore[type-arg]
    assert result["n_rows"] == 2
    assert result["max_power_kw"] == 200.0


def test_missing_columns() -> None:
    """Verify that missing required columns raise CSVValidationError.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    csv_data: bytes = b"hours,Power\n0,100\n"
    with pytest.raises(CSVValidationError, match="Missing required columns"):
        validate_power_profile_csv(csv_data)


def test_empty_csv() -> None:
    """Verify that an empty CSV (headers only) raises CSVValidationError.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    csv_data: bytes = b"hours,Power input (kW),Price of electricity ($USD/kWh)\n"
    with pytest.raises(CSVValidationError, match="empty"):
        validate_power_profile_csv(csv_data)


def test_negative_power() -> None:
    """Verify that negative power values raise CSVValidationError.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    csv_data: bytes = b"hours,Power input (kW),Price of electricity ($USD/kWh)\n0,-100,0.03\n"
    with pytest.raises(CSVValidationError, match="negative"):
        validate_power_profile_csv(csv_data)


def test_invalid_csv_format() -> None:
    """Verify that unparseable content raises CSVValidationError.

    Note: pandas can parse almost any text as a single-column CSV, so
    truly unparseable content (empty bytes) is used here to trigger a
    parse error.  Garbage text with valid bytes would instead fail on
    missing columns.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    csv_data: bytes = b""
    with pytest.raises(CSVValidationError):
        validate_power_profile_csv(csv_data)
