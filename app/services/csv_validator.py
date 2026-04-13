"""CSV validation for power profile uploads (Step 1).

Cyclomatic complexity: validate_power_profile_csv = 5
Algorithmic complexity: O(N) where N is the number of rows in the CSV
"""
from __future__ import annotations

import io
from typing import Any

import pandas as pd

_REQUIRED_COLUMNS: set[str] = {"hours", "Power input (kW)", "Price of electricity ($USD/kWh)"}


class CSVValidationError(Exception):
    """Raised when uploaded CSV fails validation."""


def validate_power_profile_csv(file_bytes: bytes) -> dict[str, Any]:
    """Validate a power profile CSV file.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(N) where N is the number of rows in the CSV

    Returns a dict with: n_rows, columns, max_power_kw.
    Raises CSVValidationError with user-friendly message on failure.
    """
    try:
        df: pd.DataFrame = pd.read_csv(io.BytesIO(file_bytes))
    except Exception as exc:
        raise CSVValidationError(f"Could not parse CSV file: {exc}") from exc

    missing: set[str] = _REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise CSVValidationError(
            f"Missing required columns: {', '.join(sorted(missing))}. "
            f"Expected: {', '.join(sorted(_REQUIRED_COLUMNS))}"
        )

    if df.empty:
        raise CSVValidationError("CSV file is empty")

    if (df["Power input (kW)"] < 0).any():
        raise CSVValidationError("Power values cannot be negative")

    return {
        "n_rows": len(df),
        "columns": list(df.columns),
        "max_power_kw": float(df["Power input (kW)"].max()),
    }
