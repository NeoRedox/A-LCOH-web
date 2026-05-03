"""Tests de _validate_environment en app/config.py.

# Cyclomatic complexity: por test
"""
from __future__ import annotations

import pytest

from app.config import _validate_environment


def test_validate_environment_dev():
    """# Cyclomatic complexity: 1"""
    assert _validate_environment("dev") == "dev"


def test_validate_environment_hml():
    """# Cyclomatic complexity: 1"""
    assert _validate_environment("hml") == "hml"


def test_validate_environment_prod():
    """# Cyclomatic complexity: 1"""
    assert _validate_environment("prod") == "prod"


def test_validate_environment_uppercase():
    """Acepta mayúsculas y normaliza.

    # Cyclomatic complexity: 1
    """
    assert _validate_environment("DEV") == "dev"


def test_validate_environment_with_spaces():
    """Strip de whitespace.

    # Cyclomatic complexity: 1
    """
    assert _validate_environment("  dev  ") == "dev"


def test_validate_environment_invalid_value():
    """# Cyclomatic complexity: 1"""
    with pytest.raises(RuntimeError, match="ENVIRONMENT"):
        _validate_environment("staging")  # 'staging' no es válido — usar 'hml'


def test_validate_environment_empty():
    """# Cyclomatic complexity: 1"""
    with pytest.raises(RuntimeError, match="ENVIRONMENT"):
        _validate_environment("")
