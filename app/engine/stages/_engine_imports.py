"""Helper to make base_refcode_doNotModify importable.

Adds the engine base path to sys.path so we can import the reference
object classes (Membrane, Catalyst, Electrolysis_cell, etc.) and helper
modules (echem, BOP_energy_and_mass_balances, etc.) directly.

This module must be imported before any stage that uses reference objects.

Cyclomatic complexity: setup_engine_path = 2, get_engine_data_path = 2
Algorithmic complexity: O(1)
"""
from __future__ import annotations

import os
import sys

from app.config import get_settings


def setup_engine_path() -> str:
    """Add engine base path to sys.path and return it.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    settings = get_settings()
    engine_path = settings.engine_base_path
    if engine_path not in sys.path:
        sys.path.insert(0, engine_path)
    return engine_path


def get_engine_data_path() -> str:
    """Return the path where Model Database Input CSVs live.

    Falls back to engine_base_path when LCOH_ENGINE_DATA_PATH is not set.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    settings = get_settings()
    data_path = settings.engine_data_path
    if data_path:
        return data_path
    return settings.engine_base_path
