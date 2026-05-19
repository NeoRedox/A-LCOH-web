"""EFTDD robustness coverage for `csv_validator.validate_power_profile_csv`.

This is the public surface for user-uploaded CSV files (Customized power
profile path). Hostile inputs arrive from the browser via multipart upload,
so the validator is the *first* line of defense — past it, parquet writers
and the engine pipeline trust the data.

The contract is binary: either return the metadata dict or raise
`CSVValidationError` with a user-facing message. Crashing with a bare
`ValueError`/`KeyError` would surface as 500 in the wizard.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(N) where N is rows in the CSV
"""
from __future__ import annotations

import pytest

from app.services.csv_validator import (
    CSVValidationError,
    validate_power_profile_csv,
)


pytestmark = pytest.mark.robustness


_VALID_CSV: bytes = (
    b"hours,Power input (kW),Price of electricity ($USD/kWh)\n"
    + b"\n".join(
        f"{h + 0.5},{1000 if 6 <= h <= 18 else 0},0.05".encode()
        for h in range(24)
    )
    + b"\n"
)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

def test_validate_returns_n_rows_columns_and_max_power_kw() -> None:
    """Contract: success returns a dict with exactly three keys.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    out = validate_power_profile_csv(_VALID_CSV)
    assert out["n_rows"] == 24
    assert set(out["columns"]) >= {"hours", "Power input (kW)", "Price of electricity ($USD/kWh)"}
    assert out["max_power_kw"] == pytest.approx(1000.0)


# ---------------------------------------------------------------------------
# Parse-time hostile inputs
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("payload", [
    b"",
    b"\x00\x01\x02not-csv",
    b"hours,Power input (kW),Price\nbad,row,extra,column,here\n",
])
def test_validate_unparseable_csv_raises_user_facing_error(payload: bytes) -> None:
    """Garbage bytes / binary / malformed structure must raise the
    typed error, not a bare pandas exception.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    with pytest.raises(CSVValidationError):
        validate_power_profile_csv(payload)


# ---------------------------------------------------------------------------
# Schema validation
# ---------------------------------------------------------------------------

def test_validate_missing_required_column_lists_what_is_missing() -> None:
    """Error message names the missing column(s) so the user can fix the CSV.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    csv = (
        b"hours,Power input (kW)\n"  # missing Price column
        b"0.5,1000\n1.5,2000\n"
    )
    with pytest.raises(CSVValidationError, match="Missing required columns.*Price of electricity"):
        validate_power_profile_csv(csv)


def test_validate_empty_dataframe_after_parse_raises() -> None:
    """Header-only CSV (zero data rows) raises with a specific message.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    csv = b"hours,Power input (kW),Price of electricity ($USD/kWh)\n"
    with pytest.raises(CSVValidationError, match="empty"):
        validate_power_profile_csv(csv)


def test_validate_rejects_negative_power_values() -> None:
    """Negative power has no physical meaning and would silently produce
    junk results downstream. Locked at validation time.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    csv = (
        b"hours,Power input (kW),Price of electricity ($USD/kWh)\n"
        b"0.5,-100,0.05\n"
        b"1.5,500,0.05\n"
    )
    with pytest.raises(CSVValidationError, match="(?i)negative"):
        validate_power_profile_csv(csv)


# ---------------------------------------------------------------------------
# Edge cases (well-formed but corner-case data)
# ---------------------------------------------------------------------------

def test_validate_accepts_zero_power_values() -> None:
    """All-zero power is degenerate but valid (idle plant) — must NOT
    be rejected. Locks the boundary at exactly zero.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    csv = (
        b"hours,Power input (kW),Price of electricity ($USD/kWh)\n"
        b"0.5,0,0.05\n1.5,0,0.05\n"
    )
    out = validate_power_profile_csv(csv)
    assert out["max_power_kw"] == 0.0


def test_validate_max_power_uses_pandas_float_not_string() -> None:
    """`max_power_kw` is returned as `float`, never as numpy scalar or
    string — guards against JSONB / Pydantic round-trip regressions.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    out = validate_power_profile_csv(_VALID_CSV)
    assert type(out["max_power_kw"]) is float


def test_validate_ignores_extra_columns() -> None:
    """Extra unknown columns are tolerated (forward-compatible) — the
    validator only requires that the THREE required ones are present.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    csv = (
        b"hours,Power input (kW),Price of electricity ($USD/kWh),notes\n"
        b"0.5,1000,0.05,morning\n"
    )
    out = validate_power_profile_csv(csv)
    assert "notes" in out["columns"]
